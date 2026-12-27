"""Roster films (every entry on a list, one chapter each, with a scoreboard): a film-level `roster` block (what the
scoreboard measures, the entries in ladder order) and the four scene types a brand names in `scenes/roster.json`
(cold open, entry chapter, scoreboard, hand-off). Pure checks, except `read_kinds`, which reads that one file.
The format is in video/src/kit/ROSTER.md.

Scene props point at entries by id: an entry chapter has `entry`, a board has `fill`, a hand-off has `from` and
`to`. Every problem is one plain sentence naming the scene id or the entry id."""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import Any

from clipnet.flagship.episode import frames
from clipnet.flagship.film import shown
from clipnet.flagship.film_beat_check import is_int, is_num, scene_label

ROSTER_FILE = "scenes/roster.json"
ENTRY_COUNTS = {"floor": (5, 6), "spotlight": (6, 10)}
LIMITS = {"name": 40, "fact": 40, "facts": (2, 3), "measure_name": 24, "unit": 12}
YEARS = (-4000, 2100)   # a negative year is BC (-2560 is 2560 BC); there is no year 0
OPEN_MAX_S = 45.0       # the cold open, from 0 to the first entry chapter
VERDICT_MAX_S = 60.0    # the verdict, from the end of the last scoreboard to the end of the narration
ENTRY_ID = re.compile(r"[a-z0-9-]{1,24}\Z")
ROLES = ("open", "entry", "board", "handoff")
BAD_KINDS = (f"{ROSTER_FILE} must name four different, non-empty scene types under open, entry, board and "
             "handoff, and nothing else but an optional \"bc\": true or false")


@dataclass(frozen=True)
class RosterKinds:
    open: str
    entry: str
    board: str
    handoff: str
    bc: bool = False   # the brand's scenes can draw a year before 1 AD (`"bc": true` in roster.json)

    def types(self) -> frozenset[str]:
        return frozenset((self.open, self.entry, self.board, self.handoff))


def read_kinds(brand_dir: Path) -> tuple[RosterKinds | None, str | None]:
    """(kinds, None); (None, None) when the brand has no roster.json; (None, why) when it cannot be used."""
    path = Path(brand_dir) / ROSTER_FILE
    if not path.is_file():
        return None, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as err:
        return None, f"{ROSTER_FILE} cannot be read: {shown(err, 80)}"
    if not (isinstance(data, dict) and set(ROLES) <= set(data) <= {*ROLES, "bc"}):
        return None, BAD_KINDS
    values = [data[r] for r in ROLES]
    if not all(isinstance(v, str) and v for v in values) or len(set(values)) != 4:
        return None, BAD_KINDS
    if "bc" in data and not isinstance(data["bc"], bool):
        return None, BAD_KINDS
    return RosterKinds(*values, bc=data.get("bc", False)), None


def _text_problem(label: str, value: Any, limit: int) -> list[str]:
    if not (isinstance(value, str) and value):
        return [f"{label} must be a non-empty string"]
    if len(value) > limit:
        return [f"{label} has {len(value)} characters (at most {limit})"]
    return []


def _measure_problems(measure: Any) -> list[str]:
    if not isinstance(measure, dict):
        return ["the roster measure must be an object"]
    if not (isinstance(measure.get("name"), str) and measure["name"]):
        out = ["the roster measure needs a name"]
    else:
        out = _text_problem("the roster measure name", measure["name"], LIMITS["measure_name"])
    out += _text_problem("the roster measure unit", measure.get("unit"), LIMITS["unit"])
    if measure.get("better") not in ("more", "less"):
        out.append(f"the roster measure's better is '{shown(measure.get('better'))}', not 'more' or 'less'")
    if "yardstick" in measure:
        yard = measure["yardstick"]
        if not (isinstance(yard, dict) and isinstance(yard.get("name"), str) and yard["name"]
                and _is_score(yard.get("score"))):
            out.append("the roster yardstick must be {name, score} with a score of 0 or more")
    return out


def _is_score(value: Any) -> bool:
    return is_num(value) and not math.isnan(value) and value >= 0


def _facts_problems(label: str, facts: Any) -> list[str]:
    lo, hi = LIMITS["facts"]
    if not (isinstance(facts, list) and lo <= len(facts) <= hi):
        return [f"{label} needs {lo} or {hi} facts"]
    out: list[str] = []
    for n, fact in enumerate(facts, 1):
        out += _text_problem(f"{label} fact {n}", fact, LIMITS["fact"])
    return out


def _entry_problems(n: int, entry: Any, bc: bool = False) -> list[str]:
    if not isinstance(entry, dict):
        return [f"roster entry {n} is not an object"]
    eid = entry.get("id")
    label = f"roster entry {n} ('{shown(eid)}')"
    out = [] if isinstance(eid, str) and ENTRY_ID.match(eid) else [
        f"{label} has id '{shown(eid)}': use 1 to 24 of a-z, 0-9 and -"]
    out += _text_problem(f"{label} name", entry.get("name"), LIMITS["name"])
    year = entry.get("year")
    if not (is_int(year) and YEARS[0] <= year <= YEARS[1] and year != 0):
        out.append(f"{label} has year {shown(year)}, not a whole year from {YEARS[0]} to {YEARS[1]}, never 0")
    elif year < 0 and not bc:
        out.append(f"{label} has year {year}, a BC year, but this channel's scenes draw only years from 1 on "
                   f"(a brand that draws BC years says so with \"bc\": true in {ROSTER_FILE})")
    if not _is_score(entry.get("score")):
        out.append(f"{label} has score {shown(entry.get('score'))}, not a number of 0 or more")
    out += _facts_problems(label, entry.get("facts"))
    if "twist" in entry and not isinstance(entry["twist"], bool):
        out.append(f"{label} twist must be true or false")
    if "extra" in entry and not isinstance(entry["extra"], dict):
        out.append(f"{label} extra must be an object")
    return out


def _ladder_problems(entries: list[Any], better: Any) -> list[str]:
    rows = [(n, e) for n, e in enumerate(entries, 1) if isinstance(e, dict) and _is_score(e.get("score"))]
    last = len(entries)
    out = [f"roster entry {n} ('{shown(e.get('id'))}') is the twist, but only the last entry may be"
           for n, e in rows if e.get("twist") is True and n != last]
    down = better == "less"
    for (_, a), (n, b) in pairwise(rows):
        if n == last and b.get("twist") is True:
            continue
        if (b["score"] > a["score"]) if down else (b["score"] < a["score"]):
            way = "above" if down else "below"
            out.append(f"roster entry {n} ('{shown(b.get('id'))}') breaks the ladder: its score {b['score']:g} "
                       f"is {way} the {a['score']:g} before it")
    return out


def _block_problems(film: dict, roster: dict, bc: bool = False) -> list[str]:
    out = _measure_problems(roster.get("measure"))
    entries = roster.get("entries")
    if not isinstance(entries, list):
        return [*out, "the roster entries must be a list"]
    shape = film.get("shape")
    if shape not in ENTRY_COUNTS:
        out.append(f"a roster film is floor or spotlight, this one is '{shown(shape)}'")
    else:
        lo, hi = ENTRY_COUNTS[shape]
        if not lo <= len(entries) <= hi:
            out.append(f"the roster has {len(entries)} entries, a {shape} film needs {lo} to {hi}")
    seen: set[str] = set()
    for n, e in enumerate(entries, 1):
        out += _entry_problems(n, e, bc)
        eid = e.get("id") if isinstance(e, dict) else None
        if isinstance(eid, str) and eid in seen:
            out.append(f"roster entry {n} repeats the id '{shown(eid)}'")
        if isinstance(eid, str):
            seen.add(eid)
    measure = roster.get("measure")
    return out + _ladder_problems(entries, measure.get("better") if isinstance(measure, dict) else None)


@dataclass(frozen=True)
class _Ref:
    """A roster scene: where it is, its label, its role and the entry ids it names (None when missing)."""
    pos: int
    label: str
    role: str
    ids: tuple[str | None, ...]


def _refs(scenes: list[Any], kinds: RosterKinds) -> list[_Ref]:
    keys = {"open": (), "entry": ("entry",), "board": ("fill",), "handoff": ("from", "to")}
    by_type = {getattr(kinds, r): r for r in ROLES}
    out: list[_Ref] = []
    for i, sc in enumerate(scenes):
        role = by_type.get(sc.get("type")) if isinstance(sc, dict) else None
        if role is None:
            continue
        props = sc.get("props") if isinstance(sc.get("props"), dict) else {}
        ids = tuple(props.get(k) if isinstance(props.get(k), str) else None for k in keys[role])
        out.append(_Ref(i, scene_label(i, sc), role, ids))
    return out


def _key_problems(refs: list[_Ref], known: set[str]) -> tuple[list[str], list[_Ref]]:
    """(problems, the refs whose ids all exist): a missing key or an id not in the roster is named."""
    keys = {"entry": ("entry",), "board": ("fill",), "handoff": ("from", "to")}
    out: list[str] = []
    good: list[_Ref] = []
    for r in refs:
        bad = False
        for key, eid in zip(keys.get(r.role, ()), r.ids, strict=True):
            if eid is None:
                out.append(f"{r.label} is a roster {r.role} scene with no '{key}' entry id in its props")
                bad = True
            elif eid not in known:
                out.append(f"{r.label} names entry '{shown(eid)}' in '{key}', which is not in the roster")
                bad = True
        good += [] if bad else [r]
    return out, good


def _open_problems(refs: list[_Ref], kinds: RosterKinds) -> list[str]:
    opens = [r for r in refs if r.role == "open"]
    if len(opens) != 1:
        return [f"a roster film has one cold open scene ('{kinds.open}'), this one has {len(opens)}"]
    return [] if opens[0].pos == 0 else [f"{opens[0].label} is the cold open but is not the first scene"]


def _first(refs: list[_Ref], role: str) -> dict[str, _Ref]:
    out: dict[str, _Ref] = {}
    for r in refs:
        if r.role == role:
            out.setdefault(r.ids[0], r)
    return out


def _count_problems(refs: list[_Ref], ids: list[str]) -> list[str]:
    out: list[str] = []
    names = {"entry": "chapter scene", "board": "scoreboard scene"}
    for role, what in names.items():
        for eid in ids:
            n = sum(1 for r in refs if r.role == role and r.ids[0] == eid)
            if n == 2 and role == "board" and eid == ids[-1]:
                continue      # the full board may come back once, after cutaways to the games it names
            if n != 1:
                out.append(f"entry '{eid}' has no {what}" if n == 0 else f"entry '{eid}' has {n} {what}s")
    for eid in ids[1:]:
        n = sum(1 for r in refs if r.role == "handoff" and r.ids[1] == eid)
        if n != 1:
            out.append(f"entry '{eid}' has no hand-off leading into it" if n == 0
                       else f"entry '{eid}' has {n} hand-offs leading into it")
    return out


def _chapter_order(refs: list[_Ref], ids: list[str]) -> list[str]:
    chapters = _first(refs, "entry")
    out: list[str] = []
    for a, b in pairwise(ids):
        if a in chapters and b in chapters and chapters[b].pos < chapters[a].pos:
            out.append(f"{chapters[b].label}, the chapter of entry '{b}', comes before the chapter of entry '{a}'")
    return out


def _board_order(refs: list[_Ref], ids: list[str]) -> list[str]:
    chapters = _first(refs, "entry")
    nxt = dict(pairwise(ids))
    out: list[str] = []
    for r in (r for r in refs if r.role == "board"):
        eid = r.ids[0]
        own, after = chapters.get(eid), chapters.get(nxt.get(eid, ""))
        if own is not None and r.pos < own.pos:
            out.append(f"{r.label} fills '{eid}' before the chapter of entry '{eid}'")
        elif after is not None and r.pos > after.pos:
            out.append(f"{r.label} fills '{eid}' after the chapter of the next entry, '{nxt[eid]}'")
    return out


def _handoff_order(refs: list[_Ref], ids: list[str]) -> list[str]:
    chapters, boards = _first(refs, "entry"), _first(refs, "board")
    nxt = dict(pairwise(ids))
    last_board = max((r.pos for r in refs if r.role == "board"), default=-1)
    out: list[str] = []
    for r in (r for r in refs if r.role == "handoff"):
        a, b = r.ids
        if r.pos > last_board:
            out.append(f"{r.label} is a hand-off after the last board; the film ends on the verdict")
        elif nxt.get(a) != b:
            want = f"'{nxt[a]}'" if a in nxt else "nothing: it is the last entry"
            out.append(f"{r.label} hands off from '{a}' to '{b}', but the entry after '{a}' is {want}")
        elif not (a in boards and boards[a].pos < r.pos and b in chapters and r.pos < chapters[b].pos):
            out.append(f"{r.label} hands off from '{a}' to '{b}' but is not between the scoreboard of '{a}' "
                       f"and the chapter of '{b}'")
    return out


def _scene_problems(scenes: Any, ids: list[str], kinds: RosterKinds) -> list[str]:
    if not isinstance(scenes, list):
        return []
    refs = _refs(scenes, kinds)
    out, good = _key_problems(refs, set(ids))
    out += _open_problems(refs, kinds) + _count_problems(good, ids)
    return out + _chapter_order(good, ids) + _board_order(good, ids) + _handoff_order(good, ids)


def _entry_ids(roster: dict) -> list[str]:
    entries = roster.get("entries")
    if not isinstance(entries, list):
        return []
    return [e["id"] for e in entries if isinstance(e, dict) and isinstance(e.get("id"), str)]


def roster_problems(film: Any, kinds: RosterKinds | None) -> list[str]:
    """Everything wrong with a film's roster block and the order of its roster scenes; empty when the film
    is sound or is not a roster film at all."""
    if not isinstance(film, dict):
        return []
    scenes = film.get("scenes")
    if "roster" not in film:
        used = kinds is not None and isinstance(scenes, list) and any(
            isinstance(sc, dict) and sc.get("type") in kinds.types() for sc in scenes)
        return ["this film uses the roster scene types but has no roster block"] if used else []
    if kinds is None:
        return ["this film has a roster block, but its brand has no scenes/roster.json"]
    roster = film["roster"]
    if not isinstance(roster, dict):
        return ["the roster block must be an object"]
    return _block_problems(film, roster, kinds.bc) + _scene_problems(scenes, _entry_ids(roster), kinds)


@dataclass(frozen=True)
class Chapter:
    """One entry's spans in seconds: its chapter scene, its scoreboard fill, its hand-off (None for the last)."""
    id: str
    entry: tuple[float, float]
    fill: tuple[float, float]
    handoff: tuple[float, float] | None


def _spans(film: dict, starts: dict[str, float], end: float) -> list[tuple[dict, tuple[float, float]]]:
    """(scene, (start, next scene's start or the film's end)) in scene order."""
    scenes = film["scenes"]
    times = [starts[sc["id"]] for sc in scenes] + [end]
    return [(sc, (times[i], times[i + 1])) for i, sc in enumerate(scenes)]


def _span_of(spans: list, kind: str, key: str, eid: str) -> tuple[float, float] | None:
    """From the start of the entry's first such scene to the end of its last (the last board may come back once)."""
    found = [sp for sc, sp in spans if sc.get("type") == kind
             and isinstance(sc.get("props"), dict) and sc["props"].get(key) == eid]
    return (found[0][0], found[-1][1]) if found else None


def chapters(film: dict, starts: dict[str, float], end: float, kinds: RosterKinds) -> list[Chapter]:
    """Each entry's spans, in roster order, for a film whose roster problems are empty."""
    if not isinstance(film.get("roster"), dict):
        return []
    spans = _spans(film, starts, end)
    out: list[Chapter] = []
    for eid in _entry_ids(film["roster"]):
        entry, fill = _span_of(spans, kinds.entry, "entry", eid), _span_of(spans, kinds.board, "fill", eid)
        if entry is not None and fill is not None:
            out.append(Chapter(eid, entry, fill, _span_of(spans, kinds.handoff, "from", eid)))
    return out


def _open_and_verdict(ch: list[Chapter], speech_end: float) -> tuple[float, float]:
    """(the cold open, from 0 to the first chapter; the verdict, from the last board's end to the last word)."""
    return ch[0].entry[0], max(0.0, speech_end - ch[-1].fill[1])


def chapter_summary(film: dict, starts: dict[str, float], end: float, speech_end: float,
                    kinds: RosterKinds) -> list[str]:
    """The lines a plan run prints for a roster film: the cold open and verdict, then each chapter's length
    (its chapter scene to the end of its hand-off, or of its board for the last). Empty without a roster."""
    ch = chapters(film, starts, end, kinds)
    if not ch:
        return []
    cold, verdict = _open_and_verdict(ch, speech_end)
    return [f"cold open {cold:.1f} s, verdict {verdict:.1f} s",
            *(f"  chapter {c.id}: {(c.handoff or c.fill)[1] - c.entry[0]:.1f} s" for c in ch)]


def timing_problems(film: dict, starts: dict[str, float], end: float, speech_end: float,
                    holds: list[tuple[float, float]], kinds: RosterKinds) -> list[str]:
    """The cold open over 45 s, a verdict over 60 s, and holds that are not on a scoreboard scene."""
    ch = chapters(film, starts, end, kinds)
    if not ch:
        return []
    out: list[str] = []
    cold, verdict = _open_and_verdict(ch, speech_end)
    if cold > OPEN_MAX_S:
        out.append(f"the cold open runs {cold:.1f} s before the first entry; at most {OPEN_MAX_S:g}")
    if verdict > VERDICT_MAX_S:
        out.append(f"the verdict runs {verdict:.1f} s after the last scoreboard; at most {VERDICT_MAX_S:g}")
    boards = [sp for sc, sp in _spans(film, starts, end) if sc.get("type") == kinds.board]
    for n, (a, b) in enumerate(holds, 1):
        if not any(lo <= a and b <= hi for lo, hi in boards):
            out.append(f"hold {n} ({a:.1f}-{b:.1f} s) is not on a scoreboard scene: the board's filled state "
                       "is the hold")
    return out


def roster_object(film: dict, starts: dict[str, float], end: float, kinds: RosterKinds) -> dict | None:
    """The roster as the Film carries it: measure, entries and each chapter's spans in whole frames from the
    film's start (the same frames as the scenes' start and end). None when the film has no roster."""
    roster = film.get("roster")
    if not isinstance(roster, dict):
        return None

    def span(sp: tuple[float, float] | None) -> list[int] | None:
        return None if sp is None else [frames(sp[0]), frames(sp[1])]

    timeline = [{"id": c.id, "entry": span(c.entry), "fill": span(c.fill), "handoff": span(c.handoff)}
                for c in chapters(film, starts, end, kinds)]
    return {"measure": roster["measure"], "entries": roster["entries"], "timeline": timeline}
