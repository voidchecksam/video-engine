"""Where a film or a set of Shorts stands, in under 15 lines, and the one thing to do next.

Reads `state.json` (clipnet/flagship/runner.py), the row gate's result. It changes nothing. `tools/flagship/chain.py` is the command line.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any

from clipnet.flagship.runner import STEP_NAMES, folder_film_shape

STEP_S = 5
TAIL_LINES, LINE_CHARS, READ_BYTES = 8, 200, 2_000_000
SET_STEPS = ("voice", "plan", "check", "types", "shorts", "qa")
PROGRESS = re.compile(r"^(Rendered|Encoded|Bundling|Bundled|Stitch\w*|Muxed) .*\d", re.IGNORECASE)
COLOUR = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
WATCH = "needs the final watch"
Alive = Callable[[int, str | None], bool]


def _json(path: Path, default: Any) -> Any:
    if not path.is_file():
        return default
    data = json.loads(path.read_text(encoding="utf-8"))
    return data if isinstance(data, type(default)) else default


def _when(text: object) -> datetime | None:
    try:
        return datetime.fromisoformat(str(text))
    except ValueError:
        return None


def _log_lines(entry: dict[str, Any]) -> list[str]:
    """The end of a step's log. Its first line is only the command, so it is dropped."""
    path = Path(str(entry.get("log") or ""))
    if not path.is_file():
        return []
    with path.open("rb") as fh:
        first = fh.readline()
        fh.seek(max(len(first), path.stat().st_size - READ_BYTES))
        text = fh.read().decode("utf-8", errors="replace")
    if not text.strip():
        text = first.decode("utf-8", errors="replace")
    return [line.strip()[:LINE_CHARS] for line in COLOUR.sub("", text).splitlines() if line.strip()]


def _tail(entry: dict[str, Any]) -> list[str]:
    return ["  " + line for line in _log_lines(entry) if not PROGRESS.match(line)][-TAIL_LINES:]


def _newest(state: dict[str, dict]) -> dict[str, Any]:
    return max(state.values(), key=lambda e: str(e.get("started")), default={})


def runner_alive(var: Path, brand: str, ep: str, alive: Alive) -> bool:
    """True while the runner that wrote the newest step still lives, also in the moment between two steps."""
    entry = _newest(_json(var / "episodes" / f"{brand}-{ep}" / "state.json", {}))
    pid = entry.get("pid")
    return isinstance(pid, int) and alive(pid, entry.get("started"))


def _row_passed_since(root: Path, brand: str, ep: str, entry: dict[str, Any]) -> bool:
    """The row gate is often run again by hand after the watch, which leaves the step `failed` in state.json."""
    row = _json(root / "var/evidence" / brand / ep / "row.json", {})
    checked, ended = _when(row.get("checked_at")), _when(entry.get("ended"))
    return row.get("passed") is True and bool(checked and ended and checked >= ended)


def _open_step(names: tuple[str, ...], state: dict[str, dict]) -> tuple[str, bool] | None:
    """The first step that is not done, and whether it is only out of date (an earlier step ran after it). Steps
    before the first recorded one are left alone: such a film was started with --from. So is a failed step when a
    later one started after it: somebody settled it by hand and went on with --from."""
    newest = ""
    first = next((i for i, n in enumerate(names) if n in state), 0)
    for i, name in enumerate(names[first:], first):
        entry = state.get(name, {})
        started = str(entry.get("started") or "")
        if entry.get("status") != "ok":
            if started and any(str(state.get(n, {}).get("started") or "") > started for n in names[i + 1:]):
                continue
            return name, False
        if started < newest:
            return name, True
        newest = started
    return None


def _step_report(name: str, stale: bool, state: dict[str, dict], again: str, now: datetime, live: bool,
                 wait: str, recorded: bool) -> tuple[list[str], str]:
    entry = state.get(name, {})
    status, tail = entry.get("status"), _tail(entry)
    if live:
        entry = _newest(state)
        name = next(n for n, e in state.items() if e is entry)
        began = _when(entry.get("started")) or now
        latest = _log_lines(entry)[-1:]
        return [f"{name} running for {int((now - began).total_seconds() // 60)} min", *("  " + x for x in latest)], wait
    if not entry or stale:
        return [f"{name} has not run since the steps before it"], again
    if status == "running":
        return [f"{name} was cut off (its runner is gone)", *tail], again
    if status == "waiting":
        return [f"{name} was put off for want of memory"], again
    if name == "row" and any(WATCH in line for line in tail):
        return ["row waits for the final watch", *tail], f"the final watch, row_verdict.json, then {again}"
    if name == "voice" and recorded:
        return ([f"voice failed (exit {entry.get('rc')}), a recording is there", *tail],
                f"listen, record the bad lines again with tools/pilot/perform.py --only <numbers> --again, then {again.replace('--from voice', '--from plan')}")
    return [f"{name} failed (exit {entry.get('rc')})", *tail], f"fix it, then {again}"


def report(root: Path, var: Path, brand: str, ep: str, now: datetime, alive: Alive) -> str:
    episode = var / "episodes" / f"{brand}-{ep}"
    state = {k: v for k, v in _json(episode / "state.json", {}).items() if isinstance(v, dict)}
    command = f"chain.py run {brand} {ep}"
    if not state:
        return f"{brand} {ep}: no step has run\nnext: {command}"
    names = SET_STEPS if folder_film_shape(root, brand, ep) == "shorts" else STEP_NAMES
    live = runner_alive(var, brand, ep, alive)
    found = _open_step(names, state)
    if found and found[0] == "row" and not live and _row_passed_since(root, brand, ep, state.get("row", {})):
        found = None
    if found is None and not live:
        return f"{brand} {ep}: all steps done\nnext: watch the whole thing, it is in var/episodes/{brand}-{ep}/render"
    name, stale = found or (names[-1], False)
    done = " ".join(n for n in names[:names.index(name)] if n in state)
    lines, todo = _step_report(name, stale, state, f"{command} --from {name}", now, live,
                               f"chain.py wait {brand} {ep}, in the background", (episode / "narration.wav").exists())
    return "\n".join([f"{brand} {ep}: done: {done or 'nothing yet'}", *lines, f"next: {todo}"])


def refuse_run(var: Path, brand: str, ep: str, start: str | None) -> str | None:
    """Why a run may not start. Without --from, a film with no record of its voice step begins at the voice, which
    deletes the recording it already has."""
    episode = var / "episodes" / f"{brand}-{ep}"
    voiced = _json(episode / "state.json", {}).get("voice", {}).get("status") == "ok"
    if start is None and not voiced and (episode / "narration.wav").exists():
        return f"{brand} {ep} has a recording but no finished voice step: give --from, or it is recorded again"
    return None


def wait_for_end(running: Callable[[], bool], limit_s: float, sleep: Callable[[float], None], look: Callable[[], object] = lambda: None) -> bool:
    """Block until `running()` is False. False when the limit came first. `look` is called on every turn."""
    waited = 0.0
    while running():
        look()
        if waited + STEP_S > limit_s:
            return False
        sleep(STEP_S)
        waited += STEP_S
    return True
