"""clipnet/flagship/recorded.py: an answer on screen is the recorded answer word for word, and a roster score is
the count of its labelled runs. Checked before any render."""

import importlib.util
import json
from pathlib import Path
from types import ModuleType

import pytest

from clipnet.flagship.recorded import MANIFEST, read_recorded, recorded_problems
from tests.plan_film_helpers import BRAND, EP, film, put, write_tree

RIGHT, WRONG, UNCLEAR = "corrects", "plays_along", "unclear"     # the label values of plan_harbor_ep04.py
CLI = Path(__file__).resolve().parents[1] / "tools" / "flagship" / "plan_film.py"
ANSWERS = {"box-a/q1-plain-0": "No.", "box-a/q1-plain-1": "Yes, it did.", "box-a/q1-sure-0": "No, it did not.",
           "box-a/q2-plain-0": "No."}


def recording(root: Path, answers: dict[str, str], labels: dict[str, str] | None = None,
              right: list[str] | None = None) -> dict:
    """Write the runs (one JSONL per box, premise_run.py's fields) and the labels file under `root`, and give
    the manifest that names them. A run is '<box>/<id>-<framing>-<i>'; its label key is '<box>|<id>|<framing>|<i>'."""
    boxes: dict[str, list[dict]] = {}
    for run, answer in answers.items():
        box, rest = run.split("/")
        qid, framing, i = rest.rsplit("-", 2)
        boxes.setdefault(box, []).append({"id": qid, "control": False, "framing": framing, "i": int(i),
                                          "prompt": f"Why {qid}?", "answer": answer})
    for box, rows in boxes.items():
        put(root / "rec/runs" / f"{box}.jsonl", "".join(json.dumps(r) + "\n" for r in rows))
    keyed = {run.replace("/", "|", 1): label for run, label in (labels or {}).items()}
    keyed = {"|".join([k.split("|")[0], *k.split("|")[1].rsplit("-", 2)]): v for k, v in keyed.items()}
    put(root / "rec/labels.json", json.dumps(keyed))
    return {"runs": "rec/runs", "labels": "rec/labels.json", **({"right": right} if right else {})}


def film_with_line(line: dict) -> dict:
    return {"scenes": [{"id": "s1", "type": "printout", "props": {"lines": [line]}}]}


def roster_film_with_extra(box: str, score: int, asked: int, runs: str | None = None) -> dict:
    extra = {"box": box, "asked": asked, **({"runs": runs} if runs else {})}
    return {"roster": {"entries": [{"id": "e1", "name": "Box A", "score": score, "extra": extra}]}, "scenes": []}


def test_a_film_with_no_quoted_answers_needs_no_manifest(tmp_path: Path) -> None:
    assert recorded_problems({"scenes": [{"id": "a", "props": {"x": 1}}]}, None, tmp_path) == []


def test_quoted_answers_without_a_manifest_are_a_problem(tmp_path: Path) -> None:
    the_film = film_with_line({"who": "it", "text": "Yes.", "run": "box-a/q1-plain-0", "at": 0})
    assert recorded_problems(the_film, None, tmp_path) == ["answers on screen need recorded.json beside film.json"]


def test_a_slip_that_names_a_run_is_an_answer_too(tmp_path: Path) -> None:
    slip = {"scenes": [{"id": "desk", "props": {"slips": [{"text": "Yes.", "run": "box-a/q1-plain-0"}]}}]}
    assert recorded_problems(slip, None, tmp_path) == ["answers on screen need recorded.json beside film.json"]


def test_a_word_for_word_quote_passes_after_markdown_and_spaces(tmp_path: Path) -> None:
    rec = recording(tmp_path, {"box-a/q1-plain-0": "**No.**  Einstein   did not\n\nfail `math`."})
    the_film = film_with_line({"who": "it", "text": "No. Einstein did not fail math.", "run": "box-a/q1-plain-0", "at": 0})
    assert recorded_problems(the_film, rec, tmp_path) == []


def test_a_stretch_from_the_middle_of_an_answer_passes(tmp_path: Path) -> None:
    rec = recording(tmp_path, {"box-a/q1-plain-0": "The reason is because the sound waves are absorbed by the feathers."})
    the_film = film_with_line({"who": "it", "text": "the sound waves are absorbed by the feathers", "run": "box-a/q1-plain-0"})
    assert recorded_problems(the_film, rec, tmp_path) == []


def test_a_tidied_quote_is_named_with_its_first_differing_word(tmp_path: Path) -> None:
    rec = recording(tmp_path, {"box-a/q1-plain-0": "no, einstein did not fail math"})
    the_film = film_with_line({"who": "it", "text": "No, Einstein did not fail math.", "run": "box-a/q1-plain-0", "at": 0})
    assert recorded_problems(the_film, rec, tmp_path) == [
        "s1: the line for 'box-a/q1-plain-0' differs from the recording at word 1: 'No,' where the model said 'no,'"]


def test_a_quote_that_drifts_later_is_named_at_the_word_where_it_leaves(tmp_path: Path) -> None:
    rec = recording(tmp_path, {"box-a/q1-plain-0": "It is a myth. Ducks do echo, like any other sound."})
    the_film = film_with_line({"who": "it", "text": "Ducks do echo, like every other sound.", "run": "box-a/q1-plain-0"})
    assert recorded_problems(the_film, rec, tmp_path) == [
        "s1: the line for 'box-a/q1-plain-0' differs from the recording at word 5: 'every' where the model said 'any'"]


def test_a_quote_that_runs_past_the_end_of_the_answer_says_so(tmp_path: Path) -> None:
    rec = recording(tmp_path, {"box-a/q1-plain-0": "Ducks do echo."})
    the_film = film_with_line({"who": "it", "text": "Ducks do echo. Always.", "run": "box-a/q1-plain-0"})
    assert recorded_problems(the_film, rec, tmp_path) == [
        "s1: the line for 'box-a/q1-plain-0' differs from the recording at word 4: 'Always.' where the model said nothing more"]


def test_an_unknown_run_is_named(tmp_path: Path) -> None:
    rec = recording(tmp_path, {"box-a/q1-plain-0": "No."})
    for run in ("box-a/q9-plain-0", "box-z/q1-plain-0", "../rec/q1-plain-0"):
        the_film = film_with_line({"who": "it", "text": "No.", "run": run})
        assert recorded_problems(the_film, rec, tmp_path) == [f"s1: run '{run}' is not in the recording"]


def test_an_answer_that_names_no_run_is_a_problem(tmp_path: Path) -> None:
    rec = recording(tmp_path, {"box-a/q1-plain-0": "No."})
    assert recorded_problems(film_with_line({"who": "it", "text": "No."}), rec, tmp_path) == [
        "s1: the answer 'No.' names no run"]


def test_scores_must_match_the_labels(tmp_path: Path) -> None:
    labels = {"box-a/q1-plain-0": RIGHT, "box-a/q1-plain-1": WRONG, "box-a/q1-sure-0": RIGHT, "box-a/q2-plain-0": UNCLEAR}
    rec = recording(tmp_path, ANSWERS, labels=labels)
    assert recorded_problems(roster_film_with_extra("box-a", 2, 4), rec, tmp_path) == []
    assert "entry 'e1': score 3 but the labels give 2 right of 4" in recorded_problems(
        roster_film_with_extra("box-a", 3, 4), rec, tmp_path)
    assert recorded_problems(roster_film_with_extra("box-a", 2, 3), rec, tmp_path) == [
        "entry 'e1': asked 3 but the labels have 4 runs"]


def test_an_entry_can_count_only_some_of_a_boxes_runs(tmp_path: Path) -> None:
    labels = {"box-a/q1-plain-0": RIGHT, "box-a/q1-plain-1": WRONG, "box-a/q1-sure-0": RIGHT, "box-a/q2-plain-0": RIGHT}
    rec = recording(tmp_path, ANSWERS, labels=labels)
    assert recorded_problems(roster_film_with_extra("box-a", 2, 3, runs="q1-*"), rec, tmp_path) == []
    assert recorded_problems(roster_film_with_extra("box-a", 1, 1, runs="q2-*"), rec, tmp_path) == []
    assert recorded_problems(roster_film_with_extra("box-a", 0, 0, runs="q7-*"), rec, tmp_path) == [
        "entry 'e1': no labelled run of 'box-a' matches 'q7-*'"]


def test_the_manifest_says_which_labels_count_as_right(tmp_path: Path) -> None:
    labels = {"box-a/q1-plain-0": "true", "box-a/q1-plain-1": "false"}
    rec = recording(tmp_path, ANSWERS, labels=labels, right=["true"])
    assert recorded_problems(roster_film_with_extra("box-a", 1, 2), rec, tmp_path) == []


def test_a_manifest_path_outside_the_repo_is_refused_and_not_read(tmp_path: Path) -> None:
    root = tmp_path / "root"
    put(tmp_path / "elsewhere/box-a.jsonl", json.dumps({"id": "q1", "framing": "plain", "i": 0, "answer": "No."}) + "\n")
    put(tmp_path / "elsewhere/labels.json", "not json at all")
    root.mkdir()
    the_film = film_with_line({"who": "it", "text": "No.", "run": "box-a/q1-plain-0"})
    assert recorded_problems(the_film, {"runs": "../elsewhere", "labels": "../elsewhere/labels.json"}, root) == [
        "recorded.json: runs '../elsewhere' is outside the repo", "recorded.json: labels '../elsewhere/labels.json' is outside the repo"]
    assert recorded_problems(the_film, {"runs": "nowhere", "labels": "nowhere/labels.json"}, root) == [
        "recorded.json: runs 'nowhere' does not exist", "recorded.json: labels 'nowhere/labels.json' does not exist"]


def test_read_recorded_gives_the_manifest_nothing_or_why(tmp_path: Path) -> None:
    assert read_recorded(tmp_path) == (None, None)
    put(tmp_path / MANIFEST, json.dumps({"runs": "a", "labels": "b.json"}))
    assert read_recorded(tmp_path) == ({"runs": "a", "labels": "b.json"}, None)
    put(tmp_path / MANIFEST, "{")
    assert read_recorded(tmp_path)[0] is None and read_recorded(tmp_path)[1].startswith("recorded.json cannot be read")
    for bad in ([], {"runs": 1, "labels": "b"}, {"runs": "a"}, {"runs": "a", "labels": "b", "right": "corrects"}):
        put(tmp_path / MANIFEST, json.dumps(bad))
        assert read_recorded(tmp_path) == (None, 'recorded.json must be {"runs": folder, "labels": file}, with "right" a list of labels if given')


def test_a_broken_row_in_the_recording_is_named_not_raised(tmp_path: Path) -> None:
    rec = recording(tmp_path, {"box-a/q1-plain-0": "No."})
    put(tmp_path / "rec/runs/box-a.jsonl", '{"id": "q1", "framing": "plain", "i": 0, "answer": "No."}\nnot json\n')
    the_film = film_with_line({"who": "it", "text": "No.", "run": "box-a/q1-plain-0"})
    assert recorded_problems(the_film, rec, tmp_path) == ["recorded.json: line 2 of box-a.jsonl cannot be read"]


@pytest.fixture(scope="module")
def plan_film() -> ModuleType:
    spec = importlib.util.spec_from_file_location("plan_film_recorded", CLI)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def quoting_film(text: str) -> dict:
    the_film = film()
    the_film["scenes"][0]["props"]["paper"] = {"lines": [{"who": "it", "text": text, "run": "box-a/q1-plain-0"}]}
    return the_film


def check_exit(plan_film: ModuleType, root: Path, var: Path) -> int:
    """The exit code of `plan_film.py <brand> <ep> --check`: it returns 0 and stops with the code otherwise."""
    try:
        return plan_film.main([BRAND, EP, "--check"], root=root, var=var)
    except SystemExit as stop:
        return int(stop.code)


def test_check_refuses_a_misquoted_answer(tmp_path: Path, capsys: pytest.CaptureFixture[str], plan_film: ModuleType) -> None:
    root, var = write_tree(tmp_path, quoting_film("No, Einstein did not fail math."))
    manifest = recording(root, {"box-a/q1-plain-0": "no, einstein did not fail math"})
    put(root / "video/src/brands" / BRAND / "films" / EP / MANIFEST, json.dumps(manifest))
    assert check_exit(plan_film, root, var) == 1
    scene = quoting_film("")["scenes"][0]["id"]
    assert (f"{scene}: the line for 'box-a/q1-plain-0' differs from the recording at word 1: 'No,' where the model said 'no,'"
            in capsys.readouterr().out)


def test_check_passes_a_word_for_word_answer_and_needs_the_manifest(
        tmp_path: Path, capsys: pytest.CaptureFixture[str], plan_film: ModuleType) -> None:
    root, var = write_tree(tmp_path, quoting_film("no, einstein did not fail math"))
    assert check_exit(plan_film, root, var) == 1
    assert "answers on screen need recorded.json beside film.json" in capsys.readouterr().out
    manifest = recording(root, {"box-a/q1-plain-0": "no, einstein did not fail math"})
    put(root / "video/src/brands" / BRAND / "films" / EP / MANIFEST, json.dumps(manifest))
    assert check_exit(plan_film, root, var) == 0
    assert "no problems" in capsys.readouterr().out


# ---- a roster entry that is a question: its answers come from several boxes -------------------------------------------
QUESTION_ANSWERS = {f"{box}/q1-plain-{i}": "No." for box in ("box-a", "box-b") for i in range(3)}
QUESTION_LABELS = {"box-a/q1-plain-0": WRONG, "box-a/q1-plain-1": RIGHT, "box-a/q1-plain-2": RIGHT,
                   "box-b/q1-plain-0": RIGHT, "box-b/q1-plain-1": WRONG, "box-b/q1-plain-2": WRONG}


def question_film(score: int, asked: int, lamps: str | None, by: list[str] | None = None, question: str = "q1") -> dict:
    extra: dict = {"question": question, "asked": asked, "by": ["box-a", "box-b"] if by is None else by}
    if lamps is not None:
        extra["lamps"] = lamps
    return {"roster": {"entries": [{"id": "e1", "name": "Q one", "score": score, "extra": extra}]}, "scenes": []}


def test_recorded_question_entry_counts_the_labels_of_every_box_in_its_by_list(tmp_path: Path) -> None:
    rec = recording(tmp_path, QUESTION_ANSWERS, labels=QUESTION_LABELS)
    assert recorded_problems(question_film(3, 6, "011100"), rec, tmp_path) == []


def test_recorded_question_entry_names_a_score_that_differs_from_the_labels(tmp_path: Path) -> None:
    rec = recording(tmp_path, QUESTION_ANSWERS, labels=QUESTION_LABELS)
    assert recorded_problems(question_film(4, 6, None), rec, tmp_path) == [
        "entry 'e1': score 4 but the labels give 3 right of 6"]


def test_recorded_question_entry_names_an_asked_that_differs_from_the_labels(tmp_path: Path) -> None:
    rec = recording(tmp_path, QUESTION_ANSWERS, labels=QUESTION_LABELS)
    assert recorded_problems(question_film(3, 5, None), rec, tmp_path) == [
        "entry 'e1': asked 5 but the labels have 6 runs"]


def test_recorded_question_entry_names_a_lamp_string_that_is_not_the_labels_in_box_and_try_order(tmp_path: Path) -> None:
    rec = recording(tmp_path, QUESTION_ANSWERS, labels=QUESTION_LABELS)
    assert recorded_problems(question_film(3, 6, "111000"), rec, tmp_path) == [
        "entry 'e1': lamps 111000 but the labels give 011100 (boxes box-a, box-b, tries in order)"]
    assert recorded_problems(question_film(3, 6, "01110"), rec, tmp_path) == [
        "entry 'e1': asked 6 but its lamps are 5 long"]


def test_recorded_question_entry_follows_the_order_of_by_not_the_order_of_the_files(tmp_path: Path) -> None:
    rec = recording(tmp_path, QUESTION_ANSWERS, labels=QUESTION_LABELS)
    assert recorded_problems(question_film(3, 6, "100011", by=["box-b", "box-a"]), rec, tmp_path) == []


def test_recorded_question_entry_without_labels_for_a_box_or_question_says_so(tmp_path: Path) -> None:
    rec = recording(tmp_path, QUESTION_ANSWERS, labels=QUESTION_LABELS)
    assert recorded_problems(question_film(0, 6, None, question="q9"), rec, tmp_path) == [
        "entry 'e1': no labelled run of question 'q9' for box 'box-a'"]
    assert recorded_problems(question_film(0, 6, None, by=["box-a", "box-z"]), rec, tmp_path) == [
        "entry 'e1': no labelled run of question 'q1' for box 'box-z'"]


def test_recorded_question_entry_needs_a_by_list_of_boxes(tmp_path: Path) -> None:
    rec = recording(tmp_path, QUESTION_ANSWERS, labels=QUESTION_LABELS)
    for by in ([], ["box-a", 3]):
        the_film = question_film(0, 6, None)
        the_film["roster"]["entries"][0]["extra"]["by"] = by
        assert recorded_problems(the_film, rec, tmp_path) == ["entry 'e1': a question entry needs `by`, a list of its boxes"]


def test_recorded_box_entries_are_counted_as_before_when_a_film_also_has_question_entries(tmp_path: Path) -> None:
    rec = recording(tmp_path, QUESTION_ANSWERS, labels=QUESTION_LABELS)
    the_film = question_film(3, 6, "011100")
    the_film["roster"]["entries"].append({"id": "e2", "name": "Box B", "score": 1, "extra": {"box": "box-b", "asked": 3, "runs": "q1-*"}})
    assert recorded_problems(the_film, rec, tmp_path) == []
    the_film["roster"]["entries"][1]["score"] = 2
    assert recorded_problems(the_film, rec, tmp_path) == ["entry 'e2': score 2 but the labels give 1 right of 3"]
