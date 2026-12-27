"""Make the demo's sound effects and its music bed from arithmetic, so it mixes without downloading anything.

    .venv/Scripts/python.exe -I tools/make_sounds.py

Writes media/library/sfx/<cue>/*.wav, media/library/music/cc0/demo-bed.flac and that track's licence sheet. A file that is
already there is left alone. They are plain placeholders: replace them with your own sounds. Needs ffmpeg on PATH."""
from __future__ import annotations

import subprocess
import wave
from pathlib import Path

import numpy as np

LIB = Path(__file__).resolve().parents[1] / "media/library"
SR = 48000


def _t(seconds: float) -> np.ndarray:
    return np.arange(int(seconds * SR)) / SR


def _noise(n: int, smooth: int) -> np.ndarray:
    x = np.random.default_rng(n).standard_normal(n + smooth)
    return np.convolve(x, np.ones(smooth) / smooth, mode="valid")[:n]


def cues() -> dict[str, np.ndarray]:
    pop, tick, whoosh, impact, ding = _t(0.12), _t(0.04), _t(0.45), _t(0.5), _t(0.9)
    return {
        "pop": np.sin(2 * np.pi * (300 * pop + 1800 * pop**2)) * np.exp(-pop * 34),
        "tick": np.sin(2 * np.pi * 2100 * tick) * np.exp(-tick * 160),
        "whoosh": _noise(len(whoosh), 14) * np.sin(np.pi * whoosh / whoosh[-1]) ** 2,
        "impact": np.sin(2 * np.pi * (140 * impact - 90 * impact**2)) * np.exp(-impact * 10) + 0.4 * _noise(len(impact), 6) * np.exp(-impact * 45),
        "ding": (np.sin(2 * np.pi * 880 * ding) + 0.5 * np.sin(2 * np.pi * 1320 * ding)) * np.exp(-ding * 5),
    }


def bed() -> np.ndarray:
    """Sixteen seconds of soft plucked chords that loop."""
    chords = ((220.0, 277.2, 329.6), (196.0, 246.9, 293.7), (174.6, 220.0, 261.6), (196.0, 246.9, 329.6))
    out = []
    for chord in chords:
        for step in range(8):
            t = _t(0.5)
            f = chord[(0, 1, 2, 1, 0, 2, 1, 2)[step]] * 2
            note = (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(2 * np.pi * 2 * f * t)) * np.exp(-t * 7) * np.minimum(1, t * 200)
            pad = sum(np.sin(2 * np.pi * x * t) for x in chord) * 0.12 * np.minimum(1, np.minimum(t, t[::-1]) * 20)
            out.append(note * 0.6 + pad)
    return np.concatenate(out)


def save(path: Path, x: np.ndarray) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    x = (x / np.abs(x).max() * 0.7 * 32767).astype("<i2")
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(x.tobytes())


def main() -> int:
    for cue, x in cues().items():
        path = LIB / "sfx" / cue / f"{cue}.wav"
        if not path.is_file():
            save(path, x)
    track = LIB / "music/cc0/demo-bed.flac"
    if not track.is_file():
        tmp = track.with_suffix(".wav")
        save(tmp, bed())
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(tmp), str(track)], check=True)
        tmp.unlink()
    sheet = LIB / "music/LICENSES/made-here/demo-bed.txt"
    sheet.parent.mkdir(parents=True, exist_ok=True)
    sheet.write_text("Artist: tools/make_sounds.py\nLicence: CC0, made in code\n", encoding="utf-8")
    print(f"sounds are in {LIB}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
