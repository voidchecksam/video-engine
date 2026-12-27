"""The music a film names must be in the library and have a licence sheet that says who made it."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

def music_artists(licences: Path) -> dict[str, str]:
    """Track name to artist, from the licence sheet beside every track."""
    out = {}
    for sheet in sorted(licences.glob("*/*.txt")):
        found = re.search(r"^Artist:\s*(.+?)\s*$", sheet.read_text(encoding="utf-8", errors="replace"), re.M)
        if found:
            out[sheet.stem] = found.group(1)
    return out


def _tracks(film: Any) -> list[str]:
    music = film.get("music") if isinstance(film, dict) else None
    return list(dict.fromkeys(m["track"] for m in music or [] if isinstance(m, dict) and isinstance(m.get("track"), str)))


def missing_music(film: Any, library: set[str], artists: dict[str, str]) -> list[str]:
    """One sentence for each track the mix cannot open, or whose licence nobody can show: found before the film is
        drawn, not after."""
    out = []
    for t in _tracks(film):
        if t not in library:
            out.append(f"music track '{t}' has no file in media/library/music/cc0: pick one that is there")
        elif t not in artists:
            out.append(f"music track '{t}' has no licence sheet in media/library/music/LICENSES: pick one that has")
    return out
