"""The channels' voices on disk, `<data folder>/voices/<brand>/`.

Chatterbox Turbo has no energy setting; it copies the delivery of the clip it is given. So a voice is up to four clips of one
person: `reference.wav` (normal), `reference-calm.wav`, `reference-fired.wav` and, for sarcastic lines, `reference-wry.wav`.
A clip that is missing falls back to the normal one.

`settings.json` beside the clips is optional:
    {"say": {"Nguyen": "Nwin"}, "steady": 2.6, "temperature": 0.65}
`say` holds names every script of the channel says the same way. `steady` records the voice evenly instead of lively: the
number is how far a take may move in pitch, in semitones, before it counts against it. `temperature` goes with it.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

MODEL = "chatterbox-turbo"


def clip_path(reference: Path, clip: str) -> Path:
    """The clip of a voice for one kind of line: calm, normal, fired or wry."""
    if clip == "normal":
        return reference
    beside = reference.with_name(f"{reference.stem}-{clip}{reference.suffix}")
    return beside if beside.is_file() else reference


def settings(reference: Path) -> dict[str, Any]:
    """The channel's `settings.json`, empty when there is none."""
    file = reference.parent / "settings.json"
    if not file.is_file():
        return {}
    data = json.loads(file.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def reference_for(var: Path, brand: str) -> Path:
    """The voice this channel's films are recorded in."""
    return var / "voices" / brand / "reference.wav"
