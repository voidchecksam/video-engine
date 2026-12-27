"""The film QA gate: every check must PASS.
    qa_gate.py <episode_dir> [--shape mini|floor|spotlight] [--video <file>]
The episode folder name splits at its first hyphen into brand and episode (demo-ep01-v2: demo,
ep01-v2). The shape is the one in video/src/brands/<brand>/films/<ep>/film.json when that file exists (a
--shape that differs is refused, exit 2), else the base episode's film.json (ep05-v2, ep05-vfix and ep05-redo
all have the base ep05), else --shape, default floor. The default video is still
<episode_dir>/render/<ep>.mp4 with the folder's own episode part (ep05-v2.mp4).
Checks, with the numbers coming from the film shape (clipnet.flagship.qa.SHAPES): length, no freeze over
2.5 s, no black over 0.4 s, no near-still stretch over 6 s (a designed hold is exempt),
the Shorts count,
music 9-16 dB under the voice in the episode and in every Short. Films also need
three designed holds, read from <episode_dir>/plan.json key `holds` ([{"from": s, "to": s}]), each a still
frame held at least 4 s. The result is printed as PASS/FAIL lines and written to
<episode_dir>/render/qa.json (pass or fail).

    qa_gate.py <dir> --shorts-only
checks a folder that holds only re-rendered Shorts (render/short-*.mp4) and writes a result with
"kind": "shorts" for those files. It takes no --video or --shape. Per Short:
1080x1920, an audio stream, 20-55 s, no black over 0.4 s, music 9-16 dB under the voice (from
render/shorts.log). A Short opens on a designed freeze, so there is no freeze or stillness check. It refuses
(exit 2, nothing written) a folder without a render folder and one whose render/qa.json is a film's result."""
import argparse
import json
import re
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from clipnet.flagship.qa import (  # noqa: E402
    SHAPES,
    freezes_outside_holds,
    hold_still_problems,
    hold_window_problems,
    music_gap_problems,
    outside_holds,
    real_blacks,
    shorts_problems,
    still_runs,
    valid_holds,
    write_result,
)
from clipnet.flagship.runner import folder_film_shape, pick_shape  # noqa: E402
from clipnet.flagship.shorts_gate import (  # noqa: E402
    Probe,
    file_stamps,
    run_checks,
    short_files,
    shorts_folder_problem,
    write_shorts_result,
)

ROOT = Path(__file__).resolve().parents[2]

STILL_MAX = 6.0
GAP = (9.0, 16.0)
HOLDS_WANTED = 3

Result = tuple[bool, str]


def frames(video: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vf", "fps=2,scale=96:54,format=gray",
                          "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, 54, 96).astype(np.float32)


def detect(video: Path) -> tuple[list[str], list[str]]:
    log = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(video), "-vf",
                          "blackdetect=d=0.4:pix_th=0.08,freezedetect=n=0.002:d=2.5", "-an", "-f", "null",
                          "-"], capture_output=True, text=True).stderr
    return re.findall(r"freeze_start: ([0-9.]+)", log), re.findall(r"black_start:([0-9.]+)", log)


def probe_short(video: Path) -> Probe:
    """Measure one Short with ffprobe and the gate's own blackdetect call (`detect`)."""
    info = json.loads(subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height:format=duration", "-of",
         "json", str(video)], capture_output=True, text=True, check=True).stdout)
    streams = info.get("streams", [])
    picture = next((s for s in streams if s.get("codec_type") == "video"), {})
    black = [float(x) for x in detect(video)[1]]
    return Probe(int(picture.get("width", 0)), int(picture.get("height", 0)),
                 any(s.get("codec_type") == "audio" for s in streams),
                 float(info.get("format", {}).get("duration", 0.0)), tuple(black), window_freezes(video))


def window_freezes(video: Path) -> tuple[float, ...]:
    """Where the picture window (the middle 1080 x 1080, without the hook above and the captions below) stays
    frozen for 2.5 s or more."""
    log = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(video), "-vf",
                          "crop=iw:iw:0:420,freezedetect=n=0.002:d=2.5", "-an", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    return tuple(float(x) for x in re.findall(r"freeze_start: ([0-9.]+)", log))


def short_log_text(render: Path) -> str:
    """render/shorts.log as text; empty when there is none (every Short then reads 'not measured')."""
    log = render / "shorts.log"
    return log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""


def gaps(log: Path, pattern: str) -> list[float]:
    if not log.exists():
        return []
    return [float(x) for x in re.findall(pattern, log.read_text(encoding="utf-8", errors="replace"))]


def read_holds(plan: Path) -> list[tuple[float, float]] | None:
    """The designed holds in plan.json as (from, to) seconds; None when the file or its `holds` key is
    missing."""
    if not plan.exists():
        return None
    raw = json.loads(plan.read_text(encoding="utf-8")).get("holds")
    return None if raw is None else [(float(h["from"]), float(h["to"])) for h in raw]


def hold_results(plan: Path,
                 picture: np.ndarray) -> tuple[list[tuple[float, float]], list[Result]]:
    """The holds to exempt from the still and freeze checks, and the hold checks. A film needs three valid,
    distinct windows, each held still for 4 s. A film whose hold windows have any problem fails, and its holds
    exempt nothing."""
    try:
        holds = read_holds(plan)
    except (ValueError, KeyError, TypeError, AttributeError) as err:
        return [], [(False, f"holds in plan.json are malformed ({type(err).__name__}: {err})")]
    holds = holds or []
    window_probs = hold_window_problems(holds)
    counted = len(valid_holds(holds))
    results: list[Result] = [(counted >= HOLDS_WANTED, f"holds: {counted} valid (need {HOLDS_WANTED})")]
    if holds:
        results.append((not window_probs, "Hold windows: " + ("; ".join(window_probs) or f"{len(holds)} ok")))
        probs = hold_still_problems(picture, holds)
        results.append((not probs, "Holds still: " + ("; ".join(probs) or f"{len(holds)} held")))
    return ([] if window_probs else holds), results


def still_results(picture: np.ndarray, holds: list[tuple[float, float]]) -> list[Result]:
    runs = outside_holds(still_runs(picture, over=STILL_MAX), holds)
    listed = ", ".join(f"{s:.1f} s at {t:.1f}" for s, t in runs) or "none"
    return [(not runs, f"still over 6 s: {listed}")]


def music_results(d: Path, shorts_count: int) -> list[Result]:
    ep = gaps(d / "render" / "mix.log", r"music (-?[0-9.]+) dB under the voice in the phone band")
    sh = gaps(d / "render" / "shorts.log", r"short-\d+ music (-?[0-9.]+) dB under the voice")
    mp = music_gap_problems(sh, shorts_count, *GAP)       # every Short measured, none skipped
    ep_db = ep[-1] if ep else "not measured"
    short_dbs = ", ".join(f"{g:.1f}" for g in sh)
    return [(bool(ep) and GAP[0] <= ep[-1] <= GAP[1], f"episode music {ep_db} dB under the voice"),
            (not mp, "; ".join(mp) or f"Shorts music {short_dbs} dB under the voice")]


def check(d: Path, video: Path, shape: str) -> list[Result]:
    spec = SHAPES[shape]
    secs = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of",
                                 "csv=p=0", str(video)], capture_output=True, text=True, check=True).stdout)
    lo, hi = spec.length
    results: list[Result] = [(lo <= secs <= hi, f"length {secs:.1f} s ({lo:g}-{hi:g})")]
    picture = frames(video)
    holds, hold_checks = hold_results(d / "plan.json", picture)
    freeze_starts, black_starts = detect(video)
    real_freezes = set(freezes_outside_holds([float(x) for x in freeze_starts], holds))
    freezes = [x for x in freeze_starts if float(x) in real_freezes]
    blacks = [f"{t:g}" for t in real_blacks([float(x) for x in black_starts], secs)]
    results.append((not freezes, f"freeze over 2.5 s: {', '.join(freezes) or 'none'}"))
    results.append((not blacks, f"black over 0.4 s: {', '.join(blacks) or 'none'}"))
    results += still_results(picture, holds) + hold_checks
    shorts_file = d / "shorts.json"
    shorts = json.loads(shorts_file.read_text(encoding="utf-8")) if shorts_file.exists() else []
    probs = shorts_problems(shorts, count=spec.shorts)
    results.append((not probs, "Shorts: " + ("; ".join(probs) or f"{len(shorts)} distinct")))
    return results + music_results(d, len(shorts))


def episode_parts(d: Path) -> tuple[str, str]:
    """The folder name split at its first hyphen (a brand has none); a name without one is all episode."""
    brand, hyphen, ep = d.name.partition("-")
    return (brand, ep) if hyphen else ("", d.name)


def crash_line(err: Exception) -> str:
    return f"gate crashed: {type(err).__name__}: {' '.join(str(err).split())}"


def print_results(results: list[Result]) -> int:
    for ok, line in results:
        print(("PASS " if ok else "FAIL ") + line)
    return 0 if all(ok for ok, _ in results) else 1


def planned_shorts(d: Path, count: tuple[int, int]) -> int:
    """How many Shorts the set in `d` planned (its shorts.json); the most a set may hold when it has no plan."""
    plan = d / "shorts.json"
    planned = len(json.loads(plan.read_text(encoding="utf-8"))) if plan.exists() else count[1]
    if not count[0] <= planned <= count[1]:
        raise ValueError(f"a set holds {count[0]} to {count[1]} Shorts, shorts.json plans {planned}")
    return planned


def shorts_only(d: Path, prober: Callable[[Path], Probe], is_a_set: bool = False) -> int:
    """Check every render/short-*.mp4 of `d` and write render/qa.json with `"kind": "shorts"`. A set of
    standalone Shorts must hold every one it planned, each 25-50 s and never frozen."""
    render, qa_json = d / "render", d / "render" / "qa.json"
    files = short_files(render) if render.is_dir() else []
    if not files:
        results = [(False, f"no Shorts found in {d}/render")]
        write_shorts_result(qa_json, [], results)
        return print_results(results)
    stamps = file_stamps(files)                 # the files as they are before the checks run
    write_shorts_result(qa_json, stamps, [(False, "gate did not finish")])
    try:
        if is_a_set:
            spec = SHAPES["shorts"]
            want = planned_shorts(d, spec.shorts)
            results = [(len(files) == want, f"expected {want} Shorts, found {len(files)}")]
            results += run_checks(render, files, short_log_text(render), prober, spec.length, moving=True)
        else:
            results = run_checks(render, files, short_log_text(render), prober)
    except Exception as err:  # noqa: BLE001 - any failure outside one Short's measuring fails the gate
        results = [(False, crash_line(err))]
    write_shorts_result(qa_json, stamps, results)
    return print_results(results)


def main(argv: list[str] | None = None,
         checker: Callable[[Path, Path, str], list[Result]] = check, root: Path = ROOT,
         prober: Callable[[Path], Probe] = probe_short) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--shape", choices=sorted(SHAPES), default=None)
    ap.add_argument("--video", default="")
    ap.add_argument("--shorts-only", action="store_true",
                    help="check the Shorts in <dir>/render only (no film); takes no other mode flag")
    a = ap.parse_args(argv)
    d = Path(a.dir)
    if a.shorts_only:
        if a.video or a.shape is not None:
            ap.error("--shorts-only cannot be combined with --video or --shape")
        if problem := shorts_folder_problem(d):
            ap.error(problem)
        try:
            shape = folder_film_shape(root, *episode_parts(d))
        except ValueError as err:
            ap.error(str(err))
        return shorts_only(d, prober, shape == "shorts")
    brand, ep = episode_parts(d)
    try:
        shape = pick_shape(folder_film_shape(root, brand, ep), a.shape)
    except ValueError as err:
        ap.error(str(err))
    if shape == "shorts":
        ap.error("a set of standalone Shorts has no film to check: run with --shorts-only")
    video = Path(a.video) if a.video else d / "render" / f"{ep}.mp4"
    if not video.exists():
        print(f"FAIL video not found: {video}")
        return 1
    qa_json, stat = d / "render" / "qa.json", video.stat()
    stamp = {"size": stat.st_size, "mtime": stat.st_mtime}     # the file the checks below are about
    # A crash or interrupt must never leave an older passing qa.json for this video on disk.
    write_result(qa_json, shape, video, [(False, "gate did not finish")], **stamp)
    try:
        results = checker(d, video, shape)
    except Exception as err:    # any failure of a check is a failed gate, written as data
        results = [(False, crash_line(err))]
    write_result(qa_json, shape, video, results, **stamp)
    return print_results(results)


if __name__ == "__main__":
    raise SystemExit(main())
