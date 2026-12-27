"""For films that show what an AI model answered. Answers on screen come from a recording, word for word, and a roster score is a count of labelled runs.

`films/<ep>/recorded.json` beside `film.json` names the recording:
`{"runs": "<folder under the repo root>", "labels": "<file under the repo root>", "right": ["<label>", ...]}`.
`right` lists the label values that count as a right answer; left out, it is `["corrects"]`.

The formats:
- `runs` holds one `<box>.jsonl` per box (the model as recorded). Each row has `id` (the question), `framing`,
  `i` (the repeat), `prompt` and `answer`. A run is named `<box>/<id>-<framing>-<i>`.
- `labels` is one JSON object from `<box>|<id>|<framing>|<i>` to a label (`corrects`, `plays_along`, `unclear`).

An answer on screen is any object in a scene's props with a `text` string and either `"who": "it"` or a `run`.
Its text must be in that run's answer word for word. Both sides lose markdown `*`, `_` and backticks and have
runs of whitespace made one space; case and punctuation are kept. A roster entry with `extra.box` has a `score`
equal to the number of that box's labelled runs that are right, and `extra.asked` equal to how many are
labelled; `extra.runs`, a glob over the run's `<id>-<framing>-<i>`, narrows both to the runs that match.
A roster entry that is one question asked of several boxes has `extra.question` (the run id) and `extra.by` (the
boxes, in lamp order) in place of `extra.box`: its score, `extra.asked` and, if given, `extra.lamps` (one 0 or 1
a labelled run, box by box in `by` order, tries in order) must equal what the labels of those boxes give.

Pure checks, except `read_recorded` (reads recorded.json) and the reading of the runs and labels the film names.
A manifest path outside the repo root is refused and never read."""
from __future__ import annotations

import json
import re
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

from clipnet.flagship.film import shown, walk_dicts

MANIFEST = "recorded.json"
BAD_MANIFEST = f'{MANIFEST} must be {{"runs": folder, "labels": file}}, with "right" a list of labels if given'
NEEDS_MANIFEST = f"answers on screen need {MANIFEST} beside film.json"
DEFAULT_RIGHT = ("corrects",)
BOX = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
MARKUP = re.compile(r"[*_`]+")
READ_ERRORS = (OSError, UnicodeDecodeError, ValueError)


def _strings(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def read_recorded(film_dir: Path) -> tuple[dict | None, str | None]:
    """(manifest, None); (None, None) when the film has no recorded.json; (None, why) when it cannot be used."""
    path = Path(film_dir) / MANIFEST
    if not path.is_file():
        return None, None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except READ_ERRORS as err:
        return None, f"{MANIFEST} cannot be read: {shown(err, 80)}"
    ok = (isinstance(data, dict) and isinstance(data.get("runs"), str) and isinstance(data.get("labels"), str)
          and ("right" not in data or _strings(data["right"])))
    return (data, None) if ok else (None, BAD_MANIFEST)


def _scene_name(i: int, scene: dict) -> str:
    sid = scene.get("id")
    return shown(sid) if isinstance(sid, str) and sid else f"scene {i + 1}"


def _answers(film: dict) -> list[tuple[str, dict]]:
    """(scene name, answer object) for every answer on screen, in film order."""
    scenes = film.get("scenes")
    out: list[tuple[str, dict]] = []
    for i, sc in enumerate(scenes if isinstance(scenes, list) else []):
        if isinstance(sc, dict):
            out += [(_scene_name(i, sc), d) for d in walk_dicts(sc.get("props"))
                    if isinstance(d.get("text"), str) and (d.get("who") == "it" or "run" in d)]
    return out


def _counted(film: dict) -> list[dict]:
    """The roster entries whose score is a count of a box's labelled runs."""
    roster = film.get("roster")
    entries = roster.get("entries") if isinstance(roster, dict) else None
    return [e for e in (entries if isinstance(entries, list) else [])
            if isinstance(e, dict) and isinstance(e.get("extra"), dict)
            and (isinstance(e["extra"].get("box"), str) or isinstance(e["extra"].get("question"), str))]


def _under(root: Path, rel: str, what: str, folder: bool) -> tuple[Path | None, str | None]:
    """The manifest's path under the repo root, or why it is refused. Nothing is read."""
    path = (root / rel).resolve()
    if not path.is_relative_to(root.resolve()):
        return None, f"{MANIFEST}: {what} '{shown(rel, 80)}' is outside the repo"
    if not (path.is_dir() if folder else path.is_file()):
        return None, f"{MANIFEST}: {what} '{shown(rel, 80)}' does not exist"
    return path, None


def _split_run(run: Any) -> tuple[str, str] | None:
    """(box, run id) of '<box>/<id>-<framing>-<i>', or None when it is not of that form."""
    parts = run.split("/") if isinstance(run, str) else []
    return (parts[0], parts[1]) if len(parts) == 2 and BOX.fullmatch(parts[0]) and parts[1] else None


def _read_box(path: Path) -> tuple[dict[str, str], str | None]:
    """(answers by run id, None), or ({}, why) at the first row that cannot be used."""
    out: dict[str, str] = {}
    try:
        rows = path.read_text(encoding="utf-8").splitlines()
    except READ_ERRORS:
        return {}, f"{MANIFEST}: {path.name} cannot be read"
    for n, row in enumerate(rows, 1):
        if not row.strip():
            continue
        try:
            data = json.loads(row)
            out[f"{data['id']}-{data['framing']}-{data['i']}"] = str(data["answer"])
        except (ValueError, KeyError, TypeError):
            return {}, f"{MANIFEST}: line {n} of {path.name} cannot be read"
    return out, None


def _read_boxes(runs: Path, boxes: list[str]) -> tuple[dict[str, dict[str, str]], list[str]]:
    """Each named box's answers (a box with no file has none), and the files that could not be read."""
    found: dict[str, dict[str, str]] = {}
    bad: list[str] = []
    for box in dict.fromkeys(boxes):
        path = runs / f"{box}.jsonl"
        answers, why = _read_box(path) if path.is_file() else ({}, None)
        found[box] = answers
        bad += [why] if why else []
    return found, bad


def _plain(text: str) -> str:
    return " ".join(MARKUP.sub("", text).split())


def _quoted(text: str, answer: str) -> bool:
    """True when `text` stands in `answer` as whole words."""
    return re.search(rf"(?<![A-Za-z0-9]){re.escape(text)}(?![A-Za-z0-9])", answer) is not None


def _difference(text: str, answer: str) -> str:
    """Where the text leaves the recording: the first word after its longest run of words found there in order."""
    want, said = text.split(), answer.split()
    kept, start = 0, 0
    for p in range(len(said)):
        k = 0
        while k < len(want) and p + k < len(said) and want[k] == said[p + k]:
            k += 1
        if k > kept:
            kept, start = k, p
    kept = min(kept, len(want) - 1)          # every word is there, yet not as whole words: name the last one
    there = f"'{shown(said[start + kept])}'" if start + kept < len(said) else "nothing more"
    return f"at word {kept + 1}: '{shown(want[kept])}' where the model said {there}"


def _line_problems(answers: list[tuple[str, dict]], boxes: dict[str, dict[str, str]]) -> list[str]:
    out: list[str] = []
    for scene, d in answers:
        split = _split_run(d.get("run"))
        if "run" not in d:
            out.append(f"{scene}: the answer '{shown(d['text'])}' names no run")
        elif split is None or split[1] not in boxes.get(split[0], {}):
            out.append(f"{scene}: run '{shown(d['run'], 80)}' is not in the recording")
        else:
            text, answer = _plain(d["text"]), _plain(boxes[split[0]][split[1]])
            if text and not _quoted(text, answer):
                out.append(f"{scene}: the line for '{d['run']}' differs from the recording {_difference(text, answer)}")
    return out


def _read_labels(path: Path, rel: str) -> tuple[dict[str, str], str | None]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except READ_ERRORS:
        return {}, f"{MANIFEST}: labels '{shown(rel, 80)}' cannot be read"
    if not (isinstance(data, dict) and all(isinstance(v, str) for v in data.values())):
        return {}, f"{MANIFEST}: labels '{shown(rel, 80)}' must map '<box>|<id>|<framing>|<i>' to a label"
    return data, None


def _question_runs(labels: dict[str, str], box: str, question: str) -> list[tuple[str, int, str]]:
    """(framing, try, label) of the box's labelled runs of the question, in the order they were asked."""
    out: list[tuple[str, int, str]] = []
    for key, label in labels.items():
        parts = key.split("|")
        if len(parts) == 4 and parts[0] == box and parts[1] == question and parts[3].isdigit():
            out.append((parts[2], int(parts[3]), label))
    return sorted(out)


def _question_problem(entry: dict, labels: dict[str, str], right: tuple[str, ...]) -> str | None:
    """Why this question entry's score, `asked` or lamp string is not what its boxes' labels give, or None."""
    name, extra = shown(entry.get("id")), entry["extra"]
    boxes, question = extra.get("by"), extra["question"]
    if not (isinstance(boxes, list) and boxes and all(isinstance(b, str) for b in boxes)):
        return f"entry '{name}': a question entry needs `by`, a list of its boxes"
    lamps = ""
    for box in boxes:
        runs = _question_runs(labels, box, question)
        if not runs:
            return f"entry '{name}': no labelled run of question '{shown(question)}' for box '{shown(box)}'"
        lamps += "".join("1" if label in right else "0" for _, _, label in runs)
    if entry.get("score") != lamps.count("1"):
        return f"entry '{name}': score {shown(entry.get('score'))} but the labels give {lamps.count('1')} right of {len(lamps)}"
    if "asked" in extra and extra["asked"] != len(lamps):
        return f"entry '{name}': asked {shown(extra['asked'])} but the labels have {len(lamps)} runs"
    if "lamps" in extra:
        given = extra["lamps"]
        if not isinstance(given, str) or len(given) != len(lamps):
            return f"entry '{name}': asked {len(lamps)} but its lamps are {len(given) if isinstance(given, str) else 'not a string'} long"
        if given != lamps:
            return (f"entry '{name}': lamps {shown(given)} but the labels give {lamps} "
                    f"(boxes {', '.join(boxes)}, tries in order)")
    return None


def _entry_problem(entry: dict, labels: dict[str, str], right: tuple[str, ...]) -> str | None:
    """Why this entry's score or `asked` is not what the labels give, or None."""
    if isinstance(entry["extra"].get("question"), str):
        return _question_problem(entry, labels, right)
    name, extra = shown(entry.get("id")), entry["extra"]
    box, glob = extra["box"], extra.get("runs")
    mine = {k[len(box) + 1:].replace("|", "-"): v for k, v in labels.items() if k.startswith(f"{box}|")}
    if isinstance(glob, str):
        mine = {run: v for run, v in mine.items() if fnmatchcase(run, glob)}
    if not mine:
        return (f"entry '{name}': no labelled run of '{shown(box)}' matches '{shown(glob)}'" if isinstance(glob, str)
                else f"entry '{name}': '{shown(box)}' has no labelled runs")
    good = sum(1 for v in mine.values() if v in right)
    if entry.get("score") != good:
        return f"entry '{name}': score {shown(entry.get('score'))} but the labels give {good} right of {len(mine)}"
    if "asked" in extra and extra["asked"] != len(mine):
        return f"entry '{name}': asked {shown(extra['asked'])} but the labels have {len(mine)} runs"
    return None


def recorded_problems(film: dict, manifest: dict | None, root: Path) -> list[str]:
    """Every answer on screen that is not its run word for word, and every roster score that is not its count."""
    answers, counted = _answers(film), _counted(film)
    if not (answers or counted):
        return []
    if manifest is None:
        return [NEEDS_MANIFEST]
    runs, no_runs = _under(Path(root), manifest["runs"], "runs", folder=True)
    labels_file, no_labels = _under(Path(root), manifest["labels"], "labels", folder=False)
    if runs is None or labels_file is None:
        return [why for why in (no_runs, no_labels) if why]
    named = [split[0] for _, d in answers if (split := _split_run(d.get("run")))]
    boxes, unread = _read_boxes(runs, named)
    labels, bad_labels = _read_labels(labels_file, manifest["labels"]) if counted else ({}, None)
    if unread or bad_labels:
        return unread + ([bad_labels] if bad_labels else [])
    right = tuple(manifest.get("right") or DEFAULT_RIGHT)
    return _line_problems(answers, boxes) + [p for e in counted if (p := _entry_problem(e, labels, right))]
