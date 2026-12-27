"""The film runner: step list, state.json, per-run logs, alerts and the heavy-step lease.

No real step runs here: every test injects a fake `run`."""
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from clipnet.flagship import runner
from clipnet.flagship.runner import STEP_NAMES, Step, film_steps, run_film, wrapped
from tools.flagship import film

ROOT = Path(__file__).resolve().parents[1]
ALL_STEPS = ["voice", "plan", "check", "types", "render", "mix", "shorts", "qa", "row"]
NEEDS = {"voice": 10, "plan": 0, "check": 0, "types": 0, "render": 14, "mix": 0, "shorts": 14, "qa": 0,
         "row": 0}


@pytest.fixture
def root(tmp_path):
    films = tmp_path / "root/video/src/brands/orbit/films/ep05"
    films.mkdir(parents=True)
    film_json = {"composition": "Orbit-ep05", "shape": "floor"}
    (films / "film.json").write_text(json.dumps(film_json), encoding="utf-8")
    docs = tmp_path / "root/docs/episodes"
    docs.mkdir(parents=True)
    for name in ("2026-12-01", "2026-12-09"):
        (docs / f"{name}-orbit-ep05-performance.md").write_text("x", encoding="utf-8")
    (docs / "2026-12-20-orbit-ep06-performance.md").write_text("x", encoding="utf-8")
    return tmp_path / "root"


@pytest.fixture
def var(tmp_path):
    return tmp_path / "var"


@pytest.fixture
def steps(root, var):
    return film_steps("orbit", "ep05", "floor", root, var)


@pytest.fixture
def ep(var):
    path = var / "episodes/orbit-ep05"
    path.mkdir(parents=True)
    return path


def fake_run(seen, fail=None, rc=1, calls=None):
    """A stand-in for subprocess.run that learns the step name from the log file it is given."""
    def run(cmd, **kw):
        step = Path(kw["stdout"].name).name.split("-")[0]
        seen.append(step)
        if calls is not None:
            calls.append((step, cmd, kw))
        return SimpleNamespace(returncode=rc if step == fail else 0)
    return run


def state_of(ep):
    return json.loads((ep / "state.json").read_text())


def no_alert(*_args):
    return None


def test_stops_at_the_first_failure_and_alerts(ep, steps):
    seen, alerts = [], []
    rc = run_film(steps, ep, None, run=fake_run(seen, fail="render"),
                  alert=lambda t, m: alerts.append((t, m)))
    assert rc != 0 and seen == ["voice", "plan", "check", "types", "render"]
    assert json.loads((ep / "state.json").read_text())["render"]["status"] == "failed"
    assert alerts and "@" not in alerts[0][1] and "http" not in alerts[0][1]
    assert alerts[0][1] == "orbit-ep05: render failed (exit 1)"


def test_outputs_are_deleted_before_a_step_runs(ep, steps):
    (ep / "render").mkdir()
    (ep / "render/picture.mp4").write_bytes(b"old")
    run_film(steps, ep, "render", run=fake_run([], fail="render"), alert=lambda *a: None)
    assert not (ep / "render/picture.mp4").exists()    # a failed render leaves nothing for the mix to read


def test_stale_running_step_restarts(ep, steps):                     # Review Focus 2
    stale = {"voice": {"status": "ok"}, "plan": {"status": "running", "pid": 999999}}
    (ep / "state.json").write_text(json.dumps(stale))
    seen = []
    run_film(steps, ep, None, run=fake_run(seen), alert=lambda *a: None)
    assert seen[0] == "plan"


def test_logs_are_never_overwritten(ep, steps):
    for _ in range(2):
        run_film(steps, ep, "plan", run=fake_run([]), alert=lambda *a: None)
    assert len(list((ep / "logs").glob("plan-*.log"))) == 2


def test_heavy_step_runs_under_the_lease(steps):
    render = next(s for s in steps if s.name == "render")
    lease = str(ROOT / "tools/gpu_lease.py")
    assert wrapped(render)[:6] == (sys.executable, "-I", lease, "--holder", "film-orbit-ep05-render",
                                   "--need-gb")


def holder_of(step: Step) -> str:
    cmd = wrapped(step)
    return cmd[cmd.index("--holder") + 1]


def test_each_film_and_each_heavy_step_has_its_own_lease_holder(root, var, steps):
    films = root / "video/src/brands/orbit/films/ep06"
    films.mkdir(parents=True)
    (films / "film.json").write_text(json.dumps({"composition": "Orbit-ep06"}), encoding="utf-8")
    other = {s.name: s for s in film_steps("orbit", "ep06", "floor", root, var)}
    mine = {s.name: s for s in steps}

    assert holder_of(mine["render"]) == "film-orbit-ep05-render"
    assert holder_of(other["render"]) == "film-orbit-ep06-render"
    heavy = [holder_of(s) for s in steps if s.need_gb > 0]
    assert heavy == [f"film-orbit-ep05-{name}" for name in ("voice", "render", "shorts")]


def test_wrapped_is_the_plain_command_for_light_steps_and_adds_the_lease_for_heavy_ones(steps):
    by_name = {s.name: s for s in steps}
    assert wrapped(by_name["plan"]) == by_name["plan"].cmd
    heavy = wrapped(by_name["voice"])
    assert heavy[6:8] == ("10", "--") and heavy[8:] == by_name["voice"].cmd


def test_a_finished_run_resumes_at_the_first_step_that_is_not_ok(ep, steps):
    done = {n: {"status": "ok"} for n in ("voice", "plan")}
    (ep / "state.json").write_text(json.dumps(done))
    seen = []
    assert run_film(steps, ep, None, run=fake_run(seen), alert=no_alert) == 0
    assert seen == ALL_STEPS[2:]
    assert all(v["status"] == "ok" for v in state_of(ep).values())


def test_from_reruns_that_step_and_everything_after_it_whatever_the_state_says(ep, steps):
    (ep / "state.json").write_text(json.dumps({n: {"status": "ok"} for n in ALL_STEPS}))
    seen = []
    run_film(steps, ep, "render", run=fake_run(seen), alert=no_alert)
    assert seen == ["render", "mix", "shorts", "qa", "row"]


def test_an_unknown_from_step_is_refused(ep, steps):
    with pytest.raises(ValueError, match="nope"):
        run_film(steps, ep, "nope", run=fake_run([]), alert=no_alert)


def test_a_live_runner_owns_the_film(ep, steps, monkeypatch, capsys):
    monkeypatch.setattr(runner, "pid_alive", lambda pid, started: pid == 4242)
    text = json.dumps({"voice": {"status": "ok"}, "plan": {"status": "running", "pid": 4242}})
    (ep / "state.json").write_text(text)
    seen, alerts = [], []

    rc = run_film(steps, ep, None, run=fake_run(seen), alert=lambda t, m: alerts.append(m))

    assert rc == 3 and seen == [] and alerts == []
    assert capsys.readouterr().out.strip() == "orbit-ep05: plan is already running (pid 4242)"
    assert (ep / "state.json").read_text() == text


def test_exit_75_from_a_leased_step_waits_instead_of_failing(ep, steps):
    seen, alerts = [], []
    rc = run_film(steps, ep, None, run=fake_run(seen, fail="render", rc=75),
                  alert=lambda t, m: alerts.append(m))
    assert rc == 75 and seen[-1] == "render"
    assert state_of(ep)["render"]["status"] == "waiting"
    assert alerts == ["orbit-ep05: render waiting for memory"]

    again = []
    assert run_film(steps, ep, None, run=fake_run(again), alert=no_alert) == 0
    assert again == ["render", "mix", "shorts", "qa", "row"]


def test_exit_75_from_a_step_without_the_lease_is_a_failure(ep, steps):
    alerts = []
    rc = run_film(steps, ep, None, run=fake_run([], fail="check", rc=75), alert=lambda t, m: alerts.append(m))
    assert rc == 75 and state_of(ep)["check"]["status"] == "failed"
    assert alerts == ["orbit-ep05: check failed (exit 75)"]


def test_an_alert_that_raises_never_changes_the_exit_code(ep, steps):
    def broken(title, message):
        raise RuntimeError("phone is off")

    rc = run_film(steps, ep, None, run=fake_run([], fail="types", rc=7), alert=broken)
    assert rc == 7 and state_of(ep)["types"]["status"] == "failed"
    log = Path(state_of(ep)["types"]["log"]).read_text()
    assert "alert not sent" in log and "phone is off" in log


def test_an_alert_that_cannot_be_sent_is_printed_instead(ep, steps, capsys):
    def broken(title, message):
        raise RuntimeError("phone is off")

    run_film(steps, ep, None, run=fake_run([], fail="types", rc=7), alert=broken)

    assert "orbit-ep05: types failed (exit 7)" in capsys.readouterr().out


def test_state_is_valid_and_says_running_before_the_command_starts(ep, steps):
    seen_states = []

    def run(cmd, **kw):
        seen_states.append(state_of(ep))
        return SimpleNamespace(returncode=0)

    run_film(steps[:2], ep, None, run=run, alert=no_alert)

    first = seen_states[0]["voice"]
    assert first["status"] == "running" and first["pid"] == os.getpid()
    assert first["started"] and first["ended"] is None
    assert Path(first["log"]).parent == ep / "logs"
    assert seen_states[1]["voice"]["status"] == "ok" and seen_states[1]["voice"]["rc"] == 0
    assert seen_states[1]["plan"]["status"] == "running"
    assert not list(ep.glob("*.tmp"))
    assert state_of(ep)["plan"]["ended"].endswith("+00:00")


def test_the_log_starts_with_the_exact_command_and_takes_both_streams(ep, steps):
    calls = []
    run_film(steps, ep, "voice", run=fake_run([], fail="plan", calls=calls), alert=no_alert)
    step, cmd, kw = calls[0]
    log = Path(state_of(ep)["voice"]["log"])
    assert log.read_text().splitlines()[0] == subprocess.list2cmdline(cmd)
    assert cmd == wrapped(steps[0]) and kw["stderr"] == subprocess.STDOUT and kw["stdout"].name == str(log)


def test_a_command_that_cannot_start_is_a_failed_step(ep, steps):
    def run(cmd, **kw):
        raise FileNotFoundError("npx.cmd")

    alerts = []
    rc = run_film(steps[:1], ep, None, run=run, alert=lambda t, m: alerts.append(m))
    assert rc != 0 and state_of(ep)["voice"]["status"] == "failed"
    assert "npx.cmd" in Path(state_of(ep)["voice"]["log"]).read_text() and alerts


def test_cwd_and_env_reach_the_command(ep, steps):
    calls = []
    run_film(steps, ep, "check", run=fake_run([], fail="types", calls=calls), alert=no_alert,
             env={"TEMP": "t"})
    assert calls[0][2]["cwd"] == steps[2].cwd and calls[0][2]["env"] == {"TEMP": "t"}


def test_a_corrupt_state_file_stops_the_run_and_is_left_alone(ep, steps, capsys):
    (ep / "state.json").write_text("{not json")
    seen = []
    assert run_film(steps, ep, None, run=fake_run(seen), alert=no_alert) == 2
    assert seen == [] and (ep / "state.json").read_text() == "{not json"
    out = capsys.readouterr()
    assert len((out.out + out.err).strip().splitlines()) == 1 and "state.json" in out.out + out.err


def test_the_steps_come_in_order_with_their_memory_needs(steps, root, var):
    assert [s.name for s in steps] == ALL_STEPS == list(STEP_NAMES)
    assert {s.name: s.need_gb for s in steps} == NEEDS
    by_name = {s.name: s for s in steps}
    d = str(var / "episodes/orbit-ep05")
    py = (sys.executable, "-I")
    script = str(root / "docs/episodes/2026-12-09-orbit-ep05-performance.md")
    assert by_name["voice"].cmd == (
        *py, str(root / "tools/pilot/perform.py"), script, d, "--takes", "5", "--reference",
        str(var / "voices/orbit/reference.wav"))
    assert by_name["plan"].cmd == (*py, str(root / "tools/flagship/plan_film.py"), "orbit", "ep05")
    picture, final = str(Path(d) / "render/picture.mp4"), str(Path(d) / "render/ep05.mp4")
    assert by_name["qa"].cmd == (*py, str(root / "tools/flagship/qa_gate.py"), d, "--shape", "floor",
                                 "--video", final)
    assert by_name["row"].cmd == (*py, str(root / "tools/flagship/row_gate.py"), "orbit", "ep05")
    assert by_name["mix"].cmd[2:] == (str(root / "tools/flagship/mix_episode.py"), d, picture, final)
    assert by_name["shorts"].cmd[2:] == (str(root / "tools/flagship/shorts.py"), d, final, "orbit-ep05",
                                         "Orbit-ep05")


def test_the_video_steps_run_in_the_video_folder_with_the_exact_flags(steps, root, var):
    npx = "npx.cmd" if os.name == "nt" else "npx"
    by_name = {s.name: s for s in steps}
    d = var / "episodes/orbit-ep05"
    assert by_name["check"].cmd == (npx, "vitest", "run", "src/brands/orbit", "src/kit")
    assert by_name["types"].cmd[2:] == (str(root / "tools/flagship/types_gate.py"), "orbit")
    assert by_name["render"].cmd == (
        npx, "remotion", "render", "src/styleframes/index.ts", "Orbit-ep05", str(d / "render/picture.mp4"),
        "--codec=h264", "--crf=17", "--muted", "--gl=angle", "--concurrency=6", "--timeout=180000")
    for name in ("check", "render"):
        assert by_name[name].cwd == root / "video"
    assert by_name["plan"].cwd is None


def test_outputs_are_only_the_final_files_inside_the_episode_folder(steps, var):
    d = var / "episodes/orbit-ep05"
    outputs = {s.name: s.outputs for s in steps}
    assert outputs["render"] == (d / "render/picture.mp4",)
    assert outputs["mix"] == (d / "render/ep05.mp4", d / "render/mix.log")
    assert outputs["shorts"] == (d / "render/shorts.log",)
    assert outputs["qa"] == (d / "render/qa.json",)
    for paths in outputs.values():
        assert all(p.is_relative_to(d) and p.suffix for p in paths)


# The lines the two tools print: tools/flagship/mix_episode.py:68 and tools/flagship/shorts.py:48.
MIX_LINE = "music {:.1f} dB under the voice in the phone band (gate 9-16)\n"
SHORT_LINE = "short-{} music {:.1f} dB under the voice\n"


def talking_run(seen, mix_db=11.5, short_dbs=(11.2, 12.0, 10.4), fail=None):
    """A fake run whose mix and shorts steps print what the real tools print into the step's log."""
    def run(cmd, **kw):
        log = kw["stdout"]
        step = Path(log.name).name.split("-")[0]
        seen.append(step)
        if step == "mix":
            log.write(MIX_LINE.format(mix_db))
        elif step == "shorts":
            log.write("".join(SHORT_LINE.format(n, db) for n, db in enumerate(short_dbs, 1)))
        return SimpleNamespace(returncode=1 if step == fail else 0)
    return run


def test_the_runner_writes_the_mix_and_shorts_logs_the_quality_gate_reads(ep, steps):
    from tools.flagship import qa_gate

    assert run_film(steps, ep, None, run=talking_run([]), alert=no_alert) == 0

    assert MIX_LINE.format(11.5) in (ep / "render/mix.log").read_text(encoding="utf-8")
    assert (ep / "render/shorts.log").read_text(encoding="utf-8").count(" music ") == 3
    results = qa_gate.music_results(ep, 3)
    assert results and all(ok for ok, _ in results), results


def test_a_rerun_from_mix_replaces_the_mix_log(ep, steps):
    run_film(steps, ep, None, run=talking_run([]), alert=no_alert)
    assert run_film(steps, ep, "mix", run=talking_run([], mix_db=12.5), alert=no_alert) == 0
    text = (ep / "render/mix.log").read_text(encoding="utf-8")
    assert MIX_LINE.format(12.5) in text and MIX_LINE.format(11.5) not in text
    assert not list((ep / "render").glob("*.tmp"))


def test_a_failed_mix_leaves_no_mix_log(ep, steps):
    (ep / "render").mkdir()
    (ep / "render/mix.log").write_text(MIX_LINE.format(11.5), encoding="utf-8")    # from an earlier run
    seen = []
    assert run_film(steps, ep, "mix", run=talking_run(seen, fail="mix"), alert=no_alert) == 1
    assert seen == ["mix"] and not (ep / "render/mix.log").exists()


def test_a_log_that_cannot_be_copied_fails_the_step_and_alerts(ep, steps, monkeypatch):
    real_replace = os.replace

    def replace(src, dst):
        if Path(dst).name == "mix.log":
            raise PermissionError("mix.log is open in an editor")
        return real_replace(src, dst)

    monkeypatch.setattr(runner.os, "replace", replace)
    seen, alerts = [], []

    rc = run_film(steps, ep, "mix", run=talking_run(seen), alert=lambda t, m: alerts.append(m))

    assert rc == 1 and seen == ["mix"]
    assert alerts == ["orbit-ep05: mix failed (OSError)"]
    entry = state_of(ep)["mix"]
    assert entry["status"] == "failed" and entry["rc"] == 1
    assert "could not be copied" in Path(entry["log"]).read_text(encoding="utf-8")
    assert not (ep / "render/mix.log").exists() and not list((ep / "render").glob("*.tmp"))


@pytest.mark.parametrize("breakage, text", [
    ("no_film", "film.json"), ("bad_json", "film.json"), ("no_composition", "composition"),
    ("empty_composition", "composition"), ("no_script", "performance.md"), ("shape", "nope")])
def test_film_steps_refuses_what_it_cannot_build_and_names_the_path(root, var, breakage, text):
    film_json = root / "video/src/brands/orbit/films/ep05/film.json"
    shape = "floor"
    if breakage == "no_film":
        film_json.unlink()
    elif breakage == "bad_json":
        film_json.write_text("{", encoding="utf-8")
    elif breakage == "no_composition":
        film_json.write_text("{}", encoding="utf-8")
    elif breakage == "empty_composition":
        film_json.write_text('{"composition": ""}', encoding="utf-8")
    elif breakage == "no_script":
        for script in (root / "docs/episodes").glob("*ep05*"):
            script.unlink()
    else:
        shape = "nope"
    with pytest.raises(ValueError, match=text):
        film_steps("orbit", "ep05", shape, root, var)


def test_the_cli_sets_temp_and_runs_the_film(root, var, capsys):
    calls = []
    rc = film.main(["orbit", "ep05", "--from", "render"], run=fake_run([], calls=calls), alert=no_alert,
                   root=root, environ={"CLIPNET_VAR": str(var), "KEEP": "me"})
    assert rc == 0 and [c[0] for c in calls] == ["render", "mix", "shorts", "qa", "row"]
    env = calls[0][2]["env"]
    assert env["TEMP"] == env["TMP"] == str(var / "tmp") and env["KEEP"] == "me" and (var / "tmp").is_dir()
    assert (var / "episodes/orbit-ep05/state.json").exists()


def test_the_cli_uses_var_under_the_root_without_the_env_variable(root):
    calls = []
    film.main(["orbit", "ep05", "--from", "row"], run=fake_run([], calls=calls), alert=no_alert, root=root,
              environ={})
    assert (root / "var/episodes/orbit-ep05/state.json").exists()
    assert calls[0][2]["env"]["TEMP"] == str(root / "var/tmp")


def test_the_cli_prints_one_line_and_returns_2_for_a_film_it_cannot_build(root, var, capsys):
    (root / "video/src/brands/orbit/films/ep05/film.json").unlink()
    rc = film.main(["orbit", "ep05"], run=fake_run([]), alert=no_alert, root=root,
                   environ={"CLIPNET_VAR": str(var)})
    assert rc == 2
    assert len(capsys.readouterr().out.strip().splitlines()) == 1


def qa_shape(calls) -> str:
    cmd = next(c[1] for c in calls if c[0] == "qa")
    return cmd[cmd.index("--shape") + 1]


def set_film_shape(root, shape) -> None:
    path = root / "video/src/brands/orbit/films/ep05/film.json"
    path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "shape": shape}),
                    encoding="utf-8")


# `legacy` is refused for a new film (only LEGACY_FILMS may): see test_flagship_legacy_films.py
@pytest.mark.parametrize("shape", ["floor", "spotlight"])
def test_the_cli_takes_the_shape_from_film_json(root, var, shape):
    set_film_shape(root, shape)
    calls = []
    rc = film.main(["orbit", "ep05", "--from", "qa"], run=fake_run([], calls=calls), alert=no_alert,
                   root=root, environ={"CLIPNET_VAR": str(var)})
    assert rc == 0 and qa_shape(calls) == shape


def test_the_cli_accepts_a_shape_that_matches_film_json(root, var):
    calls = []
    rc = film.main(["orbit", "ep05", "--from", "qa", "--shape", "floor"], run=fake_run([], calls=calls),
                   alert=no_alert, root=root, environ={"CLIPNET_VAR": str(var)})
    assert rc == 0 and qa_shape(calls) == "floor"


def test_the_cli_refuses_a_shape_that_differs_from_film_json(root, var, capsys):
    seen = []
    rc = film.main(["orbit", "ep05", "--shape", "spotlight"], run=fake_run(seen), alert=no_alert,
                   root=root, environ={"CLIPNET_VAR": str(var)})
    out = capsys.readouterr().out.strip().splitlines()
    assert rc == 2 and seen == [] and len(out) == 1
    assert "spotlight" in out[0] and "floor" in out[0]


@pytest.mark.parametrize("film_json", [{"composition": "Orbit-ep05"}, {"shape": "huge"}, [1]])
def test_the_cli_refuses_a_film_json_without_a_known_shape(root, var, capsys, film_json):
    path = root / "video/src/brands/orbit/films/ep05/film.json"
    path.write_text(json.dumps(film_json), encoding="utf-8")
    rc = film.main(["orbit", "ep05"], run=fake_run([]), alert=no_alert, root=root,
                   environ={"CLIPNET_VAR": str(var)})
    out = capsys.readouterr().out.strip().splitlines()
    assert rc == 2 and len(out) == 1 and "shape" in out[0]


def test_film_shape_is_none_without_a_film_json_or_with_names_that_cannot_be_a_film(root):
    assert runner.film_shape(root, "orbit", "ep05") == "floor"
    assert runner.film_shape(root, "orbit", "ep99") is None
    assert runner.film_shape(root, "", "ep05") is None and runner.film_shape(root, "orbit", "..") is None


def test_the_cli_refuses_an_unknown_step_name(root, var):
    with pytest.raises(SystemExit) as stop:
        film.main(["orbit", "ep05", "--from", "nope"], run=fake_run([]), alert=no_alert, root=root,
                  environ={})
    assert stop.value.code == 2


def test_step_is_a_frozen_value(steps):
    with pytest.raises(AttributeError):
        steps[0].name = "other"
    assert isinstance(steps[0], Step)


def test_the_waiting_exit_code_is_the_one_the_lease_uses():
    from tools.gpu_lease import NO_MEMORY_EXIT
    assert runner.NO_MEMORY_EXIT == NO_MEMORY_EXIT


def bundle_run(seen, broken_for, text="Error: Module build failed: films/ep07/Ep07.tsx:61:24\n"):
    """The render fails `broken_for` times, writing `text` into the log it was given, then works."""
    def run(cmd, **kw):
        step = Path(kw["stdout"].name).name.split("-")[0]
        seen.append(step)
        if step == "render" and seen.count("render") <= broken_for:
            kw["stdout"].write(text)
            kw["stdout"].flush()
            return SimpleNamespace(returncode=1)
        return SimpleNamespace(returncode=0)
    return run


def test_a_half_saved_file_of_another_film_is_waited_out(ep, steps, monkeypatch):
    """Every film shares one bundle, and a builder's unfinished edit stopped another film's render."""
    monkeypatch.setattr(runner, "BUNDLE_WAIT_S", 0)
    seen = []
    assert run_film(steps, ep, "render", run=bundle_run(seen, 2), alert=no_alert) == 0
    assert seen.count("render") == 3
    assert "does not compile" in Path(state_of(ep)["render"]["log"]).read_text(encoding="utf-8")


def test_a_file_that_stays_broken_still_fails_the_step(ep, steps, monkeypatch):
    monkeypatch.setattr(runner, "BUNDLE_WAIT_S", 0)
    seen = []
    assert run_film(steps, ep, "render", run=bundle_run(seen, 99), alert=no_alert) == 1
    assert seen.count("render") == runner.BUNDLE_TRIES


def test_any_other_render_failure_is_not_repeated(ep, steps, monkeypatch):
    monkeypatch.setattr(runner, "BUNDLE_WAIT_S", 0)
    seen = []
    assert run_film(steps, ep, "render", run=bundle_run(seen, 99, "Error: delayRender timed out\n"), alert=no_alert) == 1
    assert seen.count("render") == 1
