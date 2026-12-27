"""Run one film's steps in order, with state, logs and the heavy-step lease.

The work is in clipnet/flagship/runner.py; this file is the command line.

    .venv/Scripts/python.exe -I tools/flagship/film.py <brand> <ep> [--from <step>] [--shape <shape>]

The shape comes from video/src/brands/<brand>/films/<ep>/film.json (the runner also needs its composition);
a `--shape` that differs from it is refused. Without a film.json `--shape` defaults to floor.

A film takes hours: launch it detached so it outlives the shell, with its output in a file under var/logs.

    Start-Process -WindowStyle Hidden -FilePath .venv/Scripts/python.exe `
        -ArgumentList '-I','tools/flagship/film.py','demo','ep01' `
        -RedirectStandardOutput var/logs/film-demo-ep01.out `
        -RedirectStandardError var/logs/film-demo-ep01.err

Exit codes: 0 done, 75 a step is waiting for memory (run it again), 2 bad input (a `--shape` that differs from
film.json included), 3 another runner owns this film, anything else is the exit code of the step that failed.
A failed step is printed as one line.
"""
import argparse
import os
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from clipnet import settings  # noqa: E402
from clipnet.flagship.runner import (  # noqa: E402
    STEP_NAMES,
    film_shape,
    film_steps,
    pick_shape,
    print_alert,
    run_film,
)

BAD_INPUT_EXIT = 2


def _parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="film.py", description="Run one film's steps in order.")
    ap.add_argument("brand")
    ap.add_argument("ep")
    ap.add_argument("--from", dest="start", choices=STEP_NAMES, default=None,
                    help="re-run this step and every step after it, whatever state.json says")
    ap.add_argument("--shape", default=None,
                    help="only for an episode without film.json (default floor); else film.json's shape")
    return ap


def main(argv: list[str] | None = None, run: Callable = subprocess.run,
         alert: Callable[[str, str], None] | None = None, root: Path = ROOT,
         environ: Mapping[str, str] = os.environ) -> int:
    args = _parser().parse_args(argv)
    var = settings.var_dir(root, environ)
    try:
        shape = pick_shape(film_shape(root, args.brand, args.ep), args.shape)
        steps = film_steps(args.brand, args.ep, shape, root, var)
    except ValueError as err:
        print(err)
        return BAD_INPUT_EXIT
    if args.start is not None and args.start not in [s.name for s in steps]:
        print(f"--from {args.start}: a {shape} has no such step (steps: {', '.join(s.name for s in steps)})")
        return BAD_INPUT_EXIT
    tmp = var / "tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    env = {**environ, "TEMP": str(tmp), "TMP": str(tmp)}
    return run_film(steps, var / "episodes" / f"{args.brand}-{args.ep}", args.start, run=run,
                    alert=alert or print_alert, env=env)


if __name__ == "__main__":
    raise SystemExit(main())
