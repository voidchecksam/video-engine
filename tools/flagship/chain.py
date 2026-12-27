"""Start a film, wait for it, or ask where it stands. One command in place of a launch and a row of polls.

    .venv/Scripts/python.exe -I tools/flagship/chain.py run <brand> <ep> [--from <step>]
    .venv/Scripts/python.exe -I tools/flagship/chain.py wait <brand> <ep>
    .venv/Scripts/python.exe -I tools/flagship/chain.py status <brand> <ep> [<ep> ...]

`run` starts film.py detached and then waits; `wait` joins a film that is already going. The film goes on if the shell is stopped. All three print
the same report: the steps done, the failing step's last lines, and the next thing to do.
Exit 0 all steps ok (or `status`), 1 the film stopped at a step, 2 refused or bad input, 4 still running at --hours.
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from clipnet import settings  # noqa: E402
from clipnet.flagship import chain, detached, stuck  # noqa: E402
from clipnet.flagship.runner import SAFE_NAME, STEP_NAMES, pid_alive  # noqa: E402

STILL_RUNNING_EXIT = 4


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("do", choices=("run", "wait", "status"))
    ap.add_argument("brand")
    ap.add_argument("ep", nargs="+")
    ap.add_argument("--from", dest="start", choices=STEP_NAMES)
    ap.add_argument("--hours", type=float, default=8)
    return ap


def _launch(var: Path, brand: str, ep: str, start: str | None) -> tuple[int, Path]:
    log = var / "logs" / f"film-{brand}-{ep}.out"
    cmd = [sys.executable, "-I", str(ROOT / "tools/flagship/film.py"), brand, ep, *(["--from", start] if start else [])]
    return detached.start(cmd, log, ROOT), log


def main(argv: list[str] | None = None) -> int:
    ap = _parser()
    a = ap.parse_args(argv)
    var = settings.var_dir()
    if not all(SAFE_NAME.fullmatch(x) for x in (a.brand, *a.ep)):
        ap.error("brand and episode are letters, digits, - or _ only")

    def show(ep: str) -> str:
        return chain.report(ROOT, var, a.brand, ep, datetime.now(UTC), pid_alive)

    if a.do == "status":
        print("\n".join(show(ep) for ep in a.ep))
        return 0
    if len(a.ep) > 1:
        ap.error(f"{a.do} takes one episode")
    ep = a.ep[0]
    log = None
    quiet, holder = stuck.watch(var / "episodes" / f"{a.brand}-{ep}")
    told = [False]

    def look() -> None:
        """Say once when the film has stopped moving. It is left running."""
        minutes = quiet.minutes()
        if minutes is not None and not told[0]:
            message = stuck.sentence(f"{a.brand}-{ep}", minutes, holder())
            print(message, flush=True)
        told[0] = minutes is not None

    if a.do == "run":
        if refused := chain.refuse_run(var, a.brand, ep, a.start):
            print(f"refused: {refused}")
            return 2
        began = datetime.now(UTC).isoformat()
        pid, log = _launch(var, a.brand, ep, a.start)
        ended = chain.wait_for_end(lambda: pid_alive(pid, began), a.hours * 3600, time.sleep, look)
    else:
        ended = chain.wait_for_end(lambda: chain.runner_alive(var, a.brand, ep, pid_alive), a.hours * 3600, time.sleep, look)
    said = log.read_text(encoding="utf-8", errors="replace").strip() if log else ""
    if said:
        print("the runner said: " + said[-400:])
    out = show(ep)
    print(out)
    if not ended:
        return STILL_RUNNING_EXIT
    return 0 if "all steps done" in out.splitlines()[0] else 1


if __name__ == "__main__":
    raise SystemExit(main())
