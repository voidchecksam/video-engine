"""Run a check, print its last lines and keep the whole output in a file.

    .venv/Scripts/python.exe -I tools/quiet.py [--name vitest] [--lines 12] -- npx vitest run src/brands/demo

For long, noisy checks (or an AI helper that pays for every line it reads). After a failure the lines that name it are shown too, wherever they were. The exit code is the command's own; 127
means it could not be started. The full log is var/logs/quiet/<name>.log.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from clipnet import settings  # noqa: E402

LOGS = settings.var_dir() / "logs" / "quiet"
LINES, LINE_CHARS, NAMED = 12, 240, 10
COLOUR = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
BAD = re.compile(r"FAIL|\bERROR\b|\w+Error\b|error TS\d+|✗|×")


def _short(line: str) -> str:
    return line if len(line) <= LINE_CHARS else line[:LINE_CHARS] + " ..."


def main(argv: list[str] | None = None, logs: Path = LOGS, say: Callable[[str], None] = print) -> int:
    raw = list(sys.argv[1:] if argv is None else argv)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", help="the log's name (default: the program's)")
    ap.add_argument("--lines", type=int, default=LINES)
    cut = raw.index("--") if "--" in raw else len(raw)
    args, cmd = ap.parse_args(raw[:cut]), raw[cut + 1:]
    if not cmd:
        ap.error("give the command after --")
    program = shutil.which(cmd[0])
    if program is None:
        say(f"cannot start {cmd[0]}: no such program")
        return 127
    logs.mkdir(parents=True, exist_ok=True)
    log = logs / (re.sub(r"[^\w.-]+", "-", args.name or Path(cmd[0]).stem) + ".log")
    with log.open("wb") as out:
        rc = subprocess.run([program, *cmd[1:]], stdout=out, stderr=subprocess.STDOUT, check=False).returncode
    text = COLOUR.sub("", log.read_text(encoding="utf-8", errors="replace"))
    lines = [line.rstrip() for line in text.splitlines() if line.strip()]
    tail = lines[-args.lines:]
    early = [line for line in lines[:-args.lines] if BAD.search(line)][:NAMED] if rc else []
    for line in (*early, *tail):
        say(_short(line))
    say(f"exit {rc}, {len(lines)} lines in {log.as_posix()}")
    return rc


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.exit(main())
