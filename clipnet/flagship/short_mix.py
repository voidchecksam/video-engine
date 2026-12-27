"""A Short's own mix: its recorded cold line, a breath, then its segment of the episode, with the music that plays under
that segment (starting fresh under the cold line) and the segment's effects and ambience moved to match. The result is a
plan and a voice track in the episode mixer's own format, so a Short is mixed and checked exactly like an episode."""
from __future__ import annotations

from typing import Any

import numpy as np


def short_music_line(short_id: str, gap: float) -> str:
    """The shorts log line both gates read (`qa_gate.music_results`, `shorts_gate.last_music_gaps`)."""
    return f"{short_id} music {gap:.1f} dB under the voice"


def short_inputs(plan: dict[str, Any], voice: np.ndarray, sr: int, cold: np.ndarray | None, cold_text: str, a: float,
                 b: float, gap: float = 0.25) -> tuple[dict[str, Any], np.ndarray]:
    """The mixer's plan and voice for one Short: the episode window [a, b) seconds, led by the cold line. A Short of a
    set has no cold line (None): its window starts with its hook."""
    if cold is None:
        cold, gap = np.zeros(0, np.float32), 0.0
    lead = len(cold) / sr + gap
    total = lead + (b - a)
    move = lead - a
    fps = plan["fps"]
    lines = [{"start": 0.0, "end": len(cold) / sr, "text": cold_text}] if len(cold) else []
    lines += [{**x, "start": x["start"] + move, "end": x["end"] + move} for x in plan["lines"] if a <= x["start"] < b]
    at = a if len(cold) else a + 0.1       # a set's window starts on a track change, rounded to a frame either way
    track = next((m for m in plan["music"] if m["from"] <= at < m["to"]), plan["music"][-1])
    sfx = [{**e, "at": round(e["at"] / fps * fps + move * fps)} for e in plan["sfx"] if a <= e["at"] / fps < b]
    amb = [{**x, "from": max(0.0, x["from"] + move), "to": min(total, x["to"] + move)}
           for x in plan.get("ambience", []) if x["from"] < b and x["to"] > a]
    short = {**plan, "seconds": total, "lines": lines, "sfx": sfx, "ambience": amb,
             "music": [{**track, "from": 0.0, "to": total}]}
    gap_n = int(round(gap * sr))
    seg = voice[int(round(a * sr)):int(round(b * sr))]
    return short, np.concatenate([cold.astype(np.float32), np.zeros(gap_n, np.float32), seg.astype(np.float32)])
