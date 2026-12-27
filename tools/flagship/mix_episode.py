"""Mix an episode from <dir>/plan.json and <dir>/voice.wav: voice, music levelled in the phone band, ambience, sound effects,
mastered to -14 LUFS. Fails if the music can't be heard or fights the voice.
    mix_episode.py <dir> <picture.mp4 | -> <out.mp4 | out.wav>"""
import json
import random
import re
import subprocess
import sys
import wave
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from clipnet.flagship.ambience import ambience_layer  # noqa: E402
from clipnet.flagship.effects import seat, thin  # noqa: E402
from clipnet.flagship.mix import band_rms_db, check_balance, music_bed, music_line  # noqa: E402

LIB = ROOT / "media/library"
SR = 48000
GAP_DB = 11.5
# -2.9 dBFS before the AAC encoder, which overshoots by 1 to 3 dB; each lower step is tried only if the file needs it.
# The overshoot is not steady: one click over a word's first consonant can come out at +0.7, +0.9 and
# -0.7 dBFS for the first three steps (the limited audio itself peaked at -4.7), so two more steps follow. Every step
# costs about 0.3 LU of loudness.
LIMITS = (0.72, 0.64, 0.57, 0.50, 0.45)
MAX_PEAK = -1.0


def pcm(path: Path, channels: int = 2) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", str(channels), "-ar", str(SR), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, channels).copy()


def sound_files(cue: str, brand: str | None) -> list[Path]:
    """The channel's own sounds for a cue (media/library/sfx/kits/<brand>/), else the shared ones."""
    own = sorted((LIB / "sfx/kits" / brand / cue).glob("*.wav")) if brand else []
    return own or sorted((LIB / "sfx" / cue).glob("*.wav"))


def sfx_layer(plan: dict, n: int, brand: str | None = None, voice: np.ndarray | None = None) -> np.ndarray:
    """The thinned effects, each with its peak on its event and, when the voice is given, below it."""
    lay = np.zeros((n, 2), dtype=np.float32)
    rng = random.Random(1)
    cache: dict[str, list[Path]] = {}
    clips: dict[Path, np.ndarray] = {}
    events = thin(plan["sfx"], plan["lines"], plan["fps"])
    if voice is not None:
        events = seat(events, plan["lines"], plan["fps"], voice, SR)
    for ev in events:
        if ev["cue"] not in cache:
            cache[ev["cue"]] = sound_files(ev["cue"], brand)
        files = cache[ev["cue"]]
        if not files:
            raise SystemExit(f"no SFX for cue {ev['cue']!r}")
        chosen = rng.choice(files)
        if chosen not in clips:
            clips[chosen] = pcm(chosen)
        clip = clips[chosen]
        clip = clip / max(1e-6, float(np.abs(clip).max())) * 10 ** (ev["gain"] / 20)
        a = int(ev["at"] / plan["fps"] * SR) - int(np.abs(clip).max(1).argmax())
        clip, a = clip[max(0, -a):], max(0, a)
        b = min(n, a + len(clip))
        if b > a:
            lay[a:b] += clip[: b - a]
    return lay


def main() -> int:
    d, picture, out = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
    plan = json.loads((d / "plan.json").read_text(encoding="utf-8"))
    mix(plan, pcm(d / "voice.wav", 1)[:, 0], out, picture, d / "mix_pre.wav", brand=d.resolve().name.split("-")[0])
    return 0


def mix(plan: dict, v: np.ndarray, out: Path, picture: str = "-", pre: Path | None = None,
        brand: str | None = None) -> float:
    """Mix a plan's voice, music, ambience and effects, master to -14 LUFS into `out`; returns the music gap in dB.
    Raises MixError when the music can't be heard or fights the voice, SystemExit when the true peak won't come down."""
    n = int(plan["seconds"] * SR)
    voice = np.zeros(n, np.float32)
    voice[: min(n, len(v))] = v[:n]
    segments = [{**m, "audio": pcm(LIB / "music/cc0" / f"{m['track']}.flac")} for m in plan["music"]]
    bed = music_bed(segments, plan["lines"], voice, SR, gap_db=GAP_DB)
    for m in plan["music"]:
        rows = [x for x in plan["lines"] if m["from"] <= x["start"] < m["to"]]
        print(f"  {m['track']:24s} {check_balance(voice, bed, rows, SR):.1f} dB under the voice")
    gap = check_balance(voice, bed, plan["lines"], SR)
    print(music_line(gap))
    amb, fx = ambience_layer(plan.get("ambience", []), n, SR), sfx_layer(plan, n, brand, voice)
    heard = len({e["gesture"] for e in thin(plan["sfx"], plan["lines"], plan["fps"])})
    print(f"{heard} effects, {heard / max(1e-6, plan['seconds'] / 60):.0f} a minute (the plan asked for {len(plan['sfx'])})")
    print(f"ambience {band_rms_db(amb, SR):.1f} dBFS, effects {band_rms_db(fx, SR):.1f} dBFS, voice {band_rms_db(voice, SR):.1f} dBFS (phone band)")
    mix = voice[:, None].repeat(2, axis=1) + bed + amb + fx
    pre = pre or out.with_name(out.stem + "_pre.wav")
    with wave.open(str(pre), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((np.clip(mix / max(1.0, float(np.abs(mix).max())), -1, 1) * 32767).astype("<i2").tobytes())
    first = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(pre), "-af", "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"],
                           capture_output=True, text=True).stderr
    m = json.loads(first[first.rindex("{"):first.rindex("}") + 1])
    base = (f"loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
            f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    src = ["-i", str(pre)] if picture == "-" else ["-i", picture, "-i", str(pre), "-map", "0:v", "-map", "1:a", "-c:v", "copy"]
    enc = ["-c:a", "pcm_s16le"] if out.suffix == ".wav" else ["-c:a", "aac", "-b:a", "256k", "-movflags", "+faststart"]
    peak = 0.0
    for limit in LIMITS:
        ln = f"{base},aresample=192000,alimiter=limit={limit}:level=false:attack=2:release=40,aresample=48000"
        subprocess.run(["ffmpeg", "-v", "error", "-y", *src, "-af", ln, *enc, str(out)], check=True)
        check = subprocess.run(["ffmpeg", "-hide_banner", "-i", str(out), "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"], capture_output=True, text=True).stderr
        print(f"limit {limit}:", " ".join(check[check.rindex("Summary:"):].split())[:240])
        peak = float(re.findall(r"Peak:\s+(-?[0-9.]+) dBFS", check)[-1])
        if peak <= MAX_PEAK:
            return gap
    raise SystemExit(f"true peak {peak} dBFS is over {MAX_PEAK}; the mix may not ship")


if __name__ == "__main__":
    raise SystemExit(main())
