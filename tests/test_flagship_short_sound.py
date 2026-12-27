"""A Short whose picture is approved gets new sound without being drawn again."""
import subprocess
from pathlib import Path

import pytest

from clipnet.flagship.short_sound import swap_sound


def ff(*args: str) -> str:
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def short(tmp_path: Path) -> tuple[Path, Path]:
    video, sound = tmp_path / "short-1.mp4", tmp_path / "short-1.m4a"
    ff("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc=s=108x192:r=30:d=2", "-f", "lavfi", "-i", "sine=300:d=2", "-pix_fmt", "yuv420p", str(video))
    ff("ffmpeg", "-v", "error", "-f", "lavfi", "-i", "sine=900:d=2.3:r=48000", "-ac", "2", str(sound))
    return video, sound


def packets(path: Path, stream: str) -> str:
    return ff("ffmpeg", "-v", "error", "-i", str(path), "-map", f"0:{stream}", "-c", "copy", "-f", "md5", "-")


def test_the_picture_is_untouched_and_the_sound_is_new(short) -> None:
    video, sound = short
    before = packets(video, "v"), packets(video, "a")
    swap_sound(video, sound, frames=60)
    assert packets(video, "v") == before[0] and packets(video, "a") != before[1]
    length = float(ff("ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)))
    assert length == pytest.approx(2.0, abs=0.05)
    assert [p.name for p in video.parent.iterdir()] == ["short-1.m4a", "short-1.mp4"]


def test_a_short_whose_length_changed_has_to_be_drawn_again(short) -> None:
    video, sound = short
    before = video.read_bytes()
    with pytest.raises(ValueError, match="60 frames.*75"):
        swap_sound(video, sound, frames=75)
    assert video.read_bytes() == before


def test_a_missing_picture_is_said_plainly(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="short-2.mp4"):
        swap_sound(tmp_path / "short-2.mp4", tmp_path / "x.m4a", frames=60)
