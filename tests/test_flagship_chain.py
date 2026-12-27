"""tools/flagship/chain.py: one command says where a film stands, one starts it and waits for it to end."""
import json
from datetime import UTC, datetime, timedelta

import pytest

from clipnet.flagship import chain

NOW = datetime(2027, 1, 13, 12, tzinfo=UTC)
FILM = ("voice", "plan", "check", "types", "render", "mix", "shorts", "qa", "row")


@pytest.fixture
def film(tmp_path):
    """A floor film `harbor ep09` whose steps are written with `film(render=("failed", 1, "log text"))`."""
    data = tmp_path / "video/src/brands/harbor/films/ep09/film.json"
    data.parent.mkdir(parents=True)
    data.write_text(json.dumps({"shape": "floor", "composition": "HarborEp09"}), encoding="utf-8")
    episode = tmp_path / "var/episodes/harbor-ep09"
    (episode / "logs").mkdir(parents=True)

    def write(names=FILM, **special):
        state = {}
        for i, name in enumerate(names):
            status, rc, text = special.get(name, ("ok", 0, "fine"))
            log = episode / "logs" / f"{name}.log"
            log.write_text("the command line\n" + text, encoding="utf-8")
            start = NOW - timedelta(minutes=60 - 5 * i)
            state[name] = {"status": status, "rc": rc, "pid": 77, "log": str(log), "started": start.isoformat(),
                           "ended": None if status == "running" else (start + timedelta(minutes=4)).isoformat()}
        (episode / "state.json").write_text(json.dumps(state), encoding="utf-8")
        return episode
    write.root = tmp_path
    return write


def said(film, alive=False):
    return chain.report(film.root, film.root / "var", "harbor", "ep09", NOW, lambda pid, started: alive)


def test_a_failed_step_shows_its_last_lines_and_how_to_run_it_again(film):
    film(FILM[:3], check=("failed", 1, "npx vitest\n" + "noise\n" * 300 + "expected 3 to be 4\n"))
    out = said(film)
    assert "check failed (exit 1)" in out and "expected 3 to be 4" in out
    assert out.splitlines()[-1] == "next: fix it, then chain.py run harbor ep09 --from check"
    assert len(out.splitlines()) <= 15 and len(out) < 2500


def test_progress_lines_do_not_push_the_error_out_of_the_tail(film):
    film(FILM[:5], render=("failed", 1, "Error: no such font\n" + "Rendered 5/900, time remaining: 1s\n" * 400 + "Encoded 3/900\n"))
    assert "Error: no such font" in said(film)


def test_a_running_render_shows_how_far_it_is(film):
    film(FILM[:5], render=("running", None, "Rendered 1/900\nRendered 450/900, time remaining: 3m\n"))
    out = said(film, alive=True)
    assert "render running for 40 min" in out and "Rendered 450/900" in out
    assert out.splitlines()[-1].startswith("next: chain.py wait harbor ep09")


def test_a_step_left_running_by_a_dead_runner_is_not_called_running(film):
    film(FILM[:5], render=("running", None, "Rendered 1/900\n"))
    assert "render was cut off" in said(film) and "--from render" in said(film)


def test_short_memory_says_run_it_again(film):
    film(FILM[:5], render=("waiting", 75, "x"))
    assert "memory" in said(film) and said(film).endswith("chain.py run harbor ep09 --from render")


def test_the_row_step_asks_for_the_final_watch(film):
    film(row=("failed", 1, "FAIL needs the final watch: look at sheet.jpg and write row_verdict.json"))
    last = said(film).splitlines()[-1]
    assert "final watch" in last and "row_verdict.json" in last and "--from row" in last


def test_a_row_gate_passed_by_hand_after_the_failed_step_counts(film):
    film(row=("failed", 1, "FAIL needs the final watch"))
    row = film.root / "var/evidence/harbor/ep09/row.json"
    row.parent.mkdir(parents=True)
    row.write_text(json.dumps({"passed": True, "checked_at": NOW.isoformat()}), encoding="utf-8")
    assert said(film).splitlines()[-1].startswith("next: watch the whole thing")
    row.write_text(json.dumps({"passed": True, "checked_at": (NOW - timedelta(days=1)).isoformat()}), encoding="utf-8")
    assert "final watch" in said(film)


def test_steps_older_than_a_step_that_ran_again_must_run_again(film):
    episode = film()
    state = json.loads((episode / "state.json").read_text())
    state["mix"]["started"] = NOW.isoformat()
    (episode / "state.json").write_text(json.dumps(state))
    assert said(film).endswith("chain.py run harbor ep09 --from shorts")


def test_a_film_whose_voice_step_never_ran_here_is_not_sent_back_to_the_voice(film):
    film(FILM[1:])
    assert said(film).splitlines()[-1].startswith("next: watch the whole thing")


def test_a_set_of_shorts_has_no_render_mix_or_row(film):
    (film.root / "video/src/brands/harbor/films/ep09/film.json").write_text(json.dumps({"shape": "shorts"}))
    film(("voice", "plan", "check", "types", "shorts", "qa"))
    assert said(film).splitlines()[-1].startswith("next: watch the whole thing")


def test_a_film_that_never_ran_says_so(film):
    assert said(film).endswith("next: chain.py run harbor ep09")


def test_a_run_that_would_record_the_voice_over_a_finished_one_is_refused(film):
    episode = film(FILM[1:])
    (episode / "narration.wav").write_text("x")
    assert "--from" in chain.refuse_run(film.root / "var", "harbor", "ep09", None)
    assert chain.refuse_run(film.root / "var", "harbor", "ep09", "plan") is None


def test_a_first_run_is_not_refused(film):
    assert chain.refuse_run(film.root / "var", "harbor", "ep09", None) is None


class Clock:
    def __init__(self):
        self.slept = 0

    def sleep(self, seconds):
        self.slept += seconds


def test_the_wait_ends_when_the_runner_ends():
    clock, left = Clock(), iter([True, True, False])
    assert chain.wait_for_end(lambda: next(left), 3600, clock.sleep) is True
    assert clock.slept == 2 * chain.STEP_S


def test_the_wait_gives_up_at_its_limit():
    clock = Clock()
    assert chain.wait_for_end(lambda: True, 60, clock.sleep) is False
    assert clock.slept <= 60


def test_a_failed_step_that_was_passed_with_from_is_settled(film):
    film(voice=("failed", 1, "over_wer"))
    assert said(film).splitlines()[-1].startswith("next: watch the whole thing")


def test_a_failed_voice_step_never_says_to_record_everything_again(film):
    episode = film(FILM[:1], voice=("failed", 1, '{"over_wer": [[48, 0.1, "A Monet."]]}'))
    assert said(film).endswith("--from voice")
    (episode / "narration.wav").write_text("x")
    out = said(film)
    assert "over_wer" in out and "--from voice" not in out and out.endswith("--from plan")
