"""Draw a few seconds of a finished file again and join them in; the other packets and the sound are copied.
    patch_picture.py <file.mp4> <Composition> <first> <last> [--crf 17]
Plan the film first (`plan_film.py`), and use this only when nothing but that stretch changed: look at the plan's diff."""
import argparse
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from clipnet import settings
from clipnet.flagship.patch_picture import patch, stretch


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("file", type=Path)
    ap.add_argument("composition")
    ap.add_argument("first", type=int)
    ap.add_argument("last", type=int)
    ap.add_argument("--crf", type=int, default=17, help="17 for a film, 18 for a Short: what the engine draws them with")
    a = ap.parse_args()
    film = a.file.resolve()
    start, end = stretch(film, a.first, a.last)
    piece = film.with_name(f"{film.stem}.piece.mp4")
    tmp = str(settings.var_dir() / "tmp")
    env = {**os.environ, "TEMP": tmp, "TMP": tmp}
    print(f"drawing {start} to {end - 1} of {a.composition}", flush=True)
    try:
        subprocess.run([sys.executable, "-I", str(ROOT / "tools/gpu_lease.py"), "--holder", f"patch-{a.composition}", "--need-gb", "6", "--",
                        "npx.cmd", "remotion", "render", "src/styleframes/index.ts", a.composition, str(piece), f"--frames={start}-{end - 1}",
                        "--codec=h264", f"--crf={a.crf}", "--muted", "--gl=angle", "--concurrency=6", "--timeout=180000"],
                       cwd=ROOT / "video", check=True, env=env, stdout=subprocess.DEVNULL)
        patch(film, piece, start, end)
    finally:
        piece.unlink(missing_ok=True)
    print(f"{film.name}: frames {start} to {end - 1} are new", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
