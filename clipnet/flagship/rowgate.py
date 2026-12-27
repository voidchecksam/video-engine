"""The row-of-videos gate: a channel's new film must not look like its last five.

Two things are decided here, none of them with a network or a renderer:
  * the structure check (`structure_problems`): the same scene types in the same order for too long, or a
    hand-drawn set piece shown before;
  * the final watch (`verdict_problems`): a person or the final watch looks at the contact sheet and writes
    `row_verdict.json` for that exact sheet;
The evidence folder `<var>/evidence/<brand>/<ep>/` keeps the inputs and the verdicts of each film; code only
ever copies into it and replaces this film's own row files. The ffmpeg work is in `rowsheet.py`, the run in
`rowrun.py`."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from datetime import UTC, datetime
from itertools import pairwise
from pathlib import Path
from typing import Any

from clipnet.flagship.runner import base_episode

SAFE_NAME = re.compile(r"[A-Za-z0-9_-]+")
ROW_FRAMES = 15
SHEET_PREVIOUS = 5
ORDER_LIMIT = 0.5
VERDICT_FILE = "row_verdict.json"
NEEDS_WATCH = "needs the final watch"
OLDEST = datetime.min.replace(tzinfo=UTC)

Structure = list[tuple[str, float]]


# ---- structure -------------------------------------------------------------------------------------------

def _type_runs(types: list[str]) -> set[tuple[str, ...]]:
    """Every stretch of consecutive scene types that holds no set piece."""
    return {tuple(types[i:j]) for i in range(len(types)) for j in range(i + 1, len(types) + 1)
            if "setpiece" not in types[i:j]}


def same_order_share(prev: Structure, new: Structure) -> float:
    """The share of the new film's length covered by its largest run of consecutive scenes whose sequence of
    types also appears as consecutive scenes somewhere in the previous film (so a scene added or dropped
    does not hide a copy). A set piece never matches: it ends a run. The run that counts is the one covering
    the most seconds of the new film; the number of scenes plays no part."""
    total = sum(seconds for _, seconds in new)
    known = _type_runs([kind for kind, _ in prev])
    types = [kind for kind, _ in new]
    best = 0.0
    for i in range(len(new)):
        for j in range(i + 1, len(new) + 1):
            if tuple(types[i:j]) not in known:
                break
            best = max(best, sum(seconds for _, seconds in new[i:j]))
    return best / total if total > 0 else 0.0


def film_record(ep: str, film: dict, plan: dict) -> dict:
    """`{"ep", "structure", "pieces"}` of a film: each scene's type and seconds (a scene runs from its first
    line to the next scene's, the first from 0 and the last to the end of the plan), and its set-piece
    components. Raises ValueError when the plan does not fit the film."""
    try:
        by_line = {int(row.get("i", pos)): float(row["start"]) for pos, row in enumerate(plan["lines"])}
        scenes = film["scenes"]
        if not scenes:
            raise ValueError("the film has no scenes")
        begins = [0.0, *(by_line[int(sc["line"])] for sc in scenes[1:])]
        edges = [*begins, float(plan["seconds"])]
        types = [str(sc["type"]) for sc in scenes]
        pieces = [sc["component"] for sc in scenes if sc["type"] == "setpiece" and "component" in sc]
    except (KeyError, TypeError, ValueError, AttributeError) as exc:
        raise ValueError(f"cannot read the film's structure ({type(exc).__name__}: {exc})") from None
    seconds = [b - a for a, b in pairwise(edges)]
    if any(s < 0 for s in seconds):
        raise ValueError("cannot read the film's structure (its scenes are out of order)")
    return {"ep": ep, "structure": list(zip(types, seconds, strict=True)), "pieces": pieces}


def structure_problems(new: dict, previous: list[dict], limit: float = ORDER_LIMIT) -> list[str]:
    """Why this film looks like an earlier one. `previous` is newest first; a film with no structure is
    skipped for the order check (it still counts for set pieces)."""
    shown: dict[str, str] = {}
    for film in previous:
        for piece in film.get("pieces") or []:
            shown.setdefault(piece, film["ep"])
    out = [f"set piece '{piece}' was already shown in {shown[piece]}"
           for piece in dict.fromkeys(new.get("pieces") or []) if piece in shown]
    last = next((f for f in previous if f.get("structure")), None)
    if last is not None and new.get("structure"):
        share = same_order_share(last["structure"], new["structure"])
        if share > limit:
            out.append(f"same scene types in the same order as {last['ep']} for {share * 100:.1f}% "
                       f"of its length (limit {limit * 100:g}%)")
    return out


# ---- the row of frames -----------------------------------------------------------------------------------

def row_frames(duration_s: float, holds: list[tuple[float, float]]) -> list[float]:
    """The hold midpoints, then evenly spaced times that never touch the first or the last instant, fifteen
    in all."""
    last = max(duration_s - 0.1, 0.0)
    mids = [min((a + b) / 2, last) for a, b in holds][:ROW_FRAMES]
    even = ROW_FRAMES - len(mids)
    return mids + [duration_s * (k + 1) / (even + 1) for k in range(even)]


# ---- the evidence folder ---------------------------------------------------------------------------------

def data_root() -> Path:
    """The data folder: `CLIPNET_VAR` when set, else the repository's `var`."""
    env = os.environ.get("CLIPNET_VAR")
    return Path(env) if env else Path(__file__).resolve().parents[2] / "var"


def stem_of(ep: str) -> str:
    """The film an episode name is a version of (`runner.base_episode`): `ep05-v2` and `ep05` are one film."""
    return base_episode(ep)


def evidence_dir(var: Path, brand: str, ep: str) -> Path:
    return var / "evidence" / brand / ep


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_json(path: Path) -> Any | None:
    """The parsed file, or None when it is missing or not JSON."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def collect(episode: Path, film_dir: Path, script: Path, dest: Path) -> list[Path]:
    """Copy (never move) the script and the film's inputs and results that exist into `dest`; a file already
    there with other content is replaced and nothing else in `dest` is touched. Returns the paths in `dest`,
    including `row.jpg` and `sheet.jpg` when they are already there."""
    dest.mkdir(parents=True, exist_ok=True)
    sources = {script.name: [script], "film.json": [film_dir / "film.json"],
               "qa.json": [episode / "render" / "qa.json"],
               "sources.md": [episode / "sources.md", film_dir / "sources.md"]}
    for name in ("plan.json",):
        sources[name] = [episode / name]
    got: list[Path] = []
    for name, candidates in sources.items():
        src = next((c for c in candidates if c.is_file()), None)
        if src is None:
            continue
        target = dest / name
        if not target.is_file() or target.read_bytes() != src.read_bytes():
            shutil.copyfile(src, target)
        got.append(target)
    return got + [dest / name for name in ("row.jpg", "sheet.jpg") if (dest / name).is_file()]


def _made_at(dest: Path) -> datetime:
    row = read_json(dest / "row.json")
    try:
        when = datetime.fromisoformat(row["made_at"])
    except (KeyError, TypeError, ValueError):
        return OLDEST
    return when if when.tzinfo else when.replace(tzinfo=UTC)


def _counts(dest: Path) -> bool:
    """A film counts as a previous film when its gate passed or its row was backfilled for an older film."""
    row = read_json(dest / "row.json")
    return isinstance(row, dict) and (row.get("passed") is True or row.get("backfill") is True)


def previous_films(var: Path, brand: str, ep: str) -> list[tuple[str, Path]]:
    """The brand's earlier films, newest first, as (episode, evidence folder): those with a `row.jpg` whose
    row counts (`_counts`), never another version of `ep`'s own film, and only the newest version of each
    other film."""
    root = var / "evidence" / brand
    if not root.is_dir():
        return []
    found = [d for d in root.iterdir() if stem_of(d.name) != stem_of(ep) and (d / "row.jpg").is_file()
             and _counts(d)]
    found.sort(key=lambda d: (_made_at(d), d.name), reverse=True)
    newest: dict[str, Path] = {}
    for d in found:
        newest.setdefault(stem_of(d.name), d)
    return [(d.name, d) for d in newest.values()]


def prior_record(ep: str, folder: Path) -> dict:
    """`film_record` of an earlier film from the copies in its evidence folder; its structure is None when
    the folder has no usable film.json and plan.json (the older hand-written films)."""
    film, plan = read_json(folder / "film.json"), read_json(folder / "plan.json")
    try:
        return film_record(ep, film, plan)
    except ValueError:
        return {"ep": ep, "structure": None, "pieces": []}


# ---- the final watch -------------------------------------------------------------------------------------

def verdict_problems(dest: Path, sheet: Path) -> list[str]:
    """What is wrong with `row_verdict.json` for this sheet; empty when it passes it. Never raises."""
    path = dest / VERDICT_FILE
    if not path.exists():
        return [NEEDS_WATCH]
    unreadable = [f"{VERDICT_FILE} cannot be read"]
    body = read_json(path)
    if not isinstance(body, dict) or body.get("verdict") not in ("pass", "fail"):
        return unreadable
    try:
        sheet_sha = sha256_of(sheet)
    except OSError:
        return unreadable
    reason = body.get("reason")
    reason = reason.strip() if isinstance(reason, str) else ""
    out: list[str] = []
    if not reason:
        out.append("the final watch gave no reason")
    elif body["verdict"] == "fail":
        out.append(f"the final watch failed this film: {reason}")
    if str(body.get("sheet_sha256", "")).lower() != sheet_sha:
        out.append("the final watch was written for a different contact sheet")
    return out
