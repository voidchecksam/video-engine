"""Start a job that outlives the shell, the chat and the background task that started it.

A short-lived process starts the job and exits, so the job has no living parent: stopping the caller's process tree
cannot reach it. Used by tools/flagship/chain.py (films) and tools/stills.py (contact sheets).
"""
from __future__ import annotations

import json
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

_STARTER = """
import json, subprocess, sys
cmd, log, cwd = json.loads(sys.argv[1])
flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
away = getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0)
with open(log, "wb") as out:
    def go(extra):
        return subprocess.Popen(cmd, cwd=cwd, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                creationflags=flags | extra, start_new_session=sys.platform != "win32")
    try:
        job = go(away)
    except PermissionError:      # the caller sits in a Windows job that lets nothing leave
        job = go(0)
print(job.pid)
job.returncode = 0               # it is meant to go on running: no warning about it
"""


def start(cmd: Sequence[str], log: Path, cwd: Path, env: Mapping[str, str] | None = None) -> int:
    """Run `cmd` detached with stdout and stderr in `log` (a new file each time). Returns its process id."""
    log.parent.mkdir(parents=True, exist_ok=True)
    order = json.dumps([[str(c) for c in cmd], str(log), str(cwd)])
    done = subprocess.run([sys.executable, "-I", "-c", _STARTER, order], capture_output=True, text=True, env=env,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), check=False)
    if done.returncode:
        raise OSError(f"could not start {cmd[0]}: {done.stderr.strip()[-300:]}")
    return int(done.stdout)
