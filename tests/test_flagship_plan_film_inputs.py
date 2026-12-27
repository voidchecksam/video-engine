"""Rows of lines.json, words.json and cold.json that parse but are malformed are reported, never raised."""

import copy
import math
from typing import Any

import pytest

from clipnet.flagship.planner_check import check, problems
from tests.film_helpers import RECIPES
from tests.plan_film_helpers import COLD, LINES, WORDS, film

ROW = 4  # a row of the S1 segment (beat s1), so a missing text would once have been a KeyError


def with_row(row: Any) -> list[Any]:
    lines = copy.deepcopy(LINES)
    lines[ROW] = row
    return lines


def without(key: str) -> dict:
    return {k: v for k, v in LINES[ROW].items() if k != key}


def changed(**kw: Any) -> dict:
    return {**LINES[ROW], **kw}


LINE_CASES = {
    "no text on an s beat": (with_row(without("text")), "line 5 of lines.json needs a text string"),
    "no i": (with_row(without("i")), "line 5 of lines.json needs an integer i"),
    "i is a bool": (with_row(changed(i=True)), "line 5 of lines.json needs an integer i"),
    "i is a string": (with_row(changed(i="4")), "line 5 of lines.json needs an integer i"),
    "null row": (with_row(None), "line 5 of lines.json must be an object"),
    "string row": (with_row("line"), "line 5 of lines.json must be an object"),
    "no start": (with_row(without("start")), "line 5 of lines.json needs a start and an end in seconds"),
    "end is nan": (with_row(changed(end=math.nan)),
                   "line 5 of lines.json needs a start and an end in seconds"),
    "start is a string": (with_row(changed(start="3")),
                          "line 5 of lines.json needs a start and an end in seconds"),
    "ends before it starts": (with_row(changed(end=LINES[ROW]["start"] - 1)),
                              "line 5 of lines.json ends before it starts"),
    "text is a number": (with_row(changed(text=4)), "line 5 of lines.json needs a text string"),
    "beat is a number": (with_row(changed(beat=7)), "line 5 of lines.json needs a beat that is a string"),
    "a dict, not a list": ({"0": LINES[0]}, "lines.json must be a list of lines"),
    "null file": (None, "lines.json must be a list of lines"),
}
WORD_CASES = {
    "w is a number": ([*WORDS[:1], {"w": 4, "s": 1.0, "e": 2.0}], "word 2 of words.json needs w, s and e"),
    "null row": ([*WORDS[:1], None], "word 2 of words.json needs w, s and e"),
    "no e": ([*WORDS[:1], {"w": "x", "s": 1.0}], "word 2 of words.json needs w, s and e"),
    "s is nan": ([{"w": "x", "s": math.nan, "e": 1.0}], "word 1 of words.json needs w, s and e"),
    "a dict, not a list": ({"w": "x"}, "words.json must be a list of words"),
    "null file": (None, "words.json must be a list of words"),
}
S1_WORD = {"w": "x", "s": 0.0, "e": 0.5}
COLD_CASES = {
    "word w is a number": ({"S1": {"seconds": 4.0, "words": [{**S1_WORD, "w": 4}]}, "S2": COLD["S2"]},
                           "word 1 of S1 in cold.json needs w, s and e"),
    "null word": ({"S1": {"seconds": 4.0, "words": [None]}, "S2": COLD["S2"]},
                  "word 1 of S1 in cold.json needs w, s and e"),
    "null entry": ({"S1": None, "S2": COLD["S2"]}, "cold.json has no usable line for S1"),
    "seconds is a string": ({"S1": {"seconds": "4", "words": []}, "S2": COLD["S2"]},
                            "cold.json has no usable line for S1"),
    "words is a string": ({"S1": {"seconds": 4.0, "words": "no"}, "S2": COLD["S2"]},
                          "cold.json has no usable line for S1"),
    "a list, not an object": ([COLD["S1"]], "cold.json must be an object"),
    "null file": (None, "cold.json must be an object"),
}


def run(**given: Any) -> list[str]:
    args = {"lines": LINES, "words": WORDS, "cold": COLD, **given}
    return problems(film(), args["lines"], RECIPES, args["cold"], args["words"])


@pytest.mark.parametrize("lines, expected", LINE_CASES.values(), ids=LINE_CASES)
def test_a_malformed_lines_file_is_a_problem_not_an_exception(lines: Any, expected: str) -> None:
    assert expected in run(lines=lines)


@pytest.mark.parametrize("words, expected", WORD_CASES.values(), ids=WORD_CASES)
def test_a_malformed_words_file_is_a_problem_not_an_exception(words: Any, expected: str) -> None:
    assert expected in run(words=words)


@pytest.mark.parametrize("cold, expected", COLD_CASES.values(), ids=COLD_CASES)
def test_a_malformed_cold_file_is_a_problem_not_an_exception(cold: Any, expected: str) -> None:
    assert expected in run(cold=cold)


def test_every_malformed_row_is_named_not_only_the_first() -> None:
    lines = copy.deepcopy(LINES)
    lines[3], lines[9] = None, {**lines[9], "text": 5}
    probs = run(lines=lines)
    assert "line 4 of lines.json must be an object" in probs
    assert "line 10 of lines.json needs a text string" in probs


def test_a_stand_in_run_does_not_read_words_or_cold() -> None:
    structure, timing = check(film(), LINES, RECIPES, None, None, stand_in=True)
    assert not any("words.json" in p or "cold.json" in p for p in structure + timing)
