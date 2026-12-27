"""Plan one film from its data file and the recorded narration: scene timing, mouth track, sound list,
ambience, music, holds and the Shorts. The work is in clipnet/flagship/planner.py; this file reads and writes
files.

    .venv/Scripts/python.exe -I tools/flagship/plan_film.py <brand> <ep>
    .venv/Scripts/python.exe -I tools/flagship/plan_film.py <brand> <ep> --check [--film <path>]
    .venv/Scripts/python.exe -I tools/flagship/plan_film.py <brand> <ep> --stand-in     (no recording yet)

Reads video/src/brands/<brand>/films/<ep>/film.json, video/src/brands/<brand>/sound.json and, from
var/episodes/<brand>-<ep>/, narration.wav, lines.json, words.json and cold.json. Writes plan.json, voice.wav
and shorts.json there, and video/src/brands/<brand>/episodes/<ep>.ts and <ep>-shorts.ts. Every problem is
printed (one per line) and the exit code is 1 before anything is written. `--check` writes nothing into the
episode folder or the video tree: it writes the resolved film to var/tmp/film-check/<brand>-<ep>.json and
prints that path. With no recording it counts 3-second stand-in lines from the newest
docs/episodes/*-<brand>-<ep>-performance.md; the checks that need real timing are then printed under
"unchecked until recorded:" and do not fail the check.
A `shorts` set (standalone Shorts, clipnet/flagship/shorts_set.py) has each hook put in front of its lines before
anything is planned. `--stand-in`, with no recording yet, writes only the two scene data files of the video tree from
stand-in times, so the film can be drawn; the real plan run overwrites them.
CLIPNET_VAR overrides the data folder (default var/ in the repository)."""
import argparse
import json
import os
import re
import subprocess
import sys
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from clipnet import settings
from clipnet.flagship import shorts_set
from clipnet.flagship.episode import pad_voice
from clipnet.flagship.film_layout import layout_problems
from clipnet.flagship.flash_check import flash_problems
from clipnet.flagship.footage import footage_problems, read_manifest
from clipnet.flagship.music_check import missing_music, music_artists
from clipnet.flagship.performance import parse_performance, split_cold, trim_silence
from clipnet.flagship.planner import (
    LEAD,
    STAND_IN_SECONDS,
    TAIL,
    UNCHECKED,
    Built,
    build,
    film_object,
    film_ts,
    prepare,
    shorts_json,
    shorts_props,
    shorts_ts,
    stand_in_lines,
    summary,
)
from clipnet.flagship.planner_check import check, music_problems
from clipnet.flagship.recorded import read_recorded, recorded_problems
from clipnet.flagship.roster import RosterKinds, chapter_summary, read_kinds
from clipnet.flagship.rowgate import (
    film_record,
    previous_films,
    prior_record,
    structure_problems,
)
from clipnet.flagship.runner import newest_script
from clipnet.flagship.sound_check import sound_problems

SAFE_NAME = re.compile(r"[A-Za-z0-9_-]+")
BAD_INPUT_EXIT = 2
MAX_STAND_IN_LINES = 10_000
RECORDING = ("lines", "words", "cold")
EARLY_ROW = "row check (early, never fails): "
EARLY_ROW_PREVIOUS = 5
Inputs = tuple[RosterKinds | None, dict | None, list[str]]   # roster kinds, footage manifest, why unusable


@dataclass(frozen=True)
class Job:
    brand: str
    ep: str
    root: Path
    var: Path
    film_path: Path | None = None

    @property
    def episode(self) -> Path:
        return self.var / "episodes" / f"{self.brand}-{self.ep}"

    @property
    def brand_dir(self) -> Path:
        return self.root / "video/src/brands" / self.brand

    @property
    def film_file(self) -> Path:
        return self.film_path or self.brand_dir / "films" / self.ep / "film.json"

    @property
    def out_dir(self) -> Path:
        return self.brand_dir / "episodes"


@dataclass(frozen=True)
class Verdict:
    data: dict[str, Any]
    note: str
    hard: list[str]     # files, identity and structure: the run cannot go on
    soft: list[str]     # what needs the recording: a failure only when there is one
    kinds: RosterKinds | None = None
    voice: tuple[np.ndarray, int] | None = None      # a set's narration with the hooks in it


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="plan_film.py", description="Plan one film from film.json.")
    ap.add_argument("brand")
    ap.add_argument("ep")
    ap.add_argument("--check", action="store_true", help="validate only; write the resolved film to var/tmp")
    ap.add_argument("--stand-in", action="store_true",
                    help="not recorded yet: write the scene data files from stand-in times")
    ap.add_argument("--film", default=None, help="with --check: read this film.json instead")
    return ap


def _stop(lines: list[str], code: int = 1) -> None:
    for line in lines:
        print(line)
    raise SystemExit(code)


def _load(paths: dict[str, Path], probs: list[str]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, path in paths.items():
        try:
            out[key] = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            probs.append(f"{path} is missing")
        except (OSError, ValueError) as err:
            probs.append(f"cannot read {path}: {err}")
    return out


def _newest_script(job: Job) -> Path | None:
    """The newest performance script of the film (the runner's lookup), or None when there is none."""
    try:
        return newest_script(job.root, job.brand, job.ep)
    except ValueError:
        return None


def _stand_in(job: Job, film: Any, probs: list[str]) -> tuple[list[dict] | None, str]:
    """(stand-in lines, what to tell the user) when the narration is not recorded yet."""
    script = _newest_script(job)
    if script is not None:
        try:
            every = parse_performance(script.read_text(encoding="utf-8"))
            takes = shorts_set.ordered(every) if shorts_set.is_set(film) else split_cold(every)[0]
        except (OSError, ValueError) as err:
            probs.append(f"{script.name}: {err}")
            return None, ""
        if not takes:
            probs.append(f"{script.name} has no narration lines")
            return None, ""
        if shorts_set.is_set(film):
            return shorts_set.stand_in_lines(takes), f"no recording yet: {len(takes)} lines timed by their words"
        note = f"no recording yet: {len(takes)} stand-in lines of {STAND_IN_SECONDS:.1f} s from {script.name}"
        return stand_in_lines([(t.beat, t.text) for t in takes]), note
    n = film.get("lines") if isinstance(film, dict) else None
    if not (isinstance(n, int) and not isinstance(n, bool) and 0 < n <= MAX_STAND_IN_LINES):
        probs.append("no recording and no performance script, and film.json has no usable 'lines' count")
        return None, ""
    note = (f"no recording and no performance script, so film.json's {n} lines stand in, "
            f"{STAND_IN_SECONDS:.1f} s each")
    return stand_in_lines([("", "")] * n), note


def _samples(path: Path) -> tuple[np.ndarray, int]:
    with wave.open(str(path)) as w:
        sr, raw = w.getframerate(), np.frombuffer(w.readframes(w.getnframes()), np.int16)
    return raw.astype(np.float32) / 32768, sr


def _hook_audio(path: Path, sr: int) -> np.ndarray:
    """A recorded hook take at the narration's rate, silence trimmed."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(sr), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return trim_silence(np.frombuffer(raw, np.float32), sr)


def _splice(job: Job, data: dict[str, Any]) -> tuple[dict[str, Any], np.ndarray, int]:
    """A set's recording with each hook in front of its lines: (data, audio, rate)."""
    narration, sr = _samples(job.episode / "narration.wav")
    hooks = {s: _hook_audio(job.episode / c["file"], sr) for s, c in data["cold"].items()}
    audio, lines, words = shorts_set.splice(data["lines"], data["words"], data["cold"], narration, hooks, sr)
    return {**data, "lines": lines, "words": words}, audio, sr


def _identity(job: Job, film: Any) -> list[str]:
    if not isinstance(film, dict):
        return []
    return [f"film.json is for {what} '{film[key]}', not '{want}'" for key, what, want in
            (("brand", "brand", job.brand), ("ep", "episode", job.ep))
            if isinstance(film.get(key), str) and film[key] != want]


def _layout(film: dict, lines: list[dict]) -> list[str]:
    """Layout findings in the film's sheet scenes. They need the recording's timings, so they are
    skipped until there is one and count with the timing problems after."""
    try:
        return layout_problems(film, lines)
    except (KeyError, IndexError, TypeError, ValueError) as err:
        return [f"layout check could not read the film: {err}"]


def _flashes(job: Job, data: dict[str, Any], kinds: RosterKinds | None) -> list[str]:
    """Pictures covered before anyone can see them, in the film with its cues as frames."""
    try:
        return flash_problems(film_object(data["film"], prepare(data["film"], data["lines"]), np.zeros(0, np.int16), 1000, kinds))
    except (KeyError, IndexError, TypeError, ValueError) as err:
        return [f"flash check could not read the film: {err}"]


def _brand_inputs(job: Job) -> Inputs:
    """The brand's roster types (`scenes/roster.json`) and the film's footage manifest (`footage.json` beside
    film.json); a file that is there but cannot be used is a hard problem."""
    kinds, why = read_kinds(job.brand_dir)
    manifest, bad = read_manifest(job.film_file.parent)
    return kinds, manifest, [w for w in (why, bad) if w]


def _quoted(job: Job, film: object) -> list[str]:
    """Answers on screen against the recording `recorded.json` (beside film.json) names; a manifest that is
    there but cannot be used is a problem."""
    if not isinstance(film, dict):
        return []
    manifest, bad = read_recorded(job.film_file.parent)
    return [bad] if bad else recorded_problems(film, manifest, job.root)


def _validate(job: Job, one_piece: bool, stand_in: bool, inputs: Inputs | None = None) -> Verdict:
    kinds, manifest, unusable = inputs if inputs is not None else _brand_inputs(job)
    hard: list[str] = list(unusable)
    paths = {"film": job.film_file, "recipes": job.brand_dir / "sound.json"}
    if not stand_in:
        paths |= {k: job.episode / f"{k}.json" for k in RECORDING}
        if not (job.episode / "narration.wav").is_file():
            hard.append(f"{job.episode / 'narration.wav'} is missing")
    data = _load(paths, hard)
    note = ""
    if stand_in and "film" in data:
        data["lines"], note = _stand_in(job, data["film"], hard)
        data |= {"words": [], "cold": {}}
    if not all(k in data for k in paths) or (stand_in and data.get("lines") is None):
        return Verdict(data, note, hard, [])
    voice = None
    if shorts_set.is_set(data["film"]):
        one_piece, kinds = False, None           # no film around them: no set piece, no roster
        if not stand_in and not hard:
            try:
                data, *voice = _splice(job, data)
            except (OSError, ValueError, KeyError, TypeError, wave.Error, subprocess.CalledProcessError) as err:
                return Verdict(data, note, [f"cannot put the hooks in front of their lines: {err}"], [])
    hard += _identity(job, data["film"])
    hard += [] if job.ep == "gallery" else music_problems(data["film"])      # a gallery is never mixed
    hard += [] if job.ep == "gallery" else sound_problems(data["film"], data["recipes"], job.brand, job.root / "media/library/sfx")
    artists = music_artists(job.root / "media/library/music/LICENSES")
    hard += missing_music(data["film"], {p.stem for p in (job.root / "media/library/music/cc0").glob("*.flac")}, artists)
    structure, timing = check(data["film"], data["lines"], data["recipes"], data["cold"], data["words"],
                              one_piece=one_piece, stand_in=stand_in, kinds=kinds)
    if not (hard or structure or stand_in):      # stand-in timings would place every piece wrongly
        timing = timing + _layout(data["film"], data["lines"]) + _flashes(job, data, kinds)
    footage = footage_problems(data["film"], manifest, job.root / "video/public") \
        if isinstance(data["film"], dict) else []
    return Verdict(data, note, hard + structure + footage + _quoted(job, data["film"]), timing, kinds,
                   tuple(voice) if voice else None)


def _publish(texts: dict[Path, str], ready: dict[Path, Path], marker: Path | None = None) -> None:
    """Write each text beside its target, then move every file into place: first the `ready` temp files
    (already written; temp -> target), then the texts in the order given. `marker` is the file whose existence
    says the step is done: pass it as the last text. A stale marker from an earlier run is removed
    before the first move, so nobody reads an old marker beside new files, and an error leaves it missing.
    Nothing stays behind as a .tmp file, whatever happens."""
    temps = {path.with_name(path.name + ".tmp"): path for path in texts}
    moves = {**ready, **temps}
    try:
        for tmp, path in temps.items():
            tmp.parent.mkdir(parents=True, exist_ok=True)
            tmp.write_text(texts[path], encoding="utf-8", newline="\n")
        if marker is not None:
            marker.unlink(missing_ok=True)
        for tmp, path in moves.items():
            os.replace(tmp, path)
    finally:
        for tmp in moves:
            tmp.unlink(missing_ok=True)


def _write_set_voice(path: Path, audio: np.ndarray, sr: int) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes())


def _write_all(job: Job, data: dict[str, Any], kinds: RosterKinds | None,
               spliced: tuple[np.ndarray, int] | None = None) -> Built:
    d, out = job.episode, job.out_dir
    voice_tmp = d / "voice.wav.tmp"
    source = d / "narration.wav"
    if spliced is not None:
        source = d / "set.wav"
        _write_set_voice(source, *spliced)
    try:
        voice, sr = pad_voice(source, voice_tmp, LEAD, TAIL)
        b = build(data["film"], data["lines"], data["words"], data["cold"], data["recipes"], voice, sr,
                  kinds=kinds)
        props = shorts_props(b.shorts, job.brand, job.ep)
        plan = d / "plan.json"      # last: the board marks the plan step done when this file exists
        texts = {d / "shorts.json": shorts_json(b.shorts), out / f"{job.ep}.ts": film_ts(job.ep, b.ts),
                 out / f"{job.ep}-shorts.ts": shorts_ts(job.ep, props), plan: json.dumps(b.plan, indent=1)}
        _publish(texts, {voice_tmp: d / "voice.wav"}, marker=plan)
    finally:
        voice_tmp.unlink(missing_ok=True)
    return b


def _write_resolved(job: Job, data: dict[str, Any], kinds: RosterKinds | None) -> Path:
    """The film with its cues as frames, under var/tmp/film-check (the mouth is shut: no voice is read)."""
    film = film_object(data["film"], prepare(data["film"], data["lines"]), np.zeros(0, np.int16), 1000, kinds)
    target = job.var / "tmp" / "film-check" / f"{job.brand}-{job.ep}.json"
    _publish({target: json.dumps(film, ensure_ascii=False, indent=1)}, {})
    return target


def _early_row(job: Job, data: dict[str, Any]) -> list[str]:
    """The row-of-videos gate's structure check against the brand's newest earlier films, run before any
    render so a film that repeats the last one shows up now. Information only: it never fails the check."""
    previous = [prior_record(ep, folder) for ep, folder in
                previous_films(job.var, job.brand, job.ep)[:EARLY_ROW_PREVIOUS]]
    if not previous:
        return []
    t = prepare(data["film"], data["lines"])
    try:
        new = film_record(job.ep, data["film"], {"lines": t.lines, "seconds": t.end})
    except ValueError:
        return []
    return [EARLY_ROW + p for p in structure_problems(new, previous)]


def _chapters(data: dict[str, Any], kinds: RosterKinds | None) -> list[str]:
    if kinds is None:
        return []
    t = prepare(data["film"], data["lines"])
    return chapter_summary(data["film"], t.starts, t.end, t.lines[-1]["end"], kinds)


def _stand_in_voice(words: list[dict], seconds: float, sr: int = 1000) -> np.ndarray:
    """A make-believe voice track, loud during each stand-in word, so a mascot's mouth moves before there is a voice."""
    out = np.zeros(int(seconds * sr), np.int16)
    for n, w in enumerate(words):
        out[int((w["s"] + LEAD) * sr):int((w["e"] + LEAD) * sr) - int(0.08 * sr)] = 9000 + 4000 * (n % 3)
    return out


def _stand_in_cold(job: Job) -> dict[str, dict]:
    """Each Short's cold line at stand-in speed, as cold.json would hold it."""
    every = parse_performance(_newest_script(job).read_text(encoding="utf-8"))
    out = {}
    for take in every:
        if not take.cold:
            continue
        line = {"i": 0, "start": 0.0, "end": max(1.4, shorts_set.SECONDS_PER_WORD * len(take.text.split())),
                "beat": take.beat, "text": take.text}
        out[take.cold] = {"seconds": round(line["end"], 3), "words": shorts_set.stand_in_words([line]), "text": take.text}
    return out


def _stand_in_files(job: Job, one_piece: bool) -> int:
    """The two scene data files of a film or set from stand-in times (by the number of words), so it can be drawn
    before there is a recording."""
    if (job.episode / "lines.json").exists():
        print(f"{job.episode / 'lines.json'} exists: run without --stand-in, which would overwrite real times")
        return BAD_INPUT_EXIT
    v = _validate(job, one_piece, True)
    if v.hard:
        _stop(v.hard)
    film = v.data["film"]
    lines, cold = v.data["lines"], {}
    if not shorts_set.is_set(film):
        if _newest_script(job) is None:
            print("--stand-in needs a performance script in docs/episodes")
            return BAD_INPUT_EXIT
        every = parse_performance(_newest_script(job).read_text(encoding="utf-8"))
        lines, cold = shorts_set.stand_in_lines(split_cold(every)[0]), _stand_in_cold(job)
    words = shorts_set.stand_in_words(lines)
    voice = _stand_in_voice(words, lines[-1]["end"] + LEAD + TAIL)
    b = build(film, lines, words, cold, v.data["recipes"], voice, 1000,
              kinds=None if shorts_set.is_set(film) else v.kinds)
    note = "// Stand-in times, not a recording: the plan step overwrites this file.\n"
    out = job.out_dir
    silent = [{**x, "audio": ""} for x in shorts_props(b.shorts, job.brand, job.ep)]
    _publish({out / f"{job.ep}.ts": note + film_ts(job.ep, b.ts), out / f"{job.ep}-shorts.ts": note + shorts_ts(job.ep, silent)}, {})
    for line in summary(b):
        print(line)
    return 0


def _check(job: Job, one_piece: bool) -> int:
    stand_in = not (job.episode / "lines.json").exists()
    v = _validate(job, one_piece, stand_in)
    hard = list(v.hard)
    target = None
    if not hard:
        try:
            target = _write_resolved(job, v.data, v.kinds)
        except (ValueError, KeyError, TypeError) as err:
            hard.append(f"cannot resolve the film: {err}")
    if target:
        print(target)
    if v.note:
        print(v.note)
    for line in hard:
        print(line)
    if v.soft and stand_in:
        print(UNCHECKED)
    for line in v.soft:
        print(line)
    if not (hard or v.soft):
        print("no problems")
    for line in _early_row(job, v.data) if target and not shorts_set.is_set(v.data["film"]) else []:
        print(line)
    failed = bool(hard) or (bool(v.soft) and not stand_in)
    return 1 if failed else 0


def _var(root: Path) -> Path:
    return settings.var_dir(root)


def main(argv: list[str] | None = None, root: Path | None = None, var: Path | None = None) -> int:
    ap = _parser()
    args = ap.parse_args(argv)
    if args.film and not args.check:
        ap.error("--film only goes with --check")
    for label, value in (("brand", args.brand), ("episode", args.ep)):
        if not SAFE_NAME.fullmatch(value):
            _stop([f"{label} must be letters, digits, - or _ only, got {value!r}"], BAD_INPUT_EXIT)
    root = Path(root) if root else ROOT
    film = Path(args.film) if args.film else None
    job = Job(args.brand, args.ep, root, Path(var) if var else _var(root), film)
    one_piece = True
    if args.stand_in:
        code = _stand_in_files(job, one_piece)
        if code:
            raise SystemExit(code)
        return 0
    if args.check:
        code = _check(job, one_piece)
        if code:
            raise SystemExit(code)
        return 0
    v = _validate(job, one_piece, False)
    if v.hard or v.soft:
        _stop(v.hard + v.soft)
    for line in [*summary(_write_all(job, v.data, v.kinds, v.voice)), *_chapters(v.data, v.kinds)]:
        print(line)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
