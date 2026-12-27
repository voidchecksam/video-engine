"""Caption words: the script's spelling at the recording's times.

Whisper is right about when a word is said and often wrong about how it is written ("guismondo", no capitals, no
punctuation). `spell` lines the two up and keeps the script's words; figures it heard ("1972", "25 000") stay figures."""
from __future__ import annotations

import re
from difflib import SequenceMatcher
from typing import Any

Word = dict[str, Any]
SCALES = ("thousand", "million", "billion", "trillion")
COUNTED = ("sold", "unsold", "copies", "units", "consoles", "people", "players", "viewers", "views", "subscribers", "times",
           "miles", "feet", "metres", "tonnes", "years", "days", "hours")  # what follows a count, never a price
SAME_ENOUGH = 0.5  # below this the words are not a reading of the text (a stand-in recording): leave them alone


def _key(word: str) -> str:
    return re.sub(r"[^\w]", "", word.lower())


def _tail(word: str) -> str:
    return word[len(word.rstrip(".,!?:;")):]


def _figure(run: list[Word], script: list[str]) -> list[Word]:
    """One caption for a number heard as figures, "25" + "000" back together; [] when the run is anything else."""
    parts = [w["w"].rstrip(".,!?:;").lstrip(",") for w in run]
    if not all(re.fullmatch(r"[$€£]?\d[\d,.]*%?", p) for p in parts):
        return []
    if any(not re.fullmatch(r"\d{3}", p) for p in parts[1:]):
        return []
    sign = "$" if _key(script[-1]) in ("dollar", "dollars") and parts[0][0].isdigit() else ""
    return [{"w": sign + ",".join(parts) + _tail(script[-1]), "s": run[0]["s"], "e": run[-1]["e"]}]


def _unpriced(run: list[Word], after: list[str]) -> list[Word]:
    """Whisper sometimes writes a count as money ("$125 000" sold). The sign goes only when the script's next word
    counts things: prices are often said without "dollars", and there whisper's sign is right."""
    if not after or _key(after[0]) not in COUNTED:
        return run
    return [{**w, "w": w["w"].lstrip("$€£")} for w in run]


def _figures(run: list[Word], script: list[str]) -> list[Word]:
    """Figures heard side by side ("9.9" "11"), one for each stretch between the script's commas, colons and full stops."""
    whole = _figure(run, script)
    if whole:
        return whole
    groups: list[list[str]] = [[]]
    for n, w in enumerate(script):
        groups[-1].append(w)
        if _tail(w) and n < len(script) - 1:
            groups.append([])
    if len(groups) != len(run):
        return []
    each = [_figure([w], g) for w, g in zip(run, groups, strict=True)]
    return [f[0] for f in each] if all(each) else []


def _read(text: str) -> list[str]:
    """The words a viewer reads: no pause marks, and initials written for the voice ("A.I.") without their dots."""
    words = [w for w in text.split() if w.strip("/")]
    return [re.sub(r"^((?:[A-Z]\.){2,})", lambda m: m[1].replace(".", ""), w) for w in words]


def _spread(script: list[str], start: float, end: float) -> list[Word]:
    """The script's words over the time the misheard ones took, longer words longer."""
    total = sum(len(w) for w in script)
    out, at = [], start
    for w in script:
        to = at + (end - start) * len(w) / total
        out.append({"w": w, "s": at, "e": to})
        at = to
    return [*out[:-1], {**out[-1], "e": end}]


def _once(found: list[tuple[int, Word]]) -> list[tuple[int, Word]]:
    """"$750 million dollars" says it twice: the word goes, its comma or full stop stays on the figure."""
    out: list[tuple[int, Word]] = []
    for at, w in found:
        before = [x["w"] for _, x in out[-2:]]
        signed = bool(before) and (before[-1].startswith("$") or (before[0].startswith("$") and _key(before[-1]) in SCALES))
        if _key(w["w"]) in ("dollar", "dollars") and signed:
            place, last = out[-1]
            out = [*out[:-1], (place, {**last, "w": last["w"] + _tail(w["w"]), "e": max(last["e"], w["e"])})]
        else:
            out = [*out, (at, w)]
    return out


def _aligned(words: list[Word], script: list[str]) -> list[tuple[int, Word]] | None:
    """(place in the script, caption word) in order; None when the words are not a reading of the text."""
    match = SequenceMatcher(None, [_key(w) for w in script], [_key(w["w"]) for w in words], autojunk=False)
    if not words or match.ratio() < SAME_ENOUGH:
        return None
    out: list[tuple[int, Word]] = []
    for op, a, b, c, d in match.get_opcodes():
        if op == "equal":
            run = [{**w, "w": s} for s, w in zip(script[a:b], words[c:d], strict=True)]
        elif op == "replace":
            figures = _figures(_unpriced(words[c:d], script[b:b + 1]), script[a:b])
            run = figures or _spread(script[a:b], words[c]["s"], words[d - 1]["e"])
        elif op == "delete":
            start = words[c - 1]["e"] if c else words[0]["s"]
            run = _spread(script[a:b], start, max(start, words[c]["s"]) if c < len(words) else start)
        else:
            run = []
        out += [(a + n, w) for n, w in enumerate(run)]
    return _once(out)


def spell(words: list[Word], text: str) -> list[Word]:
    found = _aligned(words, _read(text))
    return words if found is None else [w for _, w in found]


def by_line(words: list[Word], lines: list[dict[str, Any]]) -> list[Word]:
    """`spell` over a whole recording, each word kept inside its own line: whisper starts the first word after a pause
    early, and a Short would show the next chapter's first word."""
    texts = [_read(x.get("text", "")) for x in lines]
    found = _aligned(words, [w for t in texts for w in t])
    if found is None:
        return words
    line_of = [n for n, t in enumerate(texts) for _ in t]

    def kept(at: int, w: Word) -> Word:
        line = lines[line_of[at]]
        start = min(max(w["s"], line["start"]), line["end"])
        return {**w, "s": start, "e": max(start, min(w["e"], line["end"]))}
    return [kept(at, w) for at, w in found]
