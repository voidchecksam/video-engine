"""How long a performance script will run, estimated before anything is recorded.

Narrators speak at different speeds (2.3 to 3.4 words a second while speaking), so a word count that fits one
voice overruns another. The estimate is the narrator's speaking rate, taken from the lines of the channel's last
recording (`lines.json`), plus the pauses this script writes (`/`, `//`, `///`, blank lines), which the recording
reproduces exactly. It is checked against the limits the gates apply after recording: the film's length and each
`## S` section's length for its shape (`qa.SHAPES`), with a margin inside each, because the recording still decides.
Expect the estimate to be a few percent out.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from clipnet.flagship.episode import SEGMENT
from clipnet.flagship.performance import GAPS, parse_performance
from clipnet.flagship.qa import SHAPES
from clipnet.flagship.shorts_gate import LENGTH

MIN_SPOKEN_S = 60.0             # a shorter recording says little about a narrator's rate
FILM_MARGIN_S = 30.0            # an estimate this close to a film limit is treated as over it
SHORT_MARGIN_S = 4.0
SHORT_EDGES_S = 1.35            # what `episode.build_shorts` adds: 0.25 after the hook, 0.35 before the section, 0.75 after
HOOK_MARGIN_S = 6.5             # nine real Shorts, hook and section together: 4.7 s shorter to 6.6 s longer than estimated


@dataclass(frozen=True)
class Section:
    name: str
    words: int
    seconds: float              # with every pause, as it counts toward the film
    window: float               # first word to last word, as a Short is measured
    hook: float = 0.0           # the Short's spoken hook, from `## Shorts`


@dataclass(frozen=True)
class Estimate:
    sections: tuple[Section, ...]
    words: int
    seconds: float


def speaking_rate(lines: list[dict[str, Any]]) -> float:
    """Words a second while speaking, pauses between lines left out (`lines.json`: text, start, end per line)."""
    spoken = sum(float(x["end"]) - float(x["start"]) for x in lines)
    if spoken < MIN_SPOKEN_S:
        raise ValueError(f"the recording has {spoken:.0f} s of speech, too little to take a rate from")
    return sum(len(str(x["text"]).split()) for x in lines) / spoken


def _pause(gap: str | float) -> float:
    return GAPS[gap] if isinstance(gap, str) else float(gap)


def estimate(script: str, words_per_second: float) -> Estimate:
    """Seconds per section and for the film. The hook lines under `## Shorts` are not part of the film."""
    every = parse_performance(script)
    takes = [t for t in every if not t.cold]
    hooks = {t.cold.lower(): len(t.text.split()) / words_per_second for t in every if t.cold}
    names = list(dict.fromkeys(t.beat for t in takes))
    sections = []
    for name in names:
        mine = [t for t in takes if t.beat == name]
        words = sum(len(t.text.split()) for t in mine)
        seconds = words / words_per_second + sum(_pause(t.gap) for t in mine)
        sections.append(Section(name, words, seconds, seconds - _pause(mine[-1].gap), hooks.get(name.lower(), 0.0)))
    return Estimate(tuple(sections), sum(s.words for s in sections), sum(s.seconds for s in sections))


def film_limits(shape: str) -> tuple[float, float]:
    lo, hi = SHAPES[shape].length
    return lo + FILM_MARGIN_S, hi - FILM_MARGIN_S


def short_limits(shape: str) -> tuple[float, float]:
    lo, hi = SHAPES[shape].segment
    return lo + SHORT_MARGIN_S, hi - SHORT_MARGIN_S


def problems(est: Estimate, shape: str) -> list[str]:
    """Why this script is likely to fail a length gate once recorded; empty when it fits with the margins."""
    lo, hi = film_limits(shape)
    out = []
    if not lo <= est.seconds <= hi:
        out.append(f"the film is about {est.seconds:.0f} s, a {shape} film wants {lo:.0f} to {hi:.0f}")
    s_lo, s_hi = short_limits(shape)
    for s in est.sections:
        if SEGMENT.match(s.name) and not s_lo <= s.window <= s_hi:
            out.append(f"{s.name.upper()} is about {s.window:.0f} s ({s.words} words), a Short wants "
                       f"{s_lo:g} to {s_hi:g}")
        whole = s.hook + SHORT_EDGES_S + s.window
        if SEGMENT.match(s.name) and s.hook and whole > LENGTH[1] - HOOK_MARGIN_S:
            out.append(f"{s.name.upper()} with its hook is about {whole:.0f} s, a finished Short wants "
                       f"{LENGTH[1] - HOOK_MARGIN_S:g} or less: shorten the hook")
    return out
