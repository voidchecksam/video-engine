"""Cues a film plays that have no recording: the mix refuses those, but only after the film is rendered."""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

from clipnet.flagship.film import beat_dicts


def _cues(entries: Any) -> set[str]:
    if not isinstance(entries, list):
        return set()
    return {e["cue"] for e in entries if isinstance(e, dict) and isinstance(e.get("cue"), str)}


def _used(film: dict, recipes: dict) -> Iterable[str]:
    table = recipes.get("beats")
    scenes = film.get("scenes")
    scenes = [s for s in scenes if isinstance(s, dict)] if isinstance(scenes, list) else []
    cues = _cues(film.get("sounds"))
    if len(scenes) > 1:             # a turn sounds between scenes
        cues |= _cues(film.get("turn", recipes.get("turn")))
    for name in {b["beat"] for s in scenes for b in beat_dicts(s.get("props"))}:
        cues |= _cues(table.get(name)) if isinstance(table, dict) else set()
    return sorted(cues)


def sound_problems(film: Any, recipes: Any, brand: str, library: Path) -> list[str]:
    """One sentence for each cue with no file in the channel's kit or the shared folder (`mix_episode.sound_files`)."""
    if not isinstance(film, dict) or not isinstance(recipes, dict) or not library.is_dir():
        return []
    return [f"cue '{cue}' has no sound for {brand}: put a .wav in media/library/sfx/<that cue>/ or use another cue"
            for cue in _used(film, recipes)
            if not any(any((library / rel / cue).glob("*.wav")) for rel in (f"kits/{brand}", "."))]
