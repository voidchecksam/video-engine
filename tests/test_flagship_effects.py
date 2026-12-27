"""Effects are thinned before the mix: one sound per gesture, about thirty a minute, quieter under words."""
import numpy as np
import pytest

from clipnet.flagship.effects import BESIDE_VOICE_DB, PER_10S, UNDER_VOICE_DB, UNDER_WORDS_DB, seat, thin

FPS = 30
LINES = [{"start": 0.0, "end": 8.0}, {"start": 12.0, "end": 60.0}]


def ev(sec: float, cue: str = "click", gain: float = -13.0) -> dict:
    return {"at": round(sec * FPS), "cue": cue, "gain": gain}


def test_effects_flap_roll_becomes_one_short_flutter() -> None:
    roll = [ev(9 + i * 0.055) for i in range(25)]
    out = thin(roll, LINES, FPS)
    assert 1 <= len(out) <= 3
    assert out[0]["at"] == roll[0]["at"]
    assert [e["gain"] for e in out] == sorted((e["gain"] for e in out), reverse=True)


def test_effects_dense_track_never_passes_the_cap_in_any_ten_seconds() -> None:
    track = [ev(i * 0.13, ("tick", "click", "swipe", "pop")[i % 4]) for i in range(450)]
    out = thin(track, LINES, FPS)
    starts = sorted({e["gesture"] for e in out})
    for s in starts:
        assert sum(s <= t < s + 10 * FPS for t in starts) <= PER_10S


def test_effects_the_hit_wins_over_the_tick_beside_it() -> None:
    out = thin([ev(9.0, "tick", -19), ev(9.3, "impact", -12), ev(9.6, "tick", -19)], LINES, FPS)
    assert [e["cue"] for e in out] == ["impact"]


def test_effects_are_quieter_under_words_and_untouched_in_a_pause() -> None:
    under, pause = thin([ev(4.0, "impact", -12), ev(10.0, "impact", -12)], LINES, FPS)
    assert under["gain"] == -12 + UNDER_WORDS_DB
    assert pause["gain"] == -12


def test_effects_thin_leaves_its_input_alone_and_takes_an_empty_track() -> None:
    track = [ev(4.0), ev(4.1)]
    before = [dict(e) for e in track]
    thin(track, LINES, FPS)
    assert track == before
    assert thin([], LINES, FPS) == []


def test_effects_peak_lands_on_its_event_with_the_channels_own_sound(tmp_path, monkeypatch) -> None:
    import sys
    from pathlib import Path

    import numpy as np

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/flagship"))
    import mix_episode as m

    for folder in ("sfx/click", "sfx/kits/willow/click"):
        (tmp_path / folder).mkdir(parents=True)
        (tmp_path / folder / "1.wav").write_bytes(b"")
    clip = np.zeros((1000, 2), np.float32)
    clip[400] = 1.0
    played: list[Path] = []
    monkeypatch.setattr(m, "LIB", tmp_path)
    monkeypatch.setattr(m, "pcm", lambda p, channels=2: (played.append(p), clip.copy())[1])
    lay = m.sfx_layer({"fps": FPS, "lines": [], "sfx": [ev(1.0, "click", 0)]}, 2 * m.SR, "willow")
    assert int(np.abs(lay[:, 0]).argmax()) == m.SR
    assert played[0].parent == tmp_path / "sfx/kits/willow/click"


def test_effects_layer_reads_each_sound_file_once(tmp_path, monkeypatch) -> None:
    import sys
    from pathlib import Path

    import numpy as np

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools/flagship"))
    import mix_episode as m

    (tmp_path / "sfx/pop").mkdir(parents=True)
    (tmp_path / "sfx/pop/1.wav").write_bytes(b"")
    reads: list[Path] = []
    monkeypatch.setattr(m, "LIB", tmp_path)
    monkeypatch.setattr(m, "pcm", lambda p, channels=2: (reads.append(p), np.ones((10, 2), np.float32))[1])
    m.sfx_layer({"fps": FPS, "lines": [], "sfx": [ev(t, "pop") for t in (1.0, 5.0, 9.0)]}, 12 * m.SR)
    assert len(reads) == 1


def _voice(sr: int, peak: float = 0.1) -> np.ndarray:
    """A steady voice over LINES, silent between the lines."""
    v = np.zeros(60 * sr, np.float32)
    for x in LINES:
        v[int(x["start"] * sr):int(x["end"] * sr)] = peak
    return v


def test_effects_a_hit_under_words_never_reaches_the_voice() -> None:
    out = seat([{**ev(4.0, "impact", -15.0), "gesture": 120}], LINES, FPS, _voice(1000), 1000)
    assert out[0]["gain"] == pytest.approx(-20.0 - UNDER_VOICE_DB)


def test_effects_a_hit_between_lines_is_held_under_the_voice_too() -> None:
    out = seat([{**ev(10.0, "impact", -11.0), "gesture": 300}], LINES, FPS, _voice(1000), 1000)
    assert out[0]["gain"] == pytest.approx(-20.0 - BESIDE_VOICE_DB)


def test_effects_a_soft_effect_is_left_alone_and_a_run_keeps_its_steps() -> None:
    soft = [{**ev(4.0, "tick", -40.0), "gesture": 120}]
    assert seat(soft, LINES, FPS, _voice(1000), 1000) == soft
    run = [{**ev(4.0, "impact", -15.0), "gesture": 120}, {**ev(4.1, "impact", -19.0), "gesture": 120}]
    a, b = seat(run, LINES, FPS, _voice(1000), 1000)
    assert a["gain"] - b["gain"] == pytest.approx(4.0)


def test_effects_without_a_voice_nothing_is_changed() -> None:
    hit = [{**ev(4.0, "impact", -15.0), "gesture": 120}]
    assert seat(hit, [], FPS, np.zeros(1000, np.float32), 1000) == hit


def test_a_pause_does_not_make_an_effect_louder() -> None:
    """A slam, two bells and a knock in the pauses are annoying at full level and fine 11 dB under."""
    hit = [{**ev(4.0, "impact", -11.0), "gesture": 120}, {**ev(10.0, "impact", -11.0), "gesture": 300}]
    under, beside = seat(hit, LINES, FPS, _voice(1000), 1000)
    assert beside["gain"] <= under["gain"] + 1e-6 and under["gain"] <= -31.0 + 1e-6
