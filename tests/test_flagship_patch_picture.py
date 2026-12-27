"""Only the frames that changed are drawn again; everything else in a finished picture stays as it was."""
import subprocess
from pathlib import Path

import pytest

from clipnet.flagship.patch_picture import patch, stretch


def ff(*args: str) -> str:
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout.strip()


def draw(path: Path, source: str, frames: int, sound: bool = False, crf: str = "17", size: str = "192x108") -> Path:
    extra = ["-f", "lavfi", "-i", "sine=300:r=48000", "-c:a", "aac", "-shortest"] if sound else []
    ff("ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"{source}=s={size}:r=30:d={frames / 30}", *extra,
       "-c:v", "libx264", "-g", "30", "-crf", crf, "-pix_fmt", "yuv420p", "-frames:v", str(frames), str(path))
    return path


def frames(path: Path) -> list[str]:
    out = ff("ffmpeg", "-v", "error", "-i", str(path), "-map", "0:v", "-f", "framemd5", "-")
    return [line.split(",")[-1].strip() for line in out.splitlines() if line and not line.startswith("#")]


def test_the_stretch_starts_and_ends_on_keyframes(tmp_path: Path) -> None:
    film = draw(tmp_path / "film.mp4", "testsrc", 150)
    assert stretch(film, 40, 70) == (30, 90)
    assert stretch(film, 60, 89) == (60, 90)
    assert stretch(film, 130, 149) == (120, 150)
    with pytest.raises(ValueError, match="150 frames"):
        stretch(film, 100, 150)


@pytest.mark.parametrize("first, end", [(0, 30), (60, 90), (120, 150)])
def test_only_the_stretch_changes(tmp_path: Path, first: int, end: int) -> None:
    film = draw(tmp_path / "film.mp4", "testsrc", 150, sound=True)
    before, sound = frames(film), ff("ffmpeg", "-v", "error", "-i", str(film), "-map", "0:a", "-c", "copy", "-f", "md5", "-")
    piece = draw(tmp_path / "piece.mp4", "testsrc2", end - first)
    patch(film, piece, first, end)
    after = frames(film)
    assert len(after) == 150
    assert after[:first] == before[:first] and after[end:] == before[end:] and after[first:end] == frames(piece)
    assert ff("ffmpeg", "-v", "error", "-i", str(film), "-map", "0:a", "-c", "copy", "-f", "md5", "-") == sound
    times = ff("ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "frame=pts_time", "-of", "csv=p=0", str(film))
    assert [round(float(t.strip(",")) * 30) for t in times.splitlines()] == list(range(150))
    assert sorted(p.name for p in tmp_path.iterdir()) == ["film.mp4", "piece.mp4"]


@pytest.mark.parametrize("piece, says", [({"frames": 29}, "29 frames"), ({"frames": 30, "size": "96x54"}, "another way")])
def test_a_piece_that_does_not_fit_leaves_the_film_alone(tmp_path: Path, piece: dict, says: str) -> None:
    film = draw(tmp_path / "film.mp4", "testsrc", 150)
    before = film.read_bytes()
    with pytest.raises(ValueError, match=says):
        patch(film, draw(tmp_path / "piece.mp4", "testsrc2", **piece), 60, 90)
    assert film.read_bytes() == before
