"""Record a directed performance (clipnet/flagship/performance.py) with Chatterbox Turbo in the channel's voice: several
takes per line from the clip of that voice that fits the line's energy, whisper-checked, a laugh or a sigh checked by a sound
listener, the liveliest accurate take kept, dead air trimmed, written pauses inserted. Writes takes2/, narration.wav (48 kHz mono), lines.json and words.json; the `## Shorts`
cold lines stay out of the narration and go to cold.json (their picked take, length and words). voice.json names the model.

    .venv/Scripts/python.exe -I tools/pilot/perform.py <performance.md> <out_dir> [--takes 5] [--only 3,17] [--rescore | --join]
"""
import argparse
import json
import math
import sqlite3
import subprocess
import sys
import wave
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from clipnet import settings as config  # noqa: E402
from clipnet.db import connect  # noqa: E402
from clipnet.flagship.performance import (  # noqa: E402
    SOUND_HEARD, Take, TakeScore, act_words, choose_take, clip_for, cold_manifest, heard_words, line_error, median_pitch, misread, parse_performance, parse_says,
    pitch_spread, say_versions, sayable, scored_text, split_cold, stray_words, stretch_after, take_count, timeline, trim_silence, word_rows,
)
from clipnet.restyle.voice import spoken  # noqa: E402
from clipnet.tools import add_cuda_dll_dirs  # noqa: E402
from clipnet.restyle.gpu import SEAT_MB, fresh_seats  # noqa: E402
from clipnet.voices import MODEL, clip_path, settings as voice_settings  # noqa: E402
from clipnet.workroom.takes import jobs_left, list_with, shares, standing, whole, write_whole  # noqa: E402

WORKER = str(ROOT / "tools/chatterbox/worker.py")
LISTENER = str(ROOT / "tools/chatterbox/listen.py")
CHATTERBOX_PY = CKPT = SOUND_MODEL = ""       # set in main() from engine.toml
REFERENCE = Path()
DRAWL_S = (0.42, 0.3)      # how long the held vowel of a ~word~ becomes; the gentler one when the first stops sounding like a person
# What a word stretched too far was heard as.
NOT_SPEECH = ("Bleat", "Moo", "Cattle, bovinae", "Goat", "Sheep", "Meow", "Cat", "Wail, moan", "Howl", "Quack", "Duck")
NOT_SPEECH_RISE = 0.03
COPIES = 3          # measured: 1.01 s a take with three, 1.45 with two, 1.78 with one
COPY_MB = 3500      # what one copy takes on the card; a copy that does not fit slows every other one down
OUTSIDE_MB = 500    # what a copy uses on the card beside the memory its own limit counts
# What the sound listener may call each sound. It has no label for a groan that is a word ("Ugh"), so a sigh counts.
LAUGHS = ("Laughter", "Chuckle, chortle", "Giggle", "Snicker", "Belly laugh")
LABELS = {"laugh": LAUGHS, "chuckle": LAUGHS, "cough": ("Cough", "Throat clearing"), "clear throat": ("Throat clearing", "Cough"),
          "sigh": ("Sigh", "Gasp"), "gasp": ("Gasp",), "groan": ("Groan", "Grunt", "Sigh")}
ANIMALS = ("Quack", "Duck")      # what a bad groan turned into on one voice
MAX_WER = 0.08
MORE_TAKES = 5      # a line with no right take gets this many more, once, before anyone is asked to listen
AGAIN = 7919        # added to the seed of a line that is asked for again with the same words
SR = 48000
SAYS: dict[str, str] = {}


def pcm(path: Path, sr: int) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


def listing(takes: list[Take], idx: list[int], n: int, out: Path, seeds: dict[int, int]) -> list[dict]:
    jobs = []
    tuned = voice_settings(REFERENCE)
    even = {"temperature": tuned["temperature"]} if "temperature" in tuned else {}
    for i in idx:
        texts = [spoken(sayable(x, SAYS)) for x in say_versions(takes[i])]
        clip = str(clip_path(REFERENCE, clip_for(takes[i])))
        jobs += [{"text": texts[k % len(texts)], "out": str(out / f"{i:03d}-{k}.wav"), "audio_prompt": clip,
                  "seed": seeds[i] + i * 13 + k * 101, **even} for k in range(take_count(takes[i], n))]
    return jobs


def line_seeds(takes: list[Take], idx: list[int], n: int, out: Path, first: int, again: bool) -> dict[int, int]:
    """The seed each line is recorded with. A line keeps the one it has on disk, so a later run never throws away a take that
    was asked for again. `again`: lines whose takes are all there get new ones, the same words with another seed."""
    try:
        there = {j["out"]: j for x in (out / "jobs.jsonl").read_text(encoding="utf-8").splitlines() if x.strip() for j in [json.loads(x)]}
    except (OSError, ValueError):
        there = {}
    seeds = {i: there.get(str(out / f"{i:03d}-0.wav"), {}).get("seed", first + i * 13) - i * 13 for i in idx}
    if again and all(there.get(j["out"]) == j and whole(Path(j["out"])) for j in listing(takes, idx, n, out, seeds)):
        seeds = {i: s + AGAIN for i, s in seeds.items()}
    return seeds


def record(takes: list[Take], idx: list[int], n: int, out: Path, seeds: dict[int, int]) -> None:
    jobs = listing(takes, idx, n, out, seeds)
    jf = out / "jobs.jsonl"
    left = jobs_left(jobs, jf)          # a run that was cut off goes on where it stopped
    write_whole(jf, "\n".join(json.dumps(j) for j in list_with(jobs, jf)) + "\n")
    if len(left) < len(jobs):
        print(f"{len(jobs) - len(left)} of {len(jobs)} takes kept from the last run", flush=True)
    if not left:
        return
    parts = shares(left, copies())
    limit = ["--limit-mb", str(share)] if (share := card_share(card_free_mb(), len(parts))) else []
    print(f"{len(left)} takes to record with {len(parts)} cop{'y' if len(parts) == 1 else 'ies'} of the voice", flush=True)
    procs = []
    for n_, part in enumerate(parts):
        todo = out / f"todo{n_}.jsonl"
        write_whole(todo, "\n".join(json.dumps(j) for j in part) + "\n")
        with (out / f"voice{n_}.log").open("w", encoding="utf-8") as said:         # what went wrong, if anything does
            procs.append(subprocess.Popen([CHATTERBOX_PY, WORKER, "--ckpt", CKPT, "--jobs", str(todo), *limit],
                                          stdout=said, stderr=said))
    codes = [p.wait() for p in procs]
    lost = [j for j in left if not whole(Path(j["out"]))]
    if lost:                            # a copy that ran out of memory: one copy alone records what it missed
        print(f"{len(lost)} takes missing after {len(parts)} copies (exit codes {codes}, see voice*.log beside the takes); recording them with one", flush=True)
        todo = out / "todo0.jsonl"
        write_whole(todo, "\n".join(json.dumps(j) for j in lost) + "\n")
        with (out / "voice-again.log").open("w", encoding="utf-8") as said:
            subprocess.run([CHATTERBOX_PY, WORKER, "--ckpt", CKPT, "--jobs", str(todo)], check=True, stdout=said, stderr=said)
        if missing := [Path(j["out"]).name for j in lost if not whole(Path(j["out"]))]:
            raise SystemExit(f"the voice could not record {', '.join(missing[:10])}: the reason is in {out / 'voice-again.log'}")


def held_vowel(x: np.ndarray, sr: int, start: float, end: float) -> tuple[int, int]:
    """Where the first vowel of a word is held: the loud voiced stretch after its first consonant, in samples."""
    win, hop = int(0.02 * sr), int(0.005 * sr)
    a, b = max(0, int((start - 0.04) * sr)), min(len(x), int((end + 0.04) * sr))
    level = np.array([float(np.sqrt((x[p:p + win] ** 2).mean())) for p in range(a, max(a + 1, b - win), hop)])
    loud = level > 0.55 * level.max()
    first = int(np.argmax(loud))
    last = first + int(np.argmin(loud[first:])) if not loud[first:].all() else len(loud)
    p, q = a + first * hop, a + last * hop
    edge = (q - p) // 6                     # its two ends belong to the consonants beside it
    return p + edge, q - edge


def drawl(x: np.ndarray, sr: int, start: float, end: float, tmp: Path, long: float) -> np.ndarray:
    """The take with one word drawn out: only its vowel gets longer, at the same pitch and in the same voice."""
    f = int(0.012 * sr)
    p, q = held_vowel(x, sr, start, end)
    if p < f or q - p < 3 * f or q + f >= len(x) or (q - p) / sr >= long:
        return x
    save_wav(tmp, x[p:q], sr)
    how = f"rubberband=tempo={(q - p) / sr / long}:formant=preserved:transients=smooth:pitchq=quality:window=long"
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(tmp), "-af", how, "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    mid, r = np.frombuffer(raw, np.float32), np.linspace(0, 1, f, dtype=np.float32)
    if len(mid) < 2 * f:        # the filter gives nothing back for a vowel under about 50 ms: the word stays as spoken
        return x
    level = lambda y: float(np.sqrt((y ** 2).mean())) + 1e-6
    mid = mid * (level(x[p:q]) / level(mid))

    def fade(one: np.ndarray, two: np.ndarray) -> np.ndarray:
        return np.concatenate([one[:-f], one[-f:] * (1 - r) + two[:f] * r, two[f:]])

    return fade(fade(x[:p + f], mid), x[q - f:])


def animal(clips: list[Path], td: Path) -> list[float]:
    """How much each clip sounds like an animal or a wail, by the sound listener."""
    write_whole(td / "drawl.json", json.dumps([str(c) for c in clips]))
    if not SOUND_MODEL:
        return [0.0] * len(clips)
    subprocess.run([CHATTERBOX_PY, "-I", LISTENER, "--model", SOUND_MODEL, "--clips", str(td / "drawl.json"), "--out", str(td / "drawl-heard.json")], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    heard = json.loads((td / "drawl-heard.json").read_text(encoding="utf-8"))
    return [max(heard.get(str(c), {}).get(x, 0.0) for x in NOT_SPEECH) for c in clips]


def finish_quip(whisper, take: Take, picked: Path) -> str:
    """Draw out the marked words of a quip, as far as it still sounds like a person and every word is still heard. Returns what
    was done, for picks.json."""
    words = stretch_after(take)
    if not words:
        return ""
    before, tries = picked.read_bytes(), []
    for n, long in enumerate(DRAWL_S):
        x = pcm(picked, SR)
        spoken = len(x)
        made = picked.with_name(f"{picked.stem}-drawl{n}.wav")
        for word in words:
            save_wav(made, x, SR)
            segs, _ = whisper.transcribe(pcm(made, 16000), language="en", beam_size=5, word_timestamps=True)
            at = next((w for s in segs for w in s.words if word in w.word.lower()), None)
            if at is not None:
                x = drawl(x, SR, at.start, at.end, picked.with_suffix(".word.wav"), long)
        if len(x) <= spoken:
            continue                    # nothing was drawn out
        save_wav(made, x, SR)
        segs, _ = whisper.transcribe(trim_silence(pcm(made, 16000), 16000), language="en", beam_size=5)
        if line_error(scored_text(take), heard_words(take, " ".join(s.text.strip() for s in segs)), SAYS) <= MAX_WER:
            tries.append((long, made))
    if tries:
        plain, *odd = animal([picked, *(m for _, m in tries)], picked.parent)
        for (long, made), much in zip(tries, odd, strict=True):
            if much <= plain + NOT_SPEECH_RISE:
                picked.write_bytes(made.read_bytes())
                return f"{long} s"
    picked.write_bytes(before)
    print(f"listen: {', '.join(words)} could not be drawn out cleanly and stays as spoken: {take.text[:60]}", flush=True)
    return "not drawn out"


def card_free_mb() -> int:
    """Free memory on the graphics card, 0 when it cannot be read."""
    try:
        return int(subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader,nounits"], capture_output=True,
                                  text=True, check=True, timeout=20).stdout.split()[0])
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        return 0


def loading_mb() -> int:
    """What test pictures that have only just started are about to take on the card."""
    try:
        conn = connect(config.var_dir() / "engine.db")
        try:
            return SEAT_MB * fresh_seats(conn, datetime.now(UTC))
        finally:
            conn.close()
    except (OSError, sqlite3.Error):
        return 0


def copies() -> int:
    """How many copies of the voice fit on the card now, COPIES at most."""
    return max(1, min(COPIES, (card_free_mb() - loading_mb()) // COPY_MB))


def card_share(free_mb: int, n: int) -> int | None:
    """The most each of several copies may hold. A copy grows in the middle of a take, and once the card is full the rest goes to
    the computer's own memory: three copies fell from about 30 takes a minute to one every two minutes that way."""
    return free_mb // n - OUTSIDE_MB if n > 1 and free_mb // n > OUTSIDE_MB else None


def live_picks(picks: dict, lines: int) -> dict:
    """The picks of an earlier run without lines the script no longer has."""
    return {k: v for k, v in picks.items() if int(k) < lines}


def save_wav(path: Path, x: np.ndarray, sr: int) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(x, -1, 1) * 32767).astype("<i2").tobytes())


def find_sounds(whisper, takes: list[Take], idx: list[int], n: int, td: Path) -> dict[str, dict]:
    """For every take of a line with a sound in it: where the sound is and how surely it was heard. The gap is cut out and
    given to the sound listener by itself."""
    found, clips = {}, []
    for i in idx:
        if not takes[i].act:
            continue
        for k in range(take_count(takes[i], n)):
            x = trim_silence(pcm(td / f"{i:03d}-{k}.wav", 16000), 16000)
            segs, _ = whisper.transcribe(x, language="en", beam_size=5, word_timestamps=True)
            words = [(w.word.strip(), w.start, w.end) for s in segs for w in s.words]
            a, b = act_words(takes[i], words, len(x) / 16000)
            gap = td / f"{i:03d}-{k}-gap.wav"
            save_wav(gap, x[int(a * 16000):max(int(b * 16000), int(a * 16000) + 3200)], 16000)
            clips.append(str(gap))
            found[f"{i}-{k}"] = {"at": [round(a, 3), round(b, 3)], "gap": str(gap)}
    if not clips:
        return {}
    if not SOUND_MODEL:                 # no sound listener: where the sound is, but not whether it is there
        return {key: {**row, "sound": None} for key, row in found.items()}
    write_whole(td / "gaps.json", json.dumps(clips))
    subprocess.run([CHATTERBOX_PY, "-I", LISTENER, "--model", SOUND_MODEL, "--clips", str(td / "gaps.json"), "--out", str(td / "heard.json")], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    heard = json.loads((td / "heard.json").read_text(encoding="utf-8"))
    for key, row in found.items():
        labels = heard.get(row["gap"], {})
        act = takes[int(key.split("-")[0])].act
        animal = max(labels.get(x, 0.0) for x in ANIMALS) > 0.1
        row["sound"] = 0.0 if animal else max(labels.get(x, 0.0) for x in LABELS[act])
    return found


def score(whisper, takes: list[Take], i: int, n: int, td: Path, sounds: dict[str, dict]) -> list[TakeScore]:
    out, want = [], scored_text(takes[i])
    for k in range(take_count(takes[i], n)):
        x = trim_silence(pcm(td / f"{i:03d}-{k}.wav", 16000), 16000)
        segs, _ = whisper.transcribe(x, language="en", beam_size=5)
        raw = " ".join(s.text.strip() for s in segs)
        heard = min(raw, heard_words(takes[i], raw), key=lambda h: line_error(want, h, SAYS))
        sound = None if not takes[i].act else sounds[f"{i}-{k}"]["sound"]
        if takes[i].act == "clear throat" and sound is not None and "ahem" in raw.lower():
            sound = max(sound, 0.5)
        out.append(TakeScore(k, line_error(want, heard, SAYS), pitch_spread(x, 16000), len(takes[i].text) / max(0.2, len(x) / 16000),
                             stray_words(want, heard, SAYS),
                             named=line_error(want, heard, SAYS) >= line_error(want, heard), sound=sound))
    return out


def usual_pitch(takes: list[Take], td: Path) -> float:
    """The narrator's usual pitch in Hz: the median over the plain lines recorded so far, 0 when there are none."""
    plain = [td / f"{i:03d}-0.wav" for i, t in enumerate(takes) if t.energy <= 3 and not t.role and not t.wry]
    found = [p for f in plain if f.exists() and (p := median_pitch(pcm(f, 16000), 16000))]
    return float(np.median(found)) if found else 0.0


def with_shift(scores: list[TakeScore], i: int, td: Path, usual: float) -> list[TakeScore]:
    """Each take's pitch against the narrator's usual one, in semitones."""
    pitch = {s.take: median_pitch(pcm(td / f"{i:03d}-{s.take}.wav", 16000), 16000) for s in scores} if usual else {}
    return [replace(s, shift=12 * math.log2(pitch[s.take] / usual)) if pitch.get(s.take) else s for s in scores]


def join(takes: list[Take], td: Path, out: Path, acts: dict[int, tuple[float, float]] | None = None) -> list[dict]:
    clips = [trim_silence(pcm(td / f"{i:03d}.wav", SR), SR) for i in range(len(takes))]
    rows = timeline(takes, [len(c) / SR for c in clips], acts)
    total = np.zeros(int((rows[-1]["end"] + 0.5) * SR), np.float32)
    rms = [float(np.sqrt((c ** 2).mean())) for c in clips]
    ref = float(np.median(rms))
    for r, c, lev in zip(rows, clips, rms, strict=True):
        gain = float(np.clip((ref / lev) ** 0.6, 0.7, 1.5))      # even out takes, quiet lines stay a little quieter
        f = min(len(c) // 2, int(0.012 * SR))
        env = np.ones(len(c), np.float32)
        env[:f], env[-f:] = np.linspace(0, 1, f), np.linspace(1, 0, f)
        s = int(r["start"] * SR)
        total[s:s + len(c)] += c * gain * env
    save_wav(out / "narration.wav", total, SR)
    (out / "lines.json").write_text(json.dumps(rows, indent=1), encoding="utf-8")
    return rows


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("script")
    ap.add_argument("out")
    ap.add_argument("--takes", type=int, default=5)
    ap.add_argument("--only", default="")
    ap.add_argument("--join", action="store_true", help="only re-join the picked takes")
    ap.add_argument("--rescore", action="store_true", help="re-pick from the recorded takes")
    ap.add_argument("--seed", type=int, default=11)
    ap.add_argument("--again", action="store_true", help="with --only: lines that have all their takes get new ones")
    ap.add_argument("--reference", required=True, help="the channel's voice, var/voices/<brand>/reference.wav; its calm and fired clips lie beside it")
    a = ap.parse_args()
    global REFERENCE
    if not Path(a.reference).is_file():
        raise SystemExit(f"no voice to copy: put a few seconds of one in {a.reference}")
    REFERENCE = Path(a.reference).resolve()
    global CHATTERBOX_PY, CKPT, SOUND_MODEL
    CHATTERBOX_PY, CKPT = config.require("chatterbox_python"), config.require("chatterbox_model")
    whisper_model = config.require("whisper_model")
    SOUND_MODEL = config.require("sound_model") if config.get("sound_model") else ""
    out = Path(a.out)
    td = out / "takes2"
    td.mkdir(parents=True, exist_ok=True)
    script = Path(a.script).read_text(encoding="utf-8")
    SAYS.update(voice_settings(REFERENCE).get("say", {}) | parse_says(script))
    takes = parse_performance(script)
    idx = [int(x) for x in a.only.split(",") if x] or list(range(len(takes)))
    said, hooks = split_cold(takes)
    if not (a.only or a.join or a.rescore or a.again) and standing(out, [t.text for t in said], [takes[i].text for _, i in sorted(hooks.items())]):
        print("this recording is already there, word for word: nothing to do (--again records it anew)", flush=True)
        return 0
    add_cuda_dll_dirs()
    from faster_whisper import WhisperModel
    picks_path = out / "picks.json"
    picks = live_picks(json.loads(picks_path.read_text()) if picks_path.exists() else {}, len(takes))
    if not (a.join or a.rescore):
        print(f"{len(idx)} lines x {a.takes} takes", flush=True)
        seeds = line_seeds(takes, idx, a.takes, td, a.seed, a.again)
        record(takes, idx, a.takes, td, seeds)
        if not a.only:
            write_whole(out / "voice.json", json.dumps({"model": MODEL, "reference": str(REFERENCE)}))
    whisper = WhisperModel(whisper_model, device="cuda", compute_type="float16")
    usual = 0.0 if a.join else usual_pitch(takes, td)
    chosen: dict[int, tuple[list[TakeScore], TakeScore]] = {}
    sounds: dict[str, dict] = {}
    todo = [] if a.join else idx
    for n in (a.takes, a.takes + MORE_TAKES):
        if n > a.takes:
            todo = [i for i in todo if misread(chosen[i][1], MAX_WER)]
            if a.rescore:                      # nothing is recorded now, but takes from an earlier second go count
                todo = [i for i in todo if all((td / f"{i:03d}-{k}.wav").exists() for k in range(take_count(takes[i], n)))]
            elif todo:
                print(f"no right take of lines {todo}: {MORE_TAKES} more of each", flush=True)
                record(takes, todo, n, td, seeds)
        if not todo:
            break
        sounds |= find_sounds(whisper, takes, todo, n, td)
        for done, i in enumerate(todo, 1):
            if done % 25 == 0:                  # a sign of life: choosing the takes of a film is minutes of silence otherwise
                print(f"{done} of {len(todo)} lines checked", flush=True)
            scores = score(whisper, takes, i, n, td, sounds)
            even = voice_settings(REFERENCE).get("steady")
            if takes[i].role == "boom" or takes[i].wry or even:
                scores = with_shift(scores, i, td, usual)
            chosen[i] = scores, choose_take(scores, MAX_WER, takes[i].pace, even is not None, even or 0.0, takes[i].wry)
    for i, (scores, best) in chosen.items():
        if not best.named:
            print(f"listen: line {i}, no good take was heard with its name as written: {takes[i].text[:60]}", flush=True)
        if takes[i].act and best.sound is not None and best.sound < SOUND_HEARD:
            print(f"listen: line {i}, no {takes[i].act} was heard in the best take: {takes[i].text[:60]}", flush=True)
        (td / f"{i:03d}.wav").write_bytes((td / f"{i:03d}-{best.take}.wav").read_bytes())
        drawn = finish_quip(whisper, takes[i], td / f"{i:03d}.wav")
        picks[str(i)] = {"take": best.take, "wer": round(best.wer, 3), "spread": round(best.spread, 2),
                         "cps": round(best.cps, 1), "strays": best.strays, "shift": round(best.shift, 1), "all": [round(s.spread, 1) for s in scores]}
        if drawn:
            picks[str(i)]["drawn"] = drawn
        if takes[i].act:
            picks[str(i)] |= {"act": takes[i].act, "sound": round(best.sound or 0, 2), "at": sounds[f"{i}-{best.take}"]["at"]}
    picks_path.write_text(json.dumps(picks, indent=1))
    episode, cold = split_cold(takes)          # the Shorts section is last, so episode indices are take indices
    acts = {int(k): tuple(v["at"]) for k, v in picks.items() if v.get("at") and v.get("sound", 0) >= SOUND_HEARD and int(k) < len(takes)}
    rows = join(episode, td, out, acts)
    if cold:
        secs, cwords = {}, {}
        for i in cold.values():
            x = trim_silence(pcm(td / f"{i:03d}.wav", 16000), 16000)
            secs[i] = round(len(x) / 16000, 3)
            csegs, _ = whisper.transcribe(x, language="en", beam_size=5, word_timestamps=True)
            cwords[i] = word_rows(csegs)
        (out / "cold.json").write_text(json.dumps(cold_manifest(takes, cold, secs, cwords, acts), indent=1), encoding="utf-8")
    segs, _ = whisper.transcribe(pcm(out / "narration.wav", 16000), language="en", beam_size=5, word_timestamps=True)
    words = word_rows(segs)
    write_whole(out / "words.json", json.dumps(words))
    bad = [(int(k), v["wer"], takes[int(k)].text[:50]) for k, v in picks.items() if v["wer"] > MAX_WER]
    spread = float(np.median([v["spread"] for v in picks.values()]))
    print(json.dumps({"lines": len(rows), "seconds": round(rows[-1]["end"], 1), "median_spread_st": round(spread, 2), "over_wer": bad}))
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
