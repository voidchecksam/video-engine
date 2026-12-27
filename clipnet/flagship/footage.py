"""The footage manifest of a film: `films/<ep>/footage.json` beside `film.json` maps each clip's `src` to where it
came from. The rules: third-party gameplay has no commentary and carries one small "Gameplay: <channel>" line (the
clip's `credit`); trailers and your own capture carry none; another creator's watermark is never cropped out, so a
watermarked clip is shown whole (`fit`)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from clipnet.flagship.film import shown, walk_dicts
from clipnet.flagship.film_beat_check import is_num, scene_label

MANIFEST = "footage.json"
KINDS = ("gameplay", "trailer", "own")
PREFIX = "footage/"
BAD_MANIFEST = f"{MANIFEST} must map each clip's src to an object"


def read_manifest(film_dir: Path) -> tuple[dict | None, str | None]:
    """(manifest, None); (None, None) when the film has no footage.json; (None, why) when it cannot be used."""
    path = Path(film_dir) / MANIFEST
    if not path.is_file():
        return None, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, ValueError) as err:
        return None, f"{MANIFEST} cannot be read: {shown(err, 80)}"
    if not (isinstance(data, dict) and all(isinstance(v, dict) for v in data.values())):
        return None, BAD_MANIFEST
    return data, None


def _clips(film: Any) -> list[tuple[str, dict]]:
    """(scene label, clip) for every footage clip in the film's scene props, in film order."""
    scenes = film.get("scenes") if isinstance(film, dict) else None
    out: list[tuple[str, dict]] = []
    for i, sc in enumerate(scenes if isinstance(scenes, list) else []):
        if isinstance(sc, dict):
            out += [(scene_label(i, sc), d) for d in walk_dicts(sc.get("props"))
                    if isinstance(d.get("src"), str) and d["src"].startswith(PREFIX)]
    return out


def _text(entry: dict, key: str) -> bool:
    return isinstance(entry.get(key), str) and bool(entry[key])


def _gameplay_problems(pre: str, entry: dict, clip: dict) -> list[str]:
    if not _text(entry, "channel"):
        return [f"{pre} is third-party gameplay and needs the channel it came from in {MANIFEST}"]
    channel, out = entry["channel"], []
    if entry.get("commentary") is not False:
        out.append(f"{pre} must be marked commentary: false; only no commentary gameplay may be used")
    if "credit" not in clip:
        out.append(f"{pre} needs the credit '{shown(channel)}' (one small Gameplay line)")
    elif clip["credit"] != channel:
        out.append(f"{pre} has the credit '{shown(clip['credit'])}', but the footage is from '{shown(channel)}'")
    if entry.get("watermark") is True and not clip.get("fit"):
        out.append(f"{pre} is watermarked and needs 'fit', so the whole frame shows and the mark stays")
    return out


def _entry_problems(pre: str, entry: dict, clip: dict) -> list[str]:
    kind = entry.get("kind")
    if kind not in KINDS:
        return [f"{pre}: kind '{shown(kind)}' is not one of {', '.join(KINDS)}: no streamer or commentary clips"]
    out = [] if _text(entry, "title") else [f"{pre} needs a title in {MANIFEST}"]
    if kind != "own" and not _text(entry, "url"):
        out.append(f"{pre} needs the url it came from in {MANIFEST}")
    if kind == "gameplay":
        return out + _gameplay_problems(pre, entry, clip)
    if "credit" in clip:
        out.append(f"{pre} is {'a trailer' if kind == 'trailer' else 'our own capture'} and carries no credit: "
                   "only third-party gameplay does")
    return out


def _clip_problems(pre: str, clip: dict) -> list[str]:
    start, until = clip.get("from"), clip.get("until")
    if is_num(start) and is_num(until) and until <= start:
        return [f"{pre} needs its 'until' after its 'from'"]
    return []


def footage_problems(film: dict, manifest: dict | None, public: Path) -> list[str]:
    """Everything wrong with the film's footage clips against its manifest and the files under `public`."""
    out: list[str] = []
    for label, clip in _clips(film):
        src = clip["src"]
        pre = f"{label}: clip '{shown(src, 80)}'"
        out += _clip_problems(pre, clip)
        if not (Path(public) / src).is_file():
            out.append(f"{pre} has no file under video/public")
        if manifest is None:
            out.append(f"{pre} is not in {MANIFEST} (the film has none)")
        elif not isinstance(manifest.get(src), dict):
            out.append(f"{pre} is not in {MANIFEST}")
        else:
            out += _entry_problems(pre, manifest[src], clip)
    return out


def credit_lines(manifest: dict) -> list[str]:
    """The description's source lines, one per source: third-party gameplay and official trailers."""
    out: list[str] = []
    for entry in manifest.values():
        if not isinstance(entry, dict):
            continue
        title, url = entry.get("title", ""), entry.get("url", "")
        if entry.get("kind") == "gameplay":
            line = f'Gameplay (no commentary): {entry.get("channel", "")}, "{title}", {url}'
        elif entry.get("kind") == "trailer":
            line = f'Official trailer: "{title}", {url}'
        else:
            continue
        if line not in out:
            out.append(line)
    return out
