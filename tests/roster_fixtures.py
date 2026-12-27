"""A roster film for the roster core's tests: a floor film whose scenes run cold open, then entry chapter, board
and hand-off for each entry (no hand-off after the last board), then one closing set piece."""

import json

from clipnet.flagship.roster import RosterKinds

KINDS = RosterKinds("welcome", "exhibit", "wait-board", "carousel")
FIRST_ENTRY_LINE = 20     # with 3 s stand-in lines the cold open runs about 60 s
LINE_STEP = 6


def entries(n: int) -> list[dict]:
    return [{"id": f"e{k}", "name": f"Entry {k}", "year": 1990 + k, "score": k,
             "facts": [f"fact {k}a", f"fact {k}b"]} for k in range(1, n + 1)]


def roster_scenes(n: int, kinds: RosterKinds = KINDS) -> list[dict]:
    out = [{"id": "open", "type": kinds.open, "line": 0, "turn": "cut"}]
    for k in range(1, n + 1):
        out.append({"id": f"x{k}", "type": kinds.entry, "props": {"entry": f"e{k}"}})
        out.append({"id": f"b{k}", "type": kinds.board, "props": {"fill": f"e{k}"}})
        if k < n:
            out.append({"id": f"h{k}", "type": kinds.handoff, "props": {"from": f"e{k}", "to": f"e{k + 1}"}})
    out.append({"id": "verdict", "type": "setpiece", "component": "Verdict"})
    for i, sc in enumerate(out[1:]):
        sc.update(line=FIRST_ENTRY_LINE + LINE_STEP * i, turn="slide")
    return out


def roster_film(n: int = 5) -> dict:
    scenes = roster_scenes(n)
    lines = max(120, scenes[-1]["line"] + 10)
    return {
        "brand": "rostertest", "ep": "ep05", "shape": "floor", "composition": "RosterTest", "lines": lines,
        "roster": {"measure": {"name": "years late", "unit": "years", "better": "more",
                               "yardstick": {"name": "Yard", "score": 2.5}},
                   "entries": entries(n)},
        "scenes": scenes,
        "holds": [{"at": "L30", "seconds": 4.5, "words": "the first board"},
                  {"at": "L60", "seconds": 4.5, "words": "the middle board"},
                  {"at": "L100", "seconds": 4.5, "words": "the last board"}],
        "sounds": [],
        "music": [{"track": "bleu", "from": scenes[0]["id"], "to": "end"}],
        "shorts": {"hooks": {"S1": ["One hook.", "A label"], "S2": ["Two hook.", "A label"]}},
    }


def roster_film_json(n: int = 5) -> dict:
    """The fixture as it comes back from film.json (a fresh deep copy)."""
    return json.loads(json.dumps(roster_film(n)))
