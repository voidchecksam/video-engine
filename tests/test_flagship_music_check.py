"""A film with no music fails the plan check, long before the mix refuses its silent bed."""
from clipnet.flagship.music_check import missing_music, music_artists
from clipnet.flagship.planner_check import music_problems


def test_a_film_with_no_music_is_a_problem():
    assert any("no music" in p for p in music_problems({"scenes": [{"id": "open"}]}))
    assert any("no music" in p for p in music_problems({"scenes": [{"id": "open"}], "music": []}))


def test_a_film_with_a_track_is_not():
    assert music_problems({"music": [{"track": "bleu", "from": "open", "to": "end"}]}) == []


def test_something_that_is_not_a_film_is_left_to_the_other_checks():
    assert music_problems(None) == []


def film_with(*tracks: str) -> dict:
    return {"music": [{"track": t, "from": "open", "to": "end"} for t in tracks]}


def test_artists_are_read_from_the_licence_files(tmp_path) -> None:
    (tmp_path / "freepd").mkdir()
    (tmp_path / "freepd" / "pond.txt").write_text("Title:        Pond\nArtist:       Rafael Krux\n", encoding="utf-8")
    assert music_artists(tmp_path) == {"pond": "Rafael Krux"}


def test_a_track_the_library_does_not_hold_is_refused_before_the_render() -> None:
    out = missing_music(film_with("bleu", "stunted-adventure", "stunted-adventure"), {"bleu"}, {"bleu": "Komiku"})
    assert len(out) == 1 and "stunted-adventure" in out[0] and "no file" in out[0]


def test_a_track_without_a_licence_sheet_is_refused() -> None:
    out = missing_music(film_with("bleu", "mystery"), {"bleu", "mystery"}, {"bleu": "Komiku"})
    assert len(out) == 1 and "mystery" in out[0] and "licence" in out[0]
    assert missing_music(film_with("bleu"), {"bleu"}, {"bleu": "Komiku"}) == [] and missing_music(None, set(), {}) == []
