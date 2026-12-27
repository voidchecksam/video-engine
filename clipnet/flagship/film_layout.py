"""Layout check for map sheets (`sheet` scenes with a view, camera keys and layers): pieces that overlap, land outside the frame, fall outside a Short's window, or
sit behind the host. It estimates each piece's box from its text and size, follows the camera keys, and reports in
words. An estimate, not a render: every finding still wants one look at a still, but a film with no findings has
passed the checks that cost the most rounds by eye (the first film built this way took about ten).

Sheet geometry (see the brand's scenes/README.md): the sheet is 3200 x 2000, the wide frame shows
`centre +- 960/zoom` by `centre +- 540/zoom` with a blurred band at the top and bottom, and a Short shows
`centre +- 540/tallZoom` wide through its map window.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

FPS = 30
SHEET_W, SHEET_H = 3200, 2000
TURN_LEAD = {"slide": 0.7, "fade": 0.4, "cut": 0.2}
TAIL_S = 3.6
CUE = re.compile(r"^L(\d+)(e?)(?:([+-])(\d+(?:\.\d+)?))?$")
SHORT_BEAT = re.compile(r"^s\d+$")
BOXED = ("note", "slip", "ransom", "cutout", "card", "label")
FACE_W = {"engraved": 0.74, "italic": 0.46, "copperplate": 0.4}
CARD_FACE_W = {"script": 0.36, "italic": 0.44, "caps": 0.74}
FIGURE_W = {"penknife": 2.3, "chest": 1.15}                 # width over height; a person is about 0.5
HALF_W, HALF_H = 960, 540                                    # the wide frame, in screen pixels
SHARP_TOP, SHARP_BOTTOM, SIDE_MARGIN = 184, 173, 20          # the blurred bands and the side margin, screen pixels
TALL_HALF_W, TALL_SAFE_W = 540, 525                          # a Short's window and the part a piece must stay in
TALL_HALF_H, TALL_SAFE_H = 530, 380
HOST_SIZE, HOST_HALF_W, HOST_TALL_PULL = 430, 85, 0.54       # the host: height, half width, pull to the middle
STEP_S = 0.25
MIN_OVERLAP = 14
Box = tuple[float, float, float, float]


@dataclass(frozen=True)
class Piece:
    name: str
    box: Box
    at: float
    until: float
    layer: dict[str, Any]

    @property
    def placed_on_a_word(self) -> bool:
        return isinstance(self.layer["at"], str) and self.layer.get("alpha") is None


def cue_seconds(cue: Any, lines: list[dict], scene_start: float) -> float:
    """A cue as seconds of narration: a frame count from the scene's start, or `L12`, `L12e`, `L12+0.5`."""
    if isinstance(cue, (int, float)):
        return scene_start + cue / FPS
    m = CUE.match(cue)
    if not m:
        raise ValueError(f"not a cue: {cue!r}")
    row = lines[int(m[1])]
    shift = float(m[4]) * (1 if m[3] == "+" else -1) if m[3] else 0.0
    return float(row["end"] if m[2] else row["start"]) + shift


def project(view: dict, lon: float, lat: float) -> tuple[float, float]:
    """Longitude and latitude to sheet pixels, the way the map component fits a view onto the sheet."""
    cos = math.cos(math.radians((view["N"] + view["S"]) / 2))
    k = min(SHEET_W / ((view["E"] - view["W"]) * cos), SHEET_H / (view["N"] - view["S"]))
    ox, oy = (SHEET_W - (view["E"] - view["W"]) * cos * k) / 2, (SHEET_H - (view["N"] - view["S"]) * k) / 2
    return ox + (lon - view["W"]) * cos * k, oy + (view["N"] - lat) * k


def sheet_px(view: dict, pos: dict) -> tuple[float, float]:
    if "ll" in pos:
        x, y = project(view, *pos["ll"])
        return x + pos.get("dx", 0), y + pos.get("dy", 0)
    return pos["x"], pos["y"]


def _card_height(layer: dict) -> float:
    height = 90.0
    for text, face, size in layer["lines"]:
        per = CARD_FACE_W.get(face, 0)
        rows = max(1, math.ceil(len(text) * size * per / (layer["w"] - 120))) if per else 0
        height += size * 1.35 * rows if per else size
    return height


def piece_box(view: dict, layer: dict) -> Box | None:
    """Left, top, right, bottom of a piece on the sheet, estimated from its text. None for kinds with no box."""
    kind = layer["kind"]
    if kind not in BOXED:
        return None
    x, y = sheet_px(view, layer["pos"])
    if kind == "note":
        w = 0.42 * layer["size"] * len(layer["text"])
        return x - w / 2, y, x + w / 2, y + layer["size"]
    if kind == "cutout":
        h = layer["height"]
        w = h * FIGURE_W.get(layer["figure"], 0.5)
        return x - w / 2, y - h, x + w / 2, y
    if kind == "card":
        return x - layer["w"] / 2, y, x + layer["w"] / 2, y + _card_height(layer)
    if kind == "slip":
        rows, size = layer["text"].split("\n"), layer.get("size", 40)
        w, h = max(len(r) for r in rows) * size * 0.72 + 1.4 * size, len(rows) * 1.25 * size + 0.7 * size
    elif kind == "ransom":                                   # measured on rendered Shorts: 1.1 x the size a letter
        w = sum(0.5 if ch == " " else 1.1 for ch in layer["text"]) * layer["size"]
        h = 1.3 * layer["size"]
    else:
        w, h = len(layer["text"]) * layer["size"] * FACE_W[layer["face"]], layer["size"] * 1.1
        if abs(layer.get("rotate", 0)) > 45:
            w, h = h, w
    return x - w / 2, y - h / 2, x + w / 2, y + h / 2


def camera_at(keys: list[tuple[float, float, float, float]], t: float) -> tuple[float, float, float]:
    """Centre x, centre y and zoom at `t`, eased between keys the way the scene eases them."""
    if t <= keys[0][0]:
        return keys[0][1:]
    for a, b in pairwise(keys):
        if t <= b[0]:
            u = (t - a[0]) / (b[0] - a[0]) if b[0] > a[0] else 1.0
            u = u * u * (3 - 2 * u)
            return tuple(a[i] + (b[i] - a[i]) * u for i in (1, 2, 3))
    return keys[-1][1:]


def scene_spans(film: dict, lines: list[dict]) -> list[tuple[float, float]]:
    scenes = film["scenes"]
    starts = [0.0 if i == 0 else float(lines[s["line"]]["start"]) - TURN_LEAD[s["turn"]] for i, s in enumerate(scenes)]
    return list(zip(starts, starts[1:] + [float(lines[-1]["end"]) + TAIL_S]))


def scenes_in_shorts(film: dict, lines: list[dict]) -> set[str]:
    """The ids of the scenes a Short replays: those holding a line whose beat is a Short section (`s1`, `s2`)."""
    scenes = film["scenes"]
    bounds = [s["line"] for s in scenes[1:]] + [len(lines)]
    return {
        s["id"] for s, end in zip(scenes, bounds)
        if any(SHORT_BEAT.match(str(row.get("beat", ""))) for row in lines[s["line"]:end])
    }


def _name(scene_id: str, layer: dict) -> str:
    text = layer.get("text") or layer.get("figure") or layer["lines"][0][0]
    return f"{scene_id}: {layer['kind']} '{text[:26]}'"


def _pieces(scene: dict, lines: list[dict], t0: float, t1: float) -> list[Piece]:
    view, out = scene["props"]["view"], []
    for layer in scene["props"]["layers"]:
        box = piece_box(view, layer)
        if box is None:
            continue
        at = cue_seconds(layer["at"], lines, t0)
        until = min(cue_seconds(layer["until"], lines, t0), t1) if "until" in layer else t1
        out.append(Piece(_name(scene["id"], layer), box, at, until, layer))
    return out


def _held(start: float, stop: float, bad_at) -> float | None:
    """The time at which `bad_at(t)` has been true for its whole required run, sampling every STEP_S; else None."""
    run, t = 0.0, start
    while t < stop:
        need = bad_at(t)
        run = run + STEP_S if need else 0.0
        if need and run >= need:
            return t
        t += STEP_S
    return None


def _frame_problems(piece: Piece, keys: list, scene_end: float) -> list[str]:
    out, b = [], piece.box
    if piece.at >= scene_end - 0.3:
        out.append(f"{piece.name} lands at {piece.at:.1f} s, after the scene has gone ({scene_end:.1f})")
    t = min(piece.at + 0.9, piece.until - 0.2)
    cx, cy, z = camera_at(keys, t)
    left, right = cx - (HALF_W - SIDE_MARGIN) / z, cx + (HALF_W - SIDE_MARGIN) / z
    top, bottom = cy - (HALF_H - SHARP_TOP) / z, cy + (HALF_H - SHARP_BOTTOM) / z
    if piece.placed_on_a_word and (b[0] < left or b[2] > right or b[1] < top - 12 or b[3] > bottom + 12):
        frame = [round(v) for v in (left, top, right, bottom)]
        out.append(f"{piece.name} lands outside the sharp frame at {t:.1f} s: box {[round(v) for v in b]}, frame {frame}")

    def cut(tt: float) -> float:
        cx, cy, z = camera_at(keys, tt)
        left, right = cx - HALF_W / z, cx + HALF_W / z
        partly = b[2] > left + 8 and b[0] < right - 8 and (b[0] < left - 8 or b[2] > right + 8)
        return 1.5 if partly and b[3] > cy - HALF_H / z and b[1] < cy + HALF_H / z else 0.0

    when = _held(piece.at + 0.5, piece.until - 0.3, cut)
    if when is not None:
        out.append(f"{piece.name} is cut by the side of the frame for 1.5 s up to {when:.1f} s")
    return out


def _short_problem(piece: Piece, tall: list) -> str | None:
    b, seen = piece.box, {}

    def outside(tt: float) -> float:
        cx, cy, z = camera_at(tall, tt)
        window = (cx - TALL_SAFE_W / z, cy - TALL_SAFE_H / z, cx + TALL_SAFE_W / z, cy + TALL_SAFE_H / z)
        seen["window"] = window
        out = b[0] < window[0] or b[2] > window[2] or b[1] < window[1] or b[3] > window[3]
        gone = (b[2] < cx - TALL_HALF_W / z or b[0] > cx + TALL_HALF_W / z
                or b[3] < cy - TALL_HALF_H / z or b[1] > cy + TALL_HALF_H / z)
        return 1.25 if out and not gone else 0.0

    when = _held(piece.at + 0.5, min(piece.until - 0.3, piece.at + 6.0), outside)
    if when is None:
        return None
    return (f"{piece.name} in the Short: outside the window for 1.25 s up to {when:.1f} s: "
            f"box {[round(v) for v in b]}, window {[round(v) for v in seen['window']]}")


def _overlaps(a: Box, b: Box) -> tuple[float, float]:
    return min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])


def _piece_overlaps(pieces: list[Piece]) -> list[str]:
    out = []
    for i, a in enumerate(pieces):
        for b in pieces[i + 1:]:
            if min(a.until, b.until) - max(a.at, b.at) < 0.4:
                continue
            names_it = {a.layer["kind"], b.layer["kind"]} == {"cutout", "slip"}
            if names_it and abs((a.box[0] + a.box[2]) - (b.box[0] + b.box[2])) < 80:
                continue                                     # a figure and the slip that names it
            ox, oy = _overlaps(a.box, b.box)
            if ox > MIN_OVERLAP and oy > MIN_OVERLAP:
                out.append(f"{a.name} overlaps {b.name.split(': ', 1)[1]} by {ox:.0f} x {oy:.0f} px")
    return out


def host_box(host: dict, cam: tuple[float, float, float], tall: bool) -> Box:
    """The host's box on the sheet. He stands in screen pixels, so the camera decides what he covers."""
    cx, cy, z = cam
    x = HALF_W + (host["x"] - HALF_W) * HOST_TALL_PULL if tall else host["x"]
    size = host.get("size", HOST_SIZE)
    to_x, to_y = (lambda px: cx + (px - HALF_W) / z), (lambda py: cy + (py - HALF_H) / z)
    return to_x(x - HOST_HALF_W), to_y(host["y"] - size), to_x(x + HOST_HALF_W), to_y(host["y"])


def _covered(piece: Piece, host: dict, keys: list, tall: bool, t: float) -> float:
    if not piece.at <= t <= piece.until:
        return 0.0
    ox, oy = _overlaps(piece.box, host_box(host, camera_at(keys, t), tall))
    return 0.5 if ox > MIN_OVERLAP and oy > MIN_OVERLAP else 0.0


def _host_problems(scene: dict, pieces: list[Piece], cams: dict[str, list], lines: list[dict], t0: float) -> list[str]:
    host = scene["props"].get("host")
    if not host:
        return []
    start, stop, out = cue_seconds(host["at"], lines, t0) + 0.4, cue_seconds(host["until"], lines, t0) - 0.4, []
    for where, keys in cams.items():
        for piece in pieces:
            when = _held(start, stop, lambda tt, p=piece, k=keys, tall=where == "Short": _covered(p, host, k, tall, tt))
            if when is not None:
                out.append(f"{piece.name} is behind the host in the {where} for 0.5 s up to {when:.1f} s")
    return out


def _camera_keys(scene: dict, lines: list[dict], t0: float, zoom_key: str) -> list[tuple[float, float, float, float]]:
    view = scene["props"]["view"]
    return [(cue_seconds(k["at"], lines, t0), *sheet_px(view, k["pos"]), k.get(zoom_key, k["zoom"]))
            for k in scene["props"]["cam"]]


def is_map_sheet(scene: dict) -> bool:
    """A `sheet` scene laid out on a map: it has a view, camera keys and layers. Other brands use the name `sheet`
    for scenes with other props, and those are not this check's business."""
    props = scene.get("props") or {}
    return scene.get("type") == "sheet" and all(key in props for key in ("view", "cam", "layers"))


def layout_problems(film: dict, lines: list[dict]) -> list[str]:
    """Every layout finding in the film's map sheets, as sentences. An empty list means none was found."""
    problems, in_shorts = [], scenes_in_shorts(film, lines)
    for scene, (t0, t1) in zip(film["scenes"], scene_spans(film, lines)):
        if not is_map_sheet(scene):
            continue
        wide = _camera_keys(scene, lines, t0, "zoom")
        problems += [f"{scene['id']}: camera keys not rising at {b[0]:.1f} s" for a, b in pairwise(wide) if b[0] <= a[0]]
        pieces = _pieces(scene, lines, t0, t1)
        cams = {"film": wide}
        for piece in pieces:
            problems += _frame_problems(piece, wide, t1)
        if scene["id"] in in_shorts:
            cams["Short"] = _camera_keys(scene, lines, t0, "tallZoom")
            problems += [p for p in (_short_problem(x, cams["Short"]) for x in pieces if x.placed_on_a_word) if p]
        problems += _piece_overlaps(pieces)
        problems += _host_problems(scene, pieces, cams, lines, t0)
    return problems
