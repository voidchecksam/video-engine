"""Which takes of a recording can be kept when it starts again after a stop or a power cut."""
from __future__ import annotations

import json
import os
import time
import wave
from pathlib import Path


def whole(path: Path) -> bool:
    """A take that was written to its end: a readable WAV, as long as its header says, and not only zeros."""
    try:
        with wave.open(str(path), "rb") as w:
            frames, width = w.getnframes(), w.getnchannels() * w.getsampwidth()
            data = w.readframes(frames)
    except (OSError, EOFError, wave.Error):
        return False
    return frames > 0 and len(data) == frames * width and any(data)


def standing(out: Path, said: list[str], cold: list[str]) -> bool:
    """The whole recording is there with these very words. A job can wait an hour for the card, and what was true when it
        got in line may not be when its turn comes."""
    try:
        lines = [r["text"] for r in json.loads((out / "lines.json").read_text(encoding="utf-8"))]
        hooks = [r["text"] for r in json.loads((out / "cold.json").read_text(encoding="utf-8")).values()]
        fresh = (out / "words.json").stat().st_mtime >= (out / "narration.wav").stat().st_mtime
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False
    return fresh and lines == said and hooks == cold


def jobs_left(jobs: list[dict], jobs_file: Path) -> list[dict]:
    """The jobs still to record. A take is kept only when the last run's list has the very same job (words, voice, seed,
    delivery) and its file is whole; any other file of these jobs is deleted, so what is on disk always matches the list."""
    try:
        before = [json.loads(x) for x in jobs_file.read_text(encoding="utf-8").splitlines() if x.strip()]
    except (OSError, ValueError):
        before = []
    old = {j.get("out"): j for j in before}
    left = [j for j in jobs if old.get(j["out"]) != j or not whole(Path(j["out"]))]
    for j in left:
        Path(j["out"]).unlink(missing_ok=True)
    return left


def list_with(jobs: list[dict], jobs_file: Path) -> list[dict]:
    """The list on disk with these jobs added or put in place of their old versions. Recording a few lines again must not
    drop the others from the list, or the next full run would record the whole film once more."""
    try:
        before = [json.loads(x) for x in jobs_file.read_text(encoding="utf-8").splitlines() if x.strip()]
    except (OSError, ValueError):
        before = []
    return list({j.get("out"): j for j in [*before, *jobs]}.values())


def shares(jobs: list[dict], n: int) -> list[list[dict]]:
    """The jobs dealt out to at most `n` copies of the voice model, none of them empty."""
    return [part for part in (jobs[i::n] for i in range(n)) if part]


def write_whole(path: Path, text: str) -> None:
    """Write a file so that a power cut leaves the old one or the new one, never half of it. Windows refuses the swap while
        the virus scanner or a viewer has the file open, so it is tried again for ten seconds."""
    part = path.with_name(path.name + ".part")
    with part.open("w", encoding="utf-8", newline="\n") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    for left in range(39, -1, -1):
        try:
            os.replace(part, path)
            return
        except PermissionError:
            if not left:
                raise
            time.sleep(0.25)
