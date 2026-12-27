"""The footage manifest: every clip a film plays is listed, credited the one allowed way, and never a streamer
or commentary clip (one small "Gameplay: <channel>" line on third-party gameplay)."""

import json
from pathlib import Path

import pytest

from clipnet.flagship.footage import KINDS, MANIFEST, credit_lines, footage_problems, read_manifest

GOOD = {"kind": "gameplay", "channel": "Some Player", "title": "A swamp", "url": "https://example.invalid/v",
        "commentary": False}


def public_with(base: Path, *rels: str) -> Path:
    public = base / "public"
    for rel in rels:
        (public / rel).parent.mkdir(parents=True, exist_ok=True)
        (public / rel).write_bytes(b"\0")
    return public


def film_with(clip: dict, sid: str = "a") -> dict:
    return {"scenes": [{"id": sid, "type": "reel", "props": {"shots": [{"clip": clip}]}}]}


def test_the_names():
    assert MANIFEST == "footage.json" and KINDS == ("gameplay", "trailer", "own")


@pytest.mark.parametrize("entry,clip,needle", [
    ({"kind": "gameplay", "channel": "Some Player", "title": "t", "url": "u", "commentary": False},
     {"src": "footage/x/a.mp4", "from": 0, "until": 9}, "needs the credit 'Some Player'"),
    ({"kind": "gameplay", "channel": "Some Player", "title": "t", "url": "u", "commentary": False},
     {"src": "footage/x/a.mp4", "from": 0, "until": 9, "credit": "Another"}, "credit 'Another'"),
    ({"kind": "gameplay", "channel": "Some Player", "title": "t", "url": "u", "commentary": True},
     {"src": "footage/x/a.mp4", "from": 0, "until": 9, "credit": "Some Player"}, "no commentary"),
    ({"kind": "gameplay", "channel": "Some Player", "title": "t", "url": "u"},
     {"src": "footage/x/a.mp4", "from": 0, "until": 9, "credit": "Some Player"}, "no commentary"),
    ({"kind": "gameplay", "channel": "Some Player", "title": "t", "url": "u", "commentary": False, "watermark": True},
     {"src": "footage/x/a.mp4", "from": 0, "until": 9, "credit": "Some Player"}, "needs 'fit'"),
    ({"kind": "trailer", "title": "t", "url": "u"},
     {"src": "footage/x/a.mp4", "from": 0, "until": 9, "credit": "Studio"}, "carries no credit"),
    ({"kind": "streamer", "title": "t", "url": "u"},
     {"src": "footage/x/a.mp4", "from": 0, "until": 9}, "kind 'streamer'"),
    ({"kind": "gameplay", "title": "t", "url": "u", "commentary": False},
     {"src": "footage/x/a.mp4", "from": 0, "until": 9}, "needs the channel"),
    ({"kind": "trailer", "title": "", "url": "u"},
     {"src": "footage/x/a.mp4", "from": 0, "until": 9}, "title"),
    ({"kind": "trailer", "title": "t", "url": "u"},
     {"src": "footage/x/a.mp4", "from": 9, "until": 3}, "'until' after its 'from'"),
])
def test_gameplay_clip_rules(tmp_path, entry, clip, needle):
    public = public_with(tmp_path, "footage/x/a.mp4")
    probs = footage_problems(film_with(clip), {"footage/x/a.mp4": entry}, public)
    assert any(needle in p for p in probs), probs
    assert all("scene 'a'" in p and "footage/x/a.mp4" in p for p in probs)


def test_the_streamer_sentence(tmp_path):
    probs = footage_problems(film_with({"src": "footage/x/a.mp4"}), {"footage/x/a.mp4": {"kind": "streamer"}},
                             public_with(tmp_path, "footage/x/a.mp4"))
    assert any("kind 'streamer' is not one of gameplay, trailer, own: no streamer or commentary clips" in p
               for p in probs)


def test_a_watermarked_clip_shown_whole_passes(tmp_path):
    public = public_with(tmp_path, "footage/x/a.mp4")
    clip = {"src": "footage/x/a.mp4", "from": 0, "until": 9, "credit": "Some Player", "fit": True}
    assert footage_problems(film_with(clip), {"footage/x/a.mp4": {**GOOD, "watermark": True}}, public) == []


def test_own_capture_and_trailers_need_no_credit(tmp_path):
    public = public_with(tmp_path, "footage/x/a.mp4", "footage/x/b.mp4")
    film = {"scenes": [{"id": "a", "props": {"clip": {"src": "footage/x/a.mp4"}}},
                       {"id": "b", "props": {"clip": {"src": "footage/x/b.mp4", "from": 2}}}]}
    manifest = {"footage/x/a.mp4": {"kind": "own", "title": "Our capture"},
                "footage/x/b.mp4": {"kind": "trailer", "title": "Reveal", "url": "https://example.invalid/t"}}
    assert footage_problems(film, manifest, public) == []


def test_a_clip_missing_from_the_manifest_or_the_disk_is_named(tmp_path):
    probs = footage_problems(film_with({"src": "footage/x/b.mp4", "from": 0, "until": 3}), {}, tmp_path)
    assert any("not in footage.json" in p for p in probs) and any("no file" in p for p in probs)


def test_clips_without_a_manifest_are_all_named(tmp_path):
    probs = footage_problems(film_with({"src": "footage/x/b.mp4"}), None, public_with(tmp_path, "footage/x/b.mp4"))
    assert probs == ["scene 'a': clip 'footage/x/b.mp4' is not in footage.json (the film has none)"]


def test_clean_footage_and_its_description_lines(tmp_path):
    public = public_with(tmp_path, "footage/x/a.mp4")
    clip = {"src": "footage/x/a.mp4", "from": 1, "until": 9, "credit": "Some Player"}
    assert footage_problems(film_with(clip), {"footage/x/a.mp4": GOOD}, public) == []
    assert credit_lines({"footage/x/a.mp4": GOOD}) == [
        'Gameplay (no commentary): Some Player, "A swamp", https://example.invalid/v']


def test_credit_lines_cover_trailers_once_each_and_skip_own_capture():
    manifest = {"footage/x/a.mp4": GOOD, "footage/x/a2.mp4": GOOD,
                "footage/x/t.mp4": {"kind": "trailer", "title": "Reveal", "url": "https://example.invalid/t"},
                "footage/x/o.mp4": {"kind": "own", "title": "Ours"}}
    assert credit_lines(manifest) == ['Gameplay (no commentary): Some Player, "A swamp", https://example.invalid/v',
                                      'Official trailer: "Reveal", https://example.invalid/t']


def test_a_film_without_clips_needs_no_manifest(tmp_path):
    assert footage_problems({"scenes": [{"id": "a", "props": {"x": 1}}]}, None, tmp_path) == []
    other = {"scenes": [{"id": "a", "props": {"img": {"src": "maps/x.png"}}}]}
    assert footage_problems(other, None, tmp_path) == []


def test_read_manifest(tmp_path):
    assert read_manifest(tmp_path) == (None, None)
    (tmp_path / MANIFEST).write_text(json.dumps({"footage/x/a.mp4": GOOD}), encoding="utf-8")
    assert read_manifest(tmp_path) == ({"footage/x/a.mp4": GOOD}, None)
    (tmp_path / MANIFEST).write_text("{nope", encoding="utf-8")
    manifest, why = read_manifest(tmp_path)
    assert manifest is None and "footage.json" in why
    (tmp_path / MANIFEST).write_text('{"footage/x/a.mp4": 3}', encoding="utf-8")
    manifest, why = read_manifest(tmp_path)
    assert manifest is None and "footage.json" in why
