"""Estimate a script's running time from the narrator's last recording, before the voice step.

    script_time.py <brand> <ep> [--shape floor|spotlight] [--pace-from <brand>-<ep>]

Prints each section's words and seconds, the film total, and about how many words fit this narrator. The shape
comes from the film's film.json when it exists, else from the channel's newest film. The speaking rate comes from the newest
`var/episodes/<brand>-ep*/lines.json` other than this episode's own, or from `--pace-from`. With no earlier film the rate comes from
`var/voices/<brand>/pace/lines.json`, a minute or more of this voice reading anything.
Exit 0 fits, 1 a length is likely to fail its gate, 2 bad input.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from clipnet import settings
from clipnet.flagship.qa import SHAPES
from clipnet.flagship.runner import newest_script
from clipnet.flagship.script_time import estimate, film_limits, problems, short_limits, speaking_rate


def _recording(var: Path, brand: str, ep: str, named: str | None) -> Path:
    if named:
        return var / "episodes" / named / "lines.json"
    sample = var / "voices" / brand / "pace" / "lines.json"
    found = sorted(p for p in (var / "episodes").glob(f"{brand}-ep*/lines.json") if p.parent.name != f"{brand}-{ep}")
    if sample.exists() and not found:
        return sample
    if not found:
        raise ValueError(f"no earlier recording of {brand} under {var / 'episodes'}")
    return found[-1]


def _shape(brand: str, ep: str, asked: str | None) -> str:
    film = ROOT / "video/src/brands" / brand / "films" / ep / "film.json"
    if film.exists():
        declared = json.loads(film.read_text(encoding="utf-8")).get("shape")
        if asked and declared and asked != declared:
            raise ValueError(f"film.json says {declared}, --shape says {asked}")
        return declared or asked or "floor"
    return asked or _usual_shape(brand)


def _usual_shape(brand: str) -> str:
    """The shape of the channel's newest film: a script is written before its film.json."""
    for film in sorted((ROOT / "video/src/brands" / brand / "films").glob("ep*/film.json"), reverse=True):
        shape = json.loads(film.read_text(encoding="utf-8")).get("shape")
        if shape in SHAPES and shape != "shorts":
            return shape
    return "floor"


def length_problems(brand: str, ep: str, var: Path) -> list[str]:
    """Why a film's script would fail a length gate once recorded, at the speed of the voice it will have."""
    recorded = json.loads(_recording(var, brand, ep, None).read_text(encoding="utf-8"))
    wps = speaking_rate(recorded if isinstance(recorded, list) else recorded["lines"])
    return problems(estimate(newest_script(ROOT, brand, ep).read_text(encoding="utf-8"), wps), _shape(brand, ep, None))


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("brand")
    ap.add_argument("ep")
    ap.add_argument("--shape", choices=[s for s in SHAPES if s != "shorts"])
    ap.add_argument("--pace-from")
    args = ap.parse_args()
    var = settings.var_dir(ROOT)
    try:
        script = newest_script(ROOT, args.brand, args.ep)
        recording = _recording(var, args.brand, args.ep, args.pace_from)
        shape = _shape(args.brand, args.ep, args.shape)
        recorded = json.loads(recording.read_text(encoding="utf-8"))
        wps = speaking_rate(recorded if isinstance(recorded, list) else recorded["lines"])
        est = estimate(script.read_text(encoding="utf-8"), wps)
    except (OSError, ValueError, KeyError) as err:
        print(f"refused: {err}")
        return 2
    lo, hi = film_limits(shape)
    s_lo, s_hi = short_limits(shape)
    per_word = est.seconds / est.words      # this script's seconds a word, its own pauses included
    print(f"{script.name}: {shape}, {wps:.2f} words/s speaking, from {recording.parent.name if recording.parent.name != 'pace' else 'the voice sample'}")
    for s in est.sections:
        print(f"  {s.name:28s} {s.words:5d} words  {s.seconds:6.1f} s")
    print(f"  {'film':28s} {est.words:5d} words  {est.seconds:6.1f} s  ({est.seconds / 60:.1f} min)")
    print(f"about how many words fit, at this script's pauses: film {lo / per_word:.0f} to {hi / per_word:.0f}, "
          f"each S section {s_lo / per_word:.0f} to {s_hi / per_word:.0f}")
    found = problems(est, shape)
    for p in found:
        print(f"likely to fail: {p}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
