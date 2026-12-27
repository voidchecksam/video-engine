"""Recorded-narration test data for the generic planner: 40 lines with beats, words, cold lines, a voice and a
tree on disk (root with the film and script, var with the recording)."""

import json
import wave
from pathlib import Path

import numpy as np

from tests.film_helpers import RECIPES, mini

BRAND, EP = "orbit", "ep05"
SR = 1000


def beat_of(i: int) -> str:
    return "s1" if 2 <= i <= 15 else "s2" if 20 <= i <= 33 else "intro"


def recorded(offset: float = 0.0) -> list[dict]:
    """The 40 lines as perform.py writes them: 3 s apart, `offset` seconds late."""
    return [
        {"i": i, "beat": beat_of(i), "text": f"Line {i} of the story.",
         "start": 3.0 * i + offset, "end": 3.0 * i + 2.5 + offset}
        for i in range(40)
    ]


LINES = recorded()
WORDS = [
    {"w": "Here's", "s": 0.0, "e": 0.3},
    {"w": "binger,", "s": 3.0, "e": 3.4},
    {"w": "14", "s": 6.0, "e": 6.3},
    {"w": ",000", "s": 6.3, "e": 6.6},
    {"w": "late", "s": 121.0, "e": 121.3},  # after the last line: the planner drops it
]
COLD = {
    "S1": {"seconds": 4.0, "words": [{"w": "binger.", "s": 0.0, "e": 0.5}]},
    "S2": {"seconds": 3.5, "words": [{"w": "Wall", "s": 0.0, "e": 0.5}]},
}
VOICE = np.zeros(125_000, np.int16)
VOICE[10_000:30_000] = 12_000


def film(**changes) -> dict:
    return {**mini(), "ep": EP, **changes}


def script_text(n: int = 40) -> str:
    out, beat = [], None
    for i in range(n):
        if beat_of(i) != beat:
            beat = beat_of(i)
            out.append(f"# {beat}")
        out.append(f"{{3}} Line {i} of the story.")
    return "\n".join([*out, "# Shorts", "{3} S1: Cold one.", "{3} S2: Cold two."]) + "\n"


def put(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def fake_library(root: Path, *data: object) -> None:
    """An empty sound for every cue and a licensed file for every track named anywhere in `data`."""
    library = root / "media/library"
    def walk(node: object) -> None:
        if isinstance(node, dict):
            if isinstance(node.get("cue"), str):
                put(library / "sfx" / node["cue"] / "one.wav", "")
            if isinstance(node.get("track"), str):
                put(library / "music/cc0" / f"{node['track']}.flac", "")
                put(library / "music/LICENSES/test" / f"{node['track']}.txt", "Artist: Nobody")
        for child in node.values() if isinstance(node, dict) else node if isinstance(node, (list, tuple)) else []:
            walk(child)
    for item in data:
        walk(item)


def write_tree(base: Path, the_film: dict | None = None, recording: bool = True, script: bool = True,
               lines: list[dict] | None = None) -> tuple[Path, Path]:
    """(root, var) under `base`; film.json, sound.json, the script and, when `recording`, the files perform.py
    leaves in the episode folder."""
    root, var = base / "root", base / "var"
    brand_dir = root / "video/src/brands" / BRAND
    put(brand_dir / "films" / EP / "film.json", json.dumps(the_film or film()))
    put(brand_dir / "sound.json", json.dumps(RECIPES))
    fake_library(root, the_film or film(), RECIPES)
    if script:
        put(root / f"docs/episodes/2026-12-09-{BRAND}-{EP}-performance.md", script_text())
    episode = var / "episodes" / f"{BRAND}-{EP}"
    episode.mkdir(parents=True)
    if recording:
        put(episode / "lines.json", json.dumps(lines or LINES))
        put(episode / "words.json", json.dumps(WORDS))
        put(episode / "cold.json", json.dumps(COLD))
        with wave.open(str(episode / "narration.wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(np.full(2000, 100, np.int16).tobytes())
    return root, var


def snapshot(*folders: Path) -> dict[str, bytes]:
    """Every file under the folders with its bytes, to prove nothing was written."""
    return {str(p): p.read_bytes() for f in folders for p in sorted(f.rglob("*")) if p.is_file()}
