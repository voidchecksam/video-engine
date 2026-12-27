import numpy as np
import pytest

from clipnet.flagship.mix import (
    MAX_GAP_DB, MIN_GAP_DB, MixError, band_rms_db, bed_envelope, check_balance, music_bed,
)

SR = 8000


def tone(freq, seconds, amp=0.2):
    t = np.arange(int(SR * seconds)) / SR
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


LINES = [
    {"start": 1.0, "end": 2.0, "mute": False},
    {"start": 3.0, "end": 4.0, "mute": True},
    {"start": 5.0, "end": 6.0, "mute": False},
]


def test_phone_band_ignores_bass_a_phone_cannot_play():
    assert band_rms_db(tone(60, 1), SR) < band_rms_db(tone(1000, 1), SR) - 30


def test_envelope_is_low_under_speech_and_higher_in_the_open():
    env = bed_envelope(LINES, int(8 * SR), SR, open_db=-6, under_db=-13)

    assert 20 * np.log10(env[int(1.6 * SR)]) == pytest.approx(-13, abs=0.5)
    assert env[int(7.5 * SR)] > env[int(1.6 * SR)]


def test_music_is_out_for_the_whole_punchline_and_comes_back_after():
    env = bed_envelope(LINES, int(8 * SR), SR, open_db=-6, under_db=-13)

    assert env[int(3.5 * SR)] < 0.002
    assert env[int(3.9 * SR)] < 0.002
    assert env[int(5.5 * SR)] > 0.1


def test_envelope_never_jumps_so_nothing_clicks():
    env = bed_envelope(LINES, int(8 * SR), SR, open_db=-6, under_db=-13)

    assert np.abs(np.diff(env)).max() < 0.01


def test_bed_lands_at_the_wanted_distance_below_the_voice_even_for_a_quiet_track():
    voice = np.concatenate([np.zeros(SR), tone(500, 1), np.zeros(SR), tone(500, 1), np.zeros(SR), tone(500, 1), np.zeros(2 * SR)]).astype(np.float32)
    quiet = np.repeat(tone(700, 10, amp=0.004)[:, None], 2, axis=1)
    segments = [{"from": 0.0, "to": 8.0, "audio": quiet}]

    bed = music_bed(segments, LINES, voice, SR, gap_db=12.0)

    gap = check_balance(voice, bed, LINES, SR)
    assert gap == pytest.approx(12.0, abs=1.0)


def test_inaudible_music_fails_the_gate():
    voice = np.concatenate([np.zeros(SR), tone(500, 5), np.zeros(2 * SR)]).astype(np.float32)
    bed = np.repeat(tone(700, 8, amp=0.2 * 10 ** (-(MAX_GAP_DB + 6) / 20))[:, None], 2, axis=1)

    with pytest.raises(MixError, match="inaudible"):
        check_balance(voice, bed, [{"start": 1.0, "end": 5.0, "mute": False}], SR)


def test_music_that_fights_the_voice_fails_the_gate():
    voice = np.concatenate([np.zeros(SR), tone(500, 5), np.zeros(2 * SR)]).astype(np.float32)
    bed = np.repeat(tone(700, 8, amp=0.2 * 10 ** (-(MIN_GAP_DB - 4) / 20))[:, None], 2, axis=1)

    with pytest.raises(MixError, match="too loud"):
        check_balance(voice, bed, [{"start": 1.0, "end": 5.0, "mute": False}], SR)


def test_bass_only_music_fails_because_a_phone_never_plays_it():
    voice = np.concatenate([np.zeros(SR), tone(500, 5), np.zeros(2 * SR)]).astype(np.float32)
    bed = np.repeat(tone(70, 8, amp=0.1)[:, None], 2, axis=1)

    with pytest.raises(MixError, match="inaudible"):
        check_balance(voice, bed, [{"start": 1.0, "end": 5.0, "mute": False}], SR)
