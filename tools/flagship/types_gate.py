"""The types step of a film: `types_gate.py <brand>` runs tsc and fails on errors that can touch that brand's film.

Exit 0 clean (errors in other brands are printed), 1 an error that counts, else tsc's own code when it failed without
naming an error."""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from clipnet.flagship.types_check import blocking


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    npx = "npx.cmd" if os.name == "nt" else "npx"
    run = subprocess.run((npx, "tsc", "--noEmit", "--pretty", "false"), cwd=ROOT / "video", capture_output=True, check=False,
                         text=True, encoding="utf-8", errors="replace")
    stop, elsewhere = blocking(argv[0], run.stdout)
    for line in elsewhere:
        print(f"another brand, not counted: {line}")
    for line in stop:
        print(line)
    if stop:
        return 1
    if run.returncode and not elsewhere:
        print(run.stdout + run.stderr)
        return run.returncode
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
