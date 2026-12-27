"""Draw a few seconds of a finished picture again and join them in. Every other packet, and the sound, is copied, so a
fault of ten frames does not cost a whole render and nothing that was already approved can change."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

FPS = 30


def _run(*args: str) -> str:
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout


def _keys(video: Path) -> tuple[list[int], int]:
    """The frames a cut may be made at, and how many frames there are."""
    out = _run("ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time,flags", "-of", "json", str(video))
    packets = json.loads(out)["packets"]
    return sorted(round(float(p["pts_time"]) * FPS) for p in packets if "K" in p["flags"]), len(packets)


def _codec(video: Path) -> str:
    """The decoder settings: a file has room for one set, so a piece with others would decode as noise."""
    return _run("ffprobe", "-v", "error", "-select_streams", "v:0", "-show_data_hash", "md5", "-show_entries",
                "stream=extradata_hash,time_base", "-of", "csv=p=0", str(video)).strip()


def stretch(video: Path, first: int, last: int) -> tuple[int, int]:
    """The frames [start, end) to draw so that `first` to `last` are new: it runs from a keyframe up to the next one."""
    keys, total = _keys(video)
    if not 0 <= first <= last < total:
        raise ValueError(f"frames {first} to {last} are not in {video.name}, which has {total} frames")
    return max(k for k in keys if k <= first), min([k for k in keys if k > last], default=total)


def patch(video: Path, piece: Path, start: int, end: int) -> None:
    """Put `piece` in the place of frames [start, end) of `video`. ValueError, with the film untouched, when it does not fit."""
    keys, total = _keys(video)
    if (have := _keys(piece)[1]) != end - start:
        raise ValueError(f"{piece.name} has {have} frames and the gap is {end - start}")
    if start not in keys or (end != total and end not in keys):
        raise ValueError(f"{start} to {end} is not a stretch between keyframes: ask stretch() for one")
    if _codec(piece) != _codec(video):
        raise ValueError(f"{piece.name} was drawn another way than {video.name} (size, colour or encoder settings)")
    work = Path(tempfile.mkdtemp(prefix="patch-", dir=video.parent))
    try:
        parts = []
        if start:
            parts.append(work / "head.mp4")
            _run("ffmpeg", "-v", "error", "-i", str(video), "-map", "0:v:0", "-c", "copy", "-frames:v", str(start), str(parts[-1]))
        parts.append(piece.resolve())
        if end != total:
            parts.append(work / "tail.mp4")
            _run("ffmpeg", "-v", "error", "-ss", f"{end / FPS:.6f}", "-i", str(video), "-map", "0:v:0", "-c", "copy",
                 "-avoid_negative_ts", "make_zero", str(parts[-1]))
        (work / "list.txt").write_text("".join(f"file '{p.as_posix()}'\n" for p in parts), encoding="utf-8")
        out = work / "whole.mp4"
        _run("ffmpeg", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(work / "list.txt"), "-i", str(video),
             "-map", "0:v:0", "-map", "1:a?", "-c", "copy", "-movflags", "+faststart", str(out))
        if (got := _keys(out)[1]) != total:
            raise ValueError(f"the joined file has {got} frames instead of {total}")
        os.replace(out, video)
    finally:
        shutil.rmtree(work, ignore_errors=True)
