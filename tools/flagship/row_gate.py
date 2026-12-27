"""The row-of-videos gate: a new film must not look like the channel's previous five.

    .venv/Scripts/python.exe -I tools/flagship/row_gate.py <brand> <ep>
    .venv/Scripts/python.exe -I tools/flagship/row_gate.py <brand> <ep> --backfill <video.mp4>

The first form (the film runner's last step) takes fifteen frames of var/episodes/<brand>-<ep>/render/<ep>.mp4
(the three designed holds, then twelve evenly spaced), saves them as row.jpg, stacks that row above the saved
rows of the previous five films (those that passed or were backfilled; only the newest version of a
film, `ep05-v2` over `ep05`) as sheet.jpg, checks the film's structure against the earlier films (same
scene types in the same order for over half its length; a set piece shown before), and needs a
row_verdict.json written for that exact sheet by the final watch. It copies the film's inputs and results into
var/evidence/<brand>/<ep>/, writes row.json there and exits 0 only when everything passed.

The second form saves a row for an older film (fifteen evenly spaced frames, no checks) so later films have
something to be compared with.

CLIPNET_VAR overrides the data folder (default var/ in the repository). Needs ffmpeg and ffprobe on PATH."""
import argparse
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from clipnet import settings  # noqa: E402
from clipnet.flagship.rowgate import SAFE_NAME  # noqa: E402
from clipnet.flagship.rowrun import backfill, gate  # noqa: E402
from clipnet.flagship.rowsheet import Run  # noqa: E402

BAD_INPUT_EXIT = 2


def _var(root: Path) -> Path:
    return settings.var_dir(root)


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="row_gate.py", description="The row-of-videos gate for one film.")
    ap.add_argument("brand")
    ap.add_argument("ep")
    ap.add_argument("--backfill", metavar="VIDEO", default=None,
                    help="save a row for an older film from this video; runs no checks")
    return ap


def main(argv: list[str] | None = None, root: Path | None = None, var: Path | None = None,
         run: Run = subprocess.run) -> int:
    args = _parser().parse_args(argv)
    for label, value in (("brand", args.brand), ("episode", args.ep)):
        if not SAFE_NAME.fullmatch(value):
            print(f"{label} must be letters, digits, - or _ only, got {value!r}")
            return BAD_INPUT_EXIT
    root = Path(root) if root else ROOT
    var = Path(var) if var else _var(root)
    if args.backfill:
        row = backfill(args.brand, args.ep, Path(args.backfill), var, run)
    else:
        row = gate(args.brand, args.ep, root, var, run)
    for problem in row["problems"]:
        print("FAIL", problem)
    if not row["problems"]:
        print("backfilled row saved" if args.backfill else "PASS row-of-videos gate")
    return 0 if not row["problems"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
