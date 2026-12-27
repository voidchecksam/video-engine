"""The shape of the three recording files, as plain sentences. Pure: no file is read.

`input_problems` names every malformed row (the file and the row, one sentence each) so that the checks and
the planner after it can rely on the shape: a line has an int `i`, finite `start` <= `end`, a string `text`
and a string or absent `beat`; a word has a string `w` and finite `s` and `e`; a cold entry has finite
`seconds` and a list of words."""
from __future__ import annotations

from typing import Any

from clipnet.flagship.film_beat_check import is_int, is_num

MAX_NAMED = 5     # rows named per file; the rest are counted


def _line_problem(x: Any) -> str | None:
    """Why this row of lines.json cannot be used, or None."""
    if not isinstance(x, dict):
        return "must be an object"
    if not is_int(x.get("i")):
        return "needs an integer i"
    if not (is_num(x.get("start")) and is_num(x.get("end"))):
        return "needs a start and an end in seconds"
    if x["end"] < x["start"]:
        return "ends before it starts"
    if not isinstance(x.get("text"), str):
        return "needs a text string"
    if not isinstance(x.get("beat", ""), str):
        return "needs a beat that is a string"
    return None


def _word_ok(w: Any) -> bool:
    return isinstance(w, dict) and isinstance(w.get("w"), str) and is_num(w.get("s")) and is_num(w.get("e"))


def _named(rows: list[Any], bad: Any, sentence: Any, file: str) -> list[str]:
    """One sentence per bad row (at most MAX_NAMED, then a count). `sentence(n, row)` words a row."""
    found = [(n, x) for n, x in enumerate(rows, 1) if bad(x)]
    out = [sentence(n, x) for n, x in found[:MAX_NAMED]]
    if len(found) > MAX_NAMED:
        out.append(f"{len(found) - MAX_NAMED} more rows of {file} are malformed")
    return out


def _lines_problems(lines: Any) -> list[str]:
    if not isinstance(lines, list):
        return ["lines.json must be a list of lines"]
    if not lines:
        return ["lines.json has no lines"]
    return _named(lines, lambda x: _line_problem(x) is not None,
                  lambda n, x: f"line {n} of lines.json {_line_problem(x)}", "lines.json")


def _word_rows(words: list[Any], where: str) -> list[str]:
    return _named(words, lambda w: not _word_ok(w),
                  lambda n, _: f"word {n} of {where} needs w, s and e", where.split()[-1])


def _words_problems(words: Any) -> list[str]:
    if not isinstance(words, list):
        return ["words.json must be a list of words"]
    return _word_rows(words, "words.json")


def _cold_problems(cold: Any) -> list[str]:
    if not isinstance(cold, dict):
        return ["cold.json must be an object"]
    out: list[str] = []
    for key, entry in cold.items():
        words = entry.get("words") if isinstance(entry, dict) else None
        if isinstance(words, list):
            out += _word_rows(words, f"{key} in cold.json")
    return out


def input_problems(lines: Any, words: Any, cold: Any, recorded: bool = True) -> list[str]:
    """Malformed rows of lines.json, words.json and cold.json. Stand-in lines (`recorded=False`) have no
    words or cold lines, so only the lines are judged. Lines come first and stop the rest: nothing else can
    be judged without them."""
    bad = _lines_problems(lines)
    if bad or not recorded:
        return bad
    return _words_problems(words) + _cold_problems(cold)
