"""Contact sheets in one command: wait for the graphics card, render, print where the sheets are.

    .venv/Scripts/python.exe -I tools/stills.py --who me <jobs.json> <outdir> [--cols 4] [--scale 0.4]

jobs.json is {"<CompositionId>": [frames]} (video/scripts/stillsbatch.mjs). First word printed: READY with the sheets, FAILED with the reason, or NOT YET when the card is still held after
--seconds: send the same command again and it carries on with the same render, it does not start another.
The sheets show the code as it was when the card came free, so do not edit those scenes while they are NOT YET.
Exit 0 ready or not yet, 1 a sheet failed, 2 bad input or another batch is still running under this name.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from clipnet import settings  # noqa: E402
from clipnet.flagship import detached  # noqa: E402
from clipnet.flagship.runner import pid_alive  # noqa: E402

LONGEST_S = 570            # the shell gives up at 600
STEP_S = 3
NEED_GB = "8"
STATE = settings.var_dir() / "tmp" / "stills"
HOLDER = re.compile(r"waiting for the lease held by (\S+)")
SHEET = re.compile(r"\.jpg: [\d ]+$")


def _command(args: argparse.Namespace) -> list[str]:
    return [sys.executable, "-I", str(ROOT / "tools/gpu_lease.py"), "--holder", f"stills-{args.who}", "--need-gb", NEED_GB,
            "--", "node", "scripts/stillsbatch.mjs", str(args.jobs.resolve()), str(args.out.resolve()), args.cols, args.scale]


def _finish(log: Path, wanted: int, say: Callable[[str], None]) -> int:
    lines = [x.strip()[:300] for x in log.read_text(encoding="utf-8", errors="replace").splitlines() if x.strip()]
    sheets = [x for x in lines if SHEET.search(x)]
    if len(sheets) == wanted:
        say("READY\n" + "\n".join(sheets))
        return 0
    other = [x for x in lines if x not in sheets and not HOLDER.search(x)][-8:]
    say("FAILED\n" + "\n".join([*sheets, *(other or ["it ended without a word: memory may have been short"])]))
    return 1


def main(argv: list[str] | None = None, start: Callable[..., int] = detached.start, alive: Callable[..., bool] = pid_alive,
         now: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep,
         say: Callable[[str], None] = print, state_dir: Path = STATE) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--who", required=True, help="your job's name, the same on every call")
    p.add_argument("jobs", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--cols", default="4")
    p.add_argument("--scale", default="0.4")
    p.add_argument("--seconds", type=float, default=LONGEST_S)
    args = p.parse_args(argv)
    args.who = re.sub(r"\W+", "-", args.who)
    try:
        text = args.jobs.read_text(encoding="utf-8")
        wanted = len(json.loads(text))
    except (OSError, ValueError, TypeError) as err:
        say(f"cannot read {args.jobs}: {err}")
        return 2
    key = hashlib.sha256(json.dumps([text, _command(args)]).encode()).hexdigest()
    note, log = state_dir / f"{args.who}.json", state_dir / f"{args.who}.log"
    job = json.loads(note.read_text(encoding="utf-8")) if note.exists() else None
    if job and job["key"] != key:
        if alive(job["pid"], job["started"]):
            say("the sheets asked for before under this name are still being made: wait for them with the same command first")
            return 2
        job = None
    if job is None:
        tmp = str(settings.var_dir() / "tmp")
        pid = start(_command(args), log, ROOT / "video", {**os.environ, "TEMP": tmp, "TMP": tmp})
        job = {"key": key, "pid": pid, "started": datetime.fromtimestamp(now(), UTC).isoformat()}
        state_dir.mkdir(parents=True, exist_ok=True)
        note.write_text(json.dumps(job), encoding="utf-8")
    end = now() + min(args.seconds, LONGEST_S)
    while alive(job["pid"], job["started"]):
        if now() + STEP_S > end:
            held = HOLDER.findall(log.read_text(encoding="utf-8", errors="replace"))
            say("NOT YET: send the same command again in a new message" + (f". The card was held by {held[-1]}" if held else ""))
            return 0
        sleep(STEP_S)
    note.unlink()
    return _finish(log, wanted, say)


if __name__ == "__main__":
    sys.exit(main())
