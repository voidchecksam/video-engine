"""The generic planner's pure code: build(), caption(), the TypeScript writers and the summary."""

import copy
import json
from collections.abc import Iterator
from typing import Any

import numpy as np
import pytest

from clipnet.flagship.episode import FPS, frames, shift
from clipnet.flagship.film import CUE, beats, cue_seconds, resolve, walk_dicts
from clipnet.flagship.planner import (
    LEAD,
    TAIL,
    Built,
    build,
    caption,
    film_ts,
    shorts_props,
    shorts_ts,
    summary,
)
from tests.film_helpers import RECIPES, mini, noisy_lines
from tests.plan_film_helpers import COLD, LINES, VOICE, WORDS, film, recorded

SR = 1000
FIRST_SOUND = {"note": "swipe", "stamp": "whoosh", "route": "tick"}


def made(the_film=None, lines=None, words=None, cold=None) -> Built:
    return build(the_film or film(), lines or LINES, WORDS if words is None else words,
                 COLD if cold is None else cold, RECIPES, VOICE, SR)


def test_plan_and_scene_data_share_every_cue() -> None:
    b = build(mini(), LINES, WORDS, COLD, RECIPES, VOICE, 48000)
    note = b.ts["scenes"][0]["props"]["notes"][0]["at"]  # frames from the scene start
    assert any(s["at"] == b.ts["scenes"][0]["start"] + note for s in b.plan["sfx"])


def test_holds_reach_the_plan_and_the_film() -> None:
    b = build(mini(), LINES, WORDS, COLD, RECIPES, VOICE, 48000)
    assert len(b.plan["holds"]) == 3
    first = b.plan["holds"][0]
    assert b.ts["holds"][0] == {"from": frames(first["from"]), "to": frames(first["to"])}
    assert first["to"] - first["from"] == pytest.approx(4.5)


def with_extra_beats() -> dict:
    the_film = film()
    the_film["scenes"][0]["props"]["notes"].append({"beat": "route", "at": "L4+0.05", "to": "L6+0.35"})
    extra = {"beat": "note", "at": "L31+0.15", "count": 3, "over": 0.25}
    the_film["scenes"][2]["props"]["notes"].append(extra)
    return the_film


def cue_pairs(original: Any, resolved: Any) -> Iterator[tuple[str, int]]:
    """(cue string, frame) for every cue in a props tree and its resolved copy."""
    if isinstance(original, dict):
        for k in original:
            yield from cue_pairs(original[k], resolved[k])
    elif isinstance(original, list):
        for a, b in zip(original, resolved, strict=True):
            yield from cue_pairs(a, b)
    elif isinstance(original, str) and CUE.match(original):
        yield original, resolved


def beat_frames(props) -> list[tuple[str, int]]:
    return [(d["beat"], d["at"]) for d in walk_dicts(props) if isinstance(d.get("beat"), str)]


def assert_picture_and_sound_share_cues(the_film: dict, raw: list[dict]) -> int:
    b = build(the_film, raw, WORDS, COLD, RECIPES, VOICE, SR)
    lines, checked = b.plan["lines"], 0
    for sc, out in zip(the_film["scenes"], b.ts["scenes"], strict=True):
        for cue, frame in cue_pairs(sc.get("props", {}), out.get("props", {})):
            assert out["start"] + frame == frames(cue_seconds(cue, lines)), cue
            checked += 1
        for (kind, at), (_, cue) in zip(beat_frames(out.get("props")), beats(sc.get("props")), strict=True):
            sounded = {s["at"] for s in b.plan["sfx"] if s["cue"] == FIRST_SOUND[kind]}
            assert out["start"] + at in sounded, (kind, cue)
    return checked


@pytest.mark.parametrize("seed", range(30))
def test_picture_and_sound_share_every_cue_on_irregular_lines(seed: int) -> None:
    raw = shift(noisy_lines(seed), -LEAD)
    assert assert_picture_and_sound_share_cues(with_extra_beats(), raw) == 6


@pytest.mark.parametrize("offset", [0.05, 0.15, 0.25, 0.35])
def test_picture_and_sound_share_cues_that_fall_on_half_frames(offset: float) -> None:
    assert assert_picture_and_sound_share_cues(with_extra_beats(), recorded(offset)) == 6


def test_a_half_frame_cue_is_not_moved_a_frame_by_the_scene_start() -> None:
    """Seed 119: L33+0.5 is 104.25 s, 3127.5 frames, which rounds to 3128. Rounding it relative to the scene
    (frame 2840) gives 3127, so the picture and the sound would be a frame apart."""
    raw = shift(noisy_lines(119), -LEAD)
    b = build(film(), raw, WORDS, COLD, RECIPES, VOICE, SR)
    scene = b.ts["scenes"][2]
    frame = scene["props"]["notes"][0]["at"]
    assert scene["start"] + frame == frames(cue_seconds("L33+0.5", b.plan["lines"])) == 3128
    assert any(s["at"] == 3128 for s in b.plan["sfx"] if s["cue"] == "whoosh")
    again = resolve(film()["scenes"][2]["props"], b.plan["lines"], scene["start"])
    assert scene["start"] + again["notes"][0]["at"] == 3128


def test_plan_has_todays_keys_and_every_span_in_seconds() -> None:
    b = made()
    assert list(b.plan) == ["fps", "seconds", "lines", "words", "sfx", "ambience", "music", "holds"]
    assert b.plan["fps"] == FPS and b.plan["seconds"] == pytest.approx(LINES[-1]["end"] + LEAD + TAIL)
    assert b.plan["lines"] == shift(LINES, LEAD)
    starts = {sc["id"]: sc["start"] / FPS for sc in b.ts["scenes"]}
    assert b.plan["ambience"] == [{"kind": "fire", "from": 0.0, "to": pytest.approx(starts["walk"], abs=0.02),
                                   "level": -44}]
    assert b.plan["music"][0]["track"] == "quiet-loop"
    assert [list(m) for m in b.plan["music"]] == [["track", "from", "to"]]
    assert b.plan["sfx"] == sorted(b.plan["sfx"], key=lambda s: s["at"])
    assert all(0 <= s["at"] < frames(b.plan["seconds"]) for s in b.plan["sfx"])


def test_a_span_may_end_at_the_end_of_the_film() -> None:
    the_film = film(music=[{"track": "x", "from": "close", "to": "end"}])
    b = made(the_film)
    close = b.ts["scenes"][2]["start"] / FPS
    expected = {"track": "x", "from": pytest.approx(close, abs=0.02), "to": b.plan["seconds"]}
    assert b.plan["music"] == [expected]


def test_sounds_after_the_end_are_cut() -> None:
    the_film = film()
    the_film["sounds"].append({"at": "L39e+3.7", "cue": "late", "gain": -9})
    the_film["sounds"].append({"at": "L39e+3.0", "cue": "ok", "gain": -9})
    cues = [s["cue"] for s in made(the_film).plan["sfx"]]
    assert "late" not in cues and "ok" in cues


def test_scene_objects_carry_type_props_and_component() -> None:
    scenes = made().ts["scenes"]
    assert [list(s)[:4] for s in scenes] == [["id", "start", "end", "enter"]] * 3
    assert scenes[1]["type"] == "setpiece" and scenes[1]["component"] == "HillWalk"
    assert "props" not in scenes[1]
    assert "component" not in scenes[0] and scenes[0]["type"] == "sheet"
    props = scenes[0]["props"]
    assert props["clip"] == {"from": 12.5} and props["notes"][0]["text"] == "L3 is not a cue here"
    assert scenes[0]["enter"] == "cut" and scenes[2]["enter"] == "slide"


def test_the_film_object_has_the_documented_keys() -> None:
    b = made()
    ts = b.ts
    assert list(ts) == ["durationInFrames", "lines", "scenes", "mouth", "holds"]
    assert ts["durationInFrames"] == frames(b.plan["seconds"]) and len(ts["mouth"]) == ts["durationInFrames"]
    assert ts["lines"][0] == [frames(0.6), frames(3.1)] and len(ts["lines"]) == 40
    assert set(ts["mouth"]) > {"0"} and ts["scenes"][-1]["end"] == ts["durationInFrames"]


def test_words_are_joined_captioned_and_cut_after_the_last_line() -> None:
    words = made().plan["words"]
    assert [w["w"] for w in words] == ["Here's", "Binger,", "14,000"]
    assert words[1]["s"] == pytest.approx(3.6) and words[2]["e"] == pytest.approx(7.2)


def test_cold_lines_get_the_same_caption_treatment() -> None:
    b = made()
    assert b.shorts[0]["words"][0]["w"] == "Binger."


def test_caption_merges_several_words_and_keeps_punctuation() -> None:
    words = [{"w": "He", "s": 0, "e": 1}, {"w": "wrote", "s": 1, "e": 2}, {"w": "out,", "s": 2, "e": 3},
             {"w": "and", "s": 3, "e": 4}]
    out = caption(words, [(["wrote", "out"], "wrote")])
    assert out == [words[0], {"w": "wrote,", "s": 1, "e": 3}, words[3]]
    assert caption(words, []) == words
    assert caption(words, [([], "x")]) == words  # an empty merge must not loop for ever


def test_shorts_follow_the_segments_with_their_hooks_and_teases() -> None:
    b = made()
    assert [s["id"] for s in b.shorts] == ["short-1", "short-2"]
    shifted = shift(LINES, LEAD)
    assert b.shorts[0]["tease"] == frames(cue_seconds("L13+3.0", shifted))
    assert b.shorts[0]["hook"] == "It starts on a hill."
    assert b.shorts[1]["accent"] == "A longer walk"
    assert b.segments == (("S1", 2, 15), ("S2", 20, 33))


def test_a_hook_for_a_segment_that_was_not_recorded_is_left_out() -> None:
    the_film = film()
    the_film["shorts"]["hooks"]["S3"] = ["Unused.", "never"]
    assert [s["segment"] for s in made(the_film).shorts] == ["S1", "S2"]


def test_shorts_props_use_the_ts_names_and_the_audio_path() -> None:
    props = shorts_props(made().shorts, "orbit", "ep05")
    assert list(props[0]) == ["id", "segment", "from", "to", "freeze", "tease", "coldFrames", "hook",
                              "accent", "audio", "words"]
    assert props[1]["audio"] == "episodes/orbit-ep05/short-2.m4a"
    assert props[0]["coldFrames"] == frames(4.25)


def test_the_typescript_writers_name_the_exports_from_the_episode() -> None:
    b = made()
    text = film_ts("ep-05", b.ts)
    assert text.startswith("// Generated by tools/flagship/plan_film.py")
    assert text.splitlines()[0].endswith("Do not hand-edit.")
    assert "import type {Film} from '../../../kit/film';" in text.splitlines()[1:3]
    assert "export const EP_05: Film = {" in text and text.endswith(";\n")
    assert json.loads(text.split(": Film = ", 1)[1].rstrip(";\n")) == b.ts
    shorts = shorts_ts("ep-05", shorts_props(b.shorts, "orbit", "ep-05"))
    assert "export interface ShortProps {" in shorts
    assert "export const EP_05_SHORTS: ShortProps[] = [" in shorts
    assert shorts.splitlines()[0].startswith("// Generated by tools/flagship/plan_film.py")


def test_typescript_keeps_non_ascii_text_as_it_is() -> None:
    text = film_ts("ep05", {"holds": [], "title": "Snail’s"})
    assert "Snail’s" in text


def test_the_summary_is_the_old_planners_printout() -> None:
    b = made()
    out = summary(b)
    assert out[0] == f"3 scenes, {len(b.plan['sfx'])} sfx, 3711 frames (123.7 s)"
    assert "  S1: lines 2-15, 41.5 s" in out and "  S2: lines 20-33, 41.5 s" in out
    assert any(x.startswith("  shorts: [") for x in out)
    assert out[-3].startswith("  open ") and out[-1].startswith("  close ")


def test_build_does_not_change_what_it_is_given() -> None:
    the_film, lines, words, cold = film(), copy.deepcopy(LINES), copy.deepcopy(WORDS), copy.deepcopy(COLD)
    before = copy.deepcopy((the_film, lines, words, cold))
    build(the_film, lines, words, cold, copy.deepcopy(RECIPES), VOICE, SR)
    assert (the_film, lines, words, cold) == before


def test_built_is_frozen() -> None:
    with pytest.raises(AttributeError):
        made().plan = {}  # type: ignore[misc]


def test_a_silent_voice_gives_a_shut_mouth() -> None:
    b = build(film(), LINES, WORDS, COLD, RECIPES, np.zeros(0, np.int16), SR)
    assert set(b.ts["mouth"]) == {"0"}


def test_a_decimal_in_a_cold_line_stays_together() -> None:
    cold = {**COLD, "S1": {**COLD["S1"], "words": [{"w": "About", "s": 0.0, "e": 0.3}, {"w": "2", "s": 0.3, "e": 0.5}, {"w": ".4", "s": 0.5, "e": 1.0}]}}
    assert [w["w"] for w in made(cold=cold).shorts[0]["words"][:2]] == ["About", "2.4"]


def test_the_summary_names_a_short_whose_opening_picture_ends_before_its_hook() -> None:
    from clipnet.flagship.planner import _early_cuts
    scenes = [{"id": "a", "start": 0, "end": 100}, {"id": "b", "start": 100, "end": 400}]
    assert _early_cuts([{"id": "short-1", "tease": 60, "cold_frames": 104}], scenes) == [
        "  look: short-1 opens on a picture that ends 64 frames before its hook does"]
    assert _early_cuts([{"id": "short-1", "tease": 100, "cold_frames": 104}], scenes) == []
