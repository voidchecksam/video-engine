"""A picture that is covered before anyone can read it is a glitch, and the measured gates cannot see it."""
import pytest

from clipnet.flagship.flash_check import flash_problems


def scene(at: int, until: int = 216, end: int = 329) -> dict:
    return {"id": "board-easter", "start": 4550, "end": 4550 + end, "props": {"inserts": [{"until": until, "shot": {"at": at}}]}}


def test_kept_ep06_a_board_covered_a_second_after_it_starts_sliding_in() -> None:
    out = flash_problems({"scenes": [scene(30)]})
    assert len(out) == 1 and "board-easter" in out[0] and "30 frames" in out[0]


@pytest.mark.parametrize("at", [-14, 0, 3, 60])
def test_an_insert_from_the_start_or_after_a_readable_board_is_fine(at: int) -> None:
    assert flash_problems({"scenes": [scene(at)]}) == []


def test_the_board_after_and_between_inserts_counts_too() -> None:
    assert len(flash_problems({"scenes": [scene(0, until=310)]})) == 1
    two = scene(0, until=100)
    two["props"]["inserts"].append({"until": 329, "shot": {"at": 120}})
    assert len(flash_problems({"scenes": [two]})) == 1


def test_a_scene_too_short_to_see() -> None:
    assert len(flash_problems({"scenes": [{"id": "blip", "start": 10, "end": 20, "props": {}}]})) == 1
    assert flash_problems({"scenes": [{"id": "ok", "start": 10, "end": 47, "props": {}}]}) == []


def test_other_shapes_are_left_alone() -> None:
    assert flash_problems({"scenes": [{"id": "x", "start": 0, "end": 90, "props": {"inserts": ["a", {"shot": 3}]}}, {"id": "y", "start": 90, "end": 200}]}) == []
