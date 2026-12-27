"""Run the steps of one film in order: voice, plan, checks, render, mix, shorts and the two gates.

Each step is one command. The runner keeps `state.json` in the episode folder (written whole through a temp
file and `os.replace`), writes one log per run of a step (an ok mix or shorts run is also copied to
render/mix.log or render/shorts.log, which the quality gate reads), alerts when a step fails, and wraps the
memory-heavy steps in `tools/gpu_lease.py` so the machine only ever runs one of them at a time.
`tools/flagship/film.py` is the command line.
"""
from __future__ import annotations

import glob
import json
import os
import re
import subprocess
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, TextIO

import psutil

from clipnet import settings
from clipnet.db import utc_now
from clipnet.flagship.qa import SHAPES
from clipnet.voices import reference_for

REPO_ROOT = Path(__file__).resolve().parents[2]
NO_MEMORY_EXIT = 75          # tools/gpu_lease.py NO_MEMORY_EXIT: memory stayed short, the step never started
ALREADY_RUNNING_EXIT = 3
BAD_INPUT_EXIT = 2
STEP_ERROR_EXIT = 1          # a step could not be prepared or launched, so it has no exit code of its own
BUNDLE_FAULT = "Module build failed"     # what a render prints when a source file does not compile
BUNDLE_TRIES = 10
BUNDLE_WAIT_S = 60
PID_SLACK_S = 5              # a runner's process may be created this long after its entry's `started`
SAFE_NAME = re.compile(r"[A-Za-z0-9_-]+")
_EP_NUMBER = re.compile(r"(ep\d+)-")
_VERSION_SUFFIX = re.compile(r"-v.*$")
STEP_NAMES = ("voice", "plan", "check", "types", "render", "mix", "shorts", "qa", "row")


@dataclass(frozen=True)
class Step:
    name: str
    cmd: tuple[str, ...]
    need_gb: float
    outputs: tuple[Path, ...]
    cwd: Path | None = None
    copy_log: str = ""      # after an ok run, the run's whole log is copied here (relative to the episode)
    holder: str = ""        # the GPU lease holder name of a heavy step: film-<brand>-<ep>-<step>


def film_json_path(root: Path, brand: str, ep: str) -> Path:
    return root / "video/src/brands" / brand / "films" / ep / "film.json"


def _film_data(film_json: Path) -> Any:
    try:
        return json.loads(film_json.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise ValueError(f"cannot read the film data file {film_json}: {err}") from err


def _composition(film_json: Path) -> str:
    data = _film_data(film_json)
    composition = data.get("composition") if isinstance(data, dict) else None
    if not isinstance(composition, str) or not composition:
        raise ValueError(f"{film_json} has no `composition` string")
    return composition


def base_episode(ep: str) -> str:
    """The episode a re-rendered folder is a version of. A part that starts with `ep<digits>-` has the base
    `ep<digits>` whatever follows (`ep05-v2`, `ep05-vfix`, `ep05-V2`, `ep05-redo`, `ep05-v2-fix`); any other
    part loses its `-v...` tail (`proof-v2` gives `proof`); a part with no suffix is its own base. The row
    gate uses the same rule."""
    if match := _EP_NUMBER.match(ep):
        return match.group(1)
    return _VERSION_SUFFIX.sub("", ep) or ep


def folder_film_shape(root: Path, brand: str, ep: str) -> str | None:
    """The shape of the film in a folder named `<brand>-<ep>`: the folder's own `films/<ep>/film.json` when
    that file exists, else the base episode's, else None."""
    own = film_shape(root, brand, ep)
    return own if own is not None else film_shape(root, brand, base_episode(ep))


def film_shape(root: Path, brand: str, ep: str) -> str | None:
    """film.json's `shape`, or None when this brand and episode have no film.json (or the names cannot be a film).
    A film.json without a known shape is refused."""
    if not (SAFE_NAME.fullmatch(brand) and SAFE_NAME.fullmatch(ep)):
        return None
    path = film_json_path(root, brand, ep)
    if not path.is_file():
        return None
    data = _film_data(path)
    shape = data.get("shape") if isinstance(data, dict) else None
    if not (isinstance(shape, str) and shape in SHAPES):
        raise ValueError(f"{path} has no known `shape` (one of {', '.join(sorted(SHAPES))})")
    return shape


def pick_shape(from_film: str | None, given: str | None) -> str:
    """The film's shape: film.json's wherever there is one, else the given --shape, else `floor`. A given
    --shape that differs from film.json's is refused."""
    if from_film is None:
        return given or "floor"
    if given is not None and given != from_film:
        raise ValueError(f"--shape {given} differs from the shape {from_film} in film.json; leave it out")
    return from_film


def newest_script(root: Path, brand: str, ep: str) -> Path:
    pattern = str(root / "docs/episodes" / f"*-{glob.escape(brand)}-{glob.escape(ep)}-performance.md")
    found = sorted(glob.glob(pattern))
    if not found:
        raise ValueError(f"no performance script matches {pattern}")
    return Path(found[-1])


def voice_step(brand: str, ep: str, root: Path, var: Path) -> Step:
    """The recording. It needs only the script and the channel's voice, so it can run before film.json exists."""
    d = var / "episodes" / f"{brand}-{ep}"
    return Step("voice", (sys.executable, "-I", str(root / "tools/pilot/perform.py"), str(newest_script(root, brand, ep)),
                          str(d), "--takes", "5", "--reference", str(reference_for(var, brand))), 10,
                tuple(d / name for name in ("narration.wav", "lines.json", "words.json", "cold.json")))


def film_steps(brand: str, ep: str, shape: str, root: Path, var: Path) -> tuple[Step, ...]:
    """The nine steps of a film in run order. Reads only film.json and the script folder."""
    for label, value in (("brand", brand), ("episode", ep)):
        if not SAFE_NAME.fullmatch(value):
            raise ValueError(f"{label} must be letters, digits, - or _ only, got {value!r}")
    if shape not in SHAPES:
        raise ValueError(f"unknown shape {shape!r}; known: {', '.join(sorted(SHAPES))}")
    comp = _composition(film_json_path(root, brand, ep))
    d = var / "episodes" / f"{brand}-{ep}"
    picture, final = d / "render/picture.mp4", d / f"render/{ep}.mp4"
    py = (sys.executable, "-I")
    npx = "npx.cmd" if os.name == "nt" else "npx"
    video = root / "video"

    def tool(rel: str) -> str:
        return str(root / rel)

    steps = (
        voice_step(brand, ep, root, var),
        Step("plan", (*py, tool("tools/flagship/plan_film.py"), brand, ep), 0,
             tuple(d / name for name in ("plan.json", "voice.wav", "shorts.json"))),
        Step("check", (npx, "vitest", "run", f"src/brands/{brand}", "src/kit"), 0, (), video),
        Step("types", (*py, tool("tools/flagship/types_gate.py"), brand), 0, ()),
        Step("render", (npx, "remotion", "render", "src/styleframes/index.ts", comp, str(picture),
                        "--codec=h264", "--crf=17", "--muted", "--gl=angle", "--concurrency=6",
                        "--timeout=180000"), 14, (picture,), video),
        Step("mix", (*py, tool("tools/flagship/mix_episode.py"), str(d), str(picture), str(final)), 0,   # processor only: no turn on the card
             (final, d / "render/mix.log"), copy_log="render/mix.log"),
        Step("shorts", (*py, tool("tools/flagship/shorts.py"), str(d), str(final), f"{brand}-{ep}", comp),
             14, (d / "render/shorts.log",), copy_log="render/shorts.log"),
        Step("qa", (*py, tool("tools/flagship/qa_gate.py"), str(d), "--shape", shape, "--video",
                    str(final)), 0, (d / "render/qa.json",)),
        Step("row", (*py, tool("tools/flagship/row_gate.py"), brand, ep), 0, ()),
    )
    if shape == "shorts":
        steps = _set_steps(steps, py, tool, d, f"{brand}-{ep}", comp)
    return tuple(replace(s, holder=f"film-{brand}-{ep}-{s.name}") for s in steps)


def _set_steps(steps: tuple[Step, ...], py: tuple[str, ...], tool: Callable[[str], str], d: Path, public: str,
               comp: str) -> tuple[Step, ...]:
    """A set of standalone Shorts has no wide film: no render, no mix, no row gate, and the Shorts check instead of
    the film's. `-` stands where the Shorts step takes the final film."""
    by_name = {s.name: s for s in steps}
    shorts = replace(by_name["shorts"], cmd=(*py, tool("tools/flagship/shorts.py"), str(d), "-", public, comp))
    qa = replace(by_name["qa"], cmd=(*py, tool("tools/flagship/qa_gate.py"), str(d), "--shorts-only"))
    return (*(by_name[n] for n in ("voice", "plan", "check", "types")), shorts, qa)


def wrapped(step: Step) -> tuple[str, ...]:
    """The command that really runs: the step, or the lease CLI around it when the step needs memory."""
    if step.need_gb <= 0:
        return step.cmd
    return (sys.executable, "-I", str(REPO_ROOT / "tools/gpu_lease.py"), "--holder", step.holder,
            "--need-gb", f"{step.need_gb:g}", "--", *step.cmd)


def _started_at(started: object) -> datetime | None:
    try:
        when = datetime.fromisoformat(str(started))
    except ValueError:
        return None
    return when if when.tzinfo else None


def pid_alive(pid: int, started: str | None = None) -> bool:
    """True when `pid` can still be the runner that wrote `started`: the process exists and was created no
    later than `started` plus PID_SLACK_S. A newer process has reused the pid (a reboot or a crash). Without a
    usable `started` the answer is bare existence; a create time we may not read counts as alive."""
    if pid <= 0:
        return False
    try:
        created = psutil.Process(pid).create_time()
    except psutil.NoSuchProcess:
        return False
    except psutil.AccessDenied:
        return True
    limit = _started_at(started)
    return limit is None or created <= (limit + timedelta(seconds=PID_SLACK_S)).timestamp()


def print_alert(title: str, message: str) -> None:
    print(f"{title}: {message}")


def _load_state(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as err:
        raise ValueError(f"{path} cannot be read ({err}); fix or delete it") from err
    if not isinstance(data, dict):
        raise ValueError(f"{path} is not a JSON object; fix or delete it")
    return data


REPLACE_TRIES, REPLACE_WAIT_S = 40, 0.25      # ten seconds: a reader or the virus scanner holds the file for a moment


def _replace(tmp: Path, target: Path) -> None:
    """os.replace, waiting while something else has the target open (Windows refuses the swap until it lets go)."""
    for left in range(REPLACE_TRIES - 1, -1, -1):
        try:
            os.replace(tmp, target)
            return
        except PermissionError:
            if not left:
                raise
            time.sleep(REPLACE_WAIT_S)


def _save_state(path: Path, state: Mapping[str, Any]) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(state, indent=1), encoding="utf-8")
    _replace(tmp, path)


def _entry(state: Mapping[str, Any], name: str) -> dict[str, Any]:
    entry = state.get(name)
    return entry if isinstance(entry, dict) else {}


def _first_index(steps: tuple[Step, ...], state: Mapping[str, Any], start: str | None) -> int:
    names = [s.name for s in steps]
    if start is not None:
        if start not in names:
            raise ValueError(f"unknown step {start!r}; steps are {', '.join(names)}")
        return names.index(start)
    return next((i for i, n in enumerate(names) if _entry(state, n).get("status") != "ok"), len(names))


def _live_owner(steps: tuple[Step, ...], state: Mapping[str, Any]) -> tuple[str, int] | None:
    for step in steps:
        entry = _entry(state, step.name)
        pid = entry.get("pid")
        if entry.get("status") != "running" or not isinstance(pid, int):
            continue
        if pid != os.getpid() and pid_alive(pid, entry.get("started")):
            return step.name, pid
    return None


def _open_log(logs: Path, name: str, stamp: str):
    """A new log file for this run; two runs in the same second get -1, -2 ... instead of overwriting."""
    logs.mkdir(parents=True, exist_ok=True)
    for n in range(10_000):
        path = logs / f"{name}-{stamp}{f'-{n}' if n else ''}.log"
        try:
            return path, open(str(path), "x", encoding="utf-8", newline="\n")
        except FileExistsError:
            continue
    raise OSError(f"no free log name for {name} in {logs}")


def _copy_log(log: TextIO, source: Path, target: Path) -> None:
    """The whole log of this run (the command line, stdout and stderr) copied to `target` through a temp file,
    for the readers that look for it there (the quality gate reads render/mix.log and render/shorts.log)."""
    log.flush()
    tmp = target.with_name(target.name + ".tmp")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_bytes(source.read_bytes())
        _replace(tmp, target)
    except OSError as err:
        raise OSError(f"the log could not be copied to {target}: {err}") from err
    finally:
        tmp.unlink(missing_ok=True)


def _launch(step: Step, log, run: Callable, env: Mapping[str, str] | None) -> int:
    """Run the command. All films share one bundle, so a file that is being edited for another film can stop this
    one's render: that failure alone is waited out, up to BUNDLE_TRIES times."""
    for left in range(BUNDLE_TRIES - 1, -1, -1):
        before = Path(log.name).stat().st_size
        rc = int(run(wrapped(step), cwd=step.cwd, stdout=log, stderr=subprocess.STDOUT, env=env).returncode)
        if rc == 0 or not left or step.name not in ("render", "shorts"):
            return rc
        if BUNDLE_FAULT not in Path(log.name).read_bytes()[before:].decode("utf-8", "replace"):
            return rc
        log.write(f"a source file does not compile: trying again in {BUNDLE_WAIT_S} s, {left} left\n")
        log.flush()
        time.sleep(BUNDLE_WAIT_S)
    raise AssertionError("unreachable")


def _status(step: Step, rc: int) -> str:
    if rc == 0:
        return "ok"
    return "waiting" if rc == NO_MEMORY_EXIT and step.need_gb > 0 else "failed"


def _running_entry(now: Callable[[], datetime], log: Path | None) -> dict[str, Any]:
    return {"status": "running", "rc": None, "started": now().isoformat(), "ended": None,
            "pid": os.getpid(), "log": str(log) if log else None}


def _write_note(log, line: str) -> None:
    """A line for the step's log, or stderr when there is no usable log."""
    if log is not None:
        try:
            log.write(line)
            return
        except (OSError, ValueError):
            pass
    sys.stderr.write(line)


def _log_error(log, err: Exception) -> None:
    """The exception goes to the step's log, or to stderr when no log could be opened."""
    _write_note(log, f"{type(err).__name__}: {err}\n")


def _run_step(step: Step, episode: Path, state: dict[str, Any], run: Callable, now: Callable[[], datetime],
              env: Mapping[str, str] | None) -> tuple[dict[str, Any], int, str, Exception | None]:
    """Run one step. Any Exception while preparing or launching it is a failed step (rc 1); an interrupt
    propagates but the state is still closed as failed, never left `running`."""
    log, entry, rc, status, error = None, _running_entry(now, None), STEP_ERROR_EXIT, "failed", None
    try:
        path, log = _open_log(episode / "logs", step.name, now().strftime("%Y%m%dT%H%M%SZ"))
        entry = {**entry, "log": str(path)}
        log.write(subprocess.list2cmdline(wrapped(step)) + "\n")
        log.flush()
        for out in step.outputs:
            out.unlink(missing_ok=True)
        state = {**state, step.name: entry}
        _save_state(episode / "state.json", state)
        ran = _launch(step, log, run, env)
        if _status(step, ran) == "ok" and step.copy_log:
            _copy_log(log, path, episode / step.copy_log)     # before the step is recorded ok
        rc, status = ran, _status(step, ran)
    except Exception as err:
        error = err
        _log_error(log, err)
    finally:
        if log is not None:
            log.close()
        done = {**entry, "status": status, "rc": rc, "ended": now().isoformat()}
        state = {**state, step.name: done}
        _save_state(episode / "state.json", state)
    return state, rc, status, error


def _notify(alert: Callable[[str, str], None], episode: Path, step: Step, what: str, log: str | None) -> None:
    message = f"{episode.name}: {step.name} {what}"
    try:
        alert("film runner", message)
    except Exception as err:    # a phone that cannot be reached must not change what the film did
        print(message, flush=True)      # a detached run's .out file still gets the sentence
        line = f"alert not sent: {type(err).__name__}: {err}\n"
        if not log:
            sys.stderr.write(line)
            return
        try:
            with open(log, "a", encoding="utf-8") as fh:
                fh.write(line)
        except OSError:
            sys.stderr.write(line)


def _what(status: str, rc: int, error: Exception | None) -> str:
    if error is not None:
        return f"failed ({type(error).__name__})"
    return "waiting for memory" if status == "waiting" else f"failed (exit {rc})"


def run_film(steps: tuple[Step, ...], episode: Path, start: str | None = None, run: Callable = subprocess.run,
             alert: Callable[[str, str], None] = print_alert, now: Callable[[], datetime] = utc_now,
             env: Mapping[str, str] | None = None) -> int:
    """Run the steps from `start` (or the first one that is not ok) until one fails. Returns the exit code:
    0 all ran, the failing step's code otherwise (75 = waiting for memory, 1 = the step could not be run),
    2 unreadable state, 3 another runner owns this film."""
    episode.mkdir(parents=True, exist_ok=True)
    try:
        state = _load_state(episode / "state.json")
    except ValueError as err:
        print(err)
        return BAD_INPUT_EXIT
    first = _first_index(steps, state, start)
    owner = _live_owner(steps, state)
    if owner:
        print(f"{episode.name}: {owner[0]} is already running (pid {owner[1]})")
        return ALREADY_RUNNING_EXIT
    for step in steps[first:]:
        state, rc, status, error = _run_step(step, episode, state, run, now, env)
        if status != "ok":
            _notify(alert, episode, step, _what(status, rc, error), state[step.name]["log"])
            return rc
    return 0
