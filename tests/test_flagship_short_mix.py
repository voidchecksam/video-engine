"""A Short's own mix: its cold line first, then its segment, with the segment's music and effects moved to match."""
import numpy as np

from clipnet.flagship.short_mix import short_inputs

PLAN = {"fps": 30, "seconds": 10.0,
        "lines": [{"start": 4.0, "end": 5.0, "text": "a"}, {"start": 8.0, "end": 9.0, "text": "b"}],
        "sfx": [{"at": 120, "cue": "pop", "gain": -6}, {"at": 300, "cue": "pop", "gain": -6}],
        "ambience": [{"name": "hum", "from": 0.0, "to": 10.0, "gain": -30}],
        "music": [{"track": "t1", "from": 0.0, "to": 6.0}, {"track": "t2", "from": 6.0, "to": 10.0}]}


def test_short_inputs_put_the_cold_line_first_and_shift_the_window():
    voice = np.arange(1000, dtype=np.float32)

    p, v = short_inputs(PLAN, voice, 100, np.ones(150, np.float32), "cold", a=3.5, b=6.0)

    assert p["seconds"] == 1.5 + 0.25 + 2.5
    assert p["lines"][0] == {"start": 0.0, "end": 1.5, "text": "cold"}
    assert p["lines"][1]["start"] == 4.0 + 1.75 - 3.5 and len(p["lines"]) == 2
    assert p["music"] == [{"track": "t1", "from": 0.0, "to": 4.25}]
    assert [e["at"] for e in p["sfx"]] == [round((4.0 + 1.75 - 3.5) * 30)]
    assert len(v) == 150 + 25 + 250 and v[175] == voice[350]


def test_short_inputs_keep_ambience_running_under_the_whole_short():
    p, _ = short_inputs(PLAN, np.zeros(1000, np.float32), 100, np.ones(150, np.float32), "cold", a=3.5, b=6.0)

    assert p["ambience"] == [{"name": "hum", "from": 0.0, "to": 4.25, "gain": -30}]
