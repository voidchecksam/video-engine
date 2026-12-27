"""Put new sound under a finished Short. The picture packets are copied, so an approved picture stays exactly as it was
and code another film's builder is editing cannot get into it."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

FPS = 30


def _frames(video: Path) -> int:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                          "stream=nb_read_packets", "-of", "csv=p=0", str(video)], check=True, capture_output=True, text=True)
    return int(out.stdout.strip().strip(","))


def swap_sound(video: Path, sound: Path, frames: int) -> None:
    """Replace `video`'s sound with `sound`. ValueError when there is no picture or the plan now asks for another length."""
    if not video.is_file():
        raise ValueError(f"{video.name} does not exist: render it first")
    if (have := _frames(video)) != frames:
        raise ValueError(f"{video.name} has {have} frames and the plan asks for {frames}: render it again")
    tmp = video.with_name(video.stem + ".swap.mp4")
    try:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(video), "-i", str(sound), "-map", "0:v:0", "-map", "1:a:0",
                        "-c", "copy", "-t", f"{frames / FPS:.3f}", "-movflags", "+faststart", str(tmp)], check=True)
        os.replace(tmp, video)
    finally:
        tmp.unlink(missing_ok=True)
