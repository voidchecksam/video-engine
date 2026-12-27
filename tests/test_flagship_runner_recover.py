"""The film runner after a crash or a reboot: reused pids, errors in a step, unsafe names, the lease."""
import importlib.util
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psutil
import pytest

from clipnet.flagship import runner
from clipnet.flagship.runner import film_steps, pid_alive, run_film, wrapped
from tests.test_flagship_runner import ROOT, ep, fake_run, no_alert, root, state_of, steps, var  # noqa: F401

STARTED = datetime(2026, 12, 9, 12, 0, 0, tzinfo=UTC)


def fake_process(created, error=None):
    """A psutil.Process stand-in whose create_time is `created` (aware datetime) or whose lookup raises."""
    class Process:
        def __init__(self, pid):
            if error is not None:
                raise error(pid)

        def create_time(self):
            return created.timestamp()

    return Process


def running_state(ep, pid=4242):
    entry = {"status": "running", "pid": pid, "started": STARTED.isoformat()}
    (ep / "state.json").write_text(json.dumps({"voice": {"status": "ok"}, "plan": entry}))


def test_a_pid_taken_by_a_newer_process_is_not_the_runner(ep, steps, monkeypatch):
    monkeypatch.setattr(runner.psutil, "Process", fake_process(STARTED + timedelta(hours=1)))
    running_state(ep)
    seen = []
    assert run_film(steps, ep, None, run=fake_run(seen), alert=no_alert) == 0
    assert seen[0] == "plan"


def test_a_process_older_than_the_entry_still_owns_the_film(ep, steps, monkeypatch, capsys):
    monkeypatch.setattr(runner.psutil, "Process", fake_process(STARTED - timedelta(minutes=30)))
    running_state(ep)
    seen = []
    assert run_film(steps, ep, None, run=fake_run(seen), alert=no_alert) == 3
    assert seen == [] and "plan is already running (pid 4242)" in capsys.readouterr().out


@pytest.mark.parametrize("offset_s, alive", [(0, True), (5, True), (6, False), (3600, False), (-3600, True)])
def test_pid_alive_allows_five_seconds_of_slack(monkeypatch, offset_s, alive):
    monkeypatch.setattr(runner.psutil, "Process", fake_process(STARTED + timedelta(seconds=offset_s)))
    assert pid_alive(4242, STARTED.isoformat()) is alive


def test_pid_alive_says_no_when_the_process_is_gone(monkeypatch):
    monkeypatch.setattr(runner.psutil, "Process", fake_process(STARTED, psutil.NoSuchProcess))
    assert pid_alive(4242, STARTED.isoformat()) is False


def test_pid_alive_says_yes_when_the_create_time_cannot_be_read(monkeypatch):
    monkeypatch.setattr(runner.psutil, "Process", fake_process(STARTED, psutil.AccessDenied))
    assert pid_alive(4242, STARTED.isoformat()) is True


@pytest.mark.parametrize("started", [None, "", "not a time", "2026-12-09T12:00:00"])
def test_pid_alive_without_a_usable_start_time_is_bare_existence(monkeypatch, started):
    monkeypatch.setattr(runner.psutil, "Process", fake_process(STARTED + timedelta(days=9)))
    assert pid_alive(4242, started) is True
    monkeypatch.setattr(runner.psutil, "Process", fake_process(STARTED, psutil.NoSuchProcess))
    assert pid_alive(4242, started) is False


def test_an_output_that_cannot_be_deleted_fails_the_step_and_alerts(ep, steps, monkeypatch, capsys):
    real_unlink = Path.unlink

    def unlink(self, *args, **kwargs):
        if self.name == "picture.mp4":
            raise PermissionError(r"C:\private\picture.mp4 is open in a player")
        return real_unlink(self, *args, **kwargs)

    monkeypatch.setattr(Path, "unlink", unlink)
    seen, alerts = [], []

    rc = run_film(steps, ep, "render", run=fake_run(seen), alert=lambda t, m: alerts.append(m))

    assert rc == 1 and seen == []
    assert alerts == ["orbit-ep05: render failed (PermissionError)"]
    entry = state_of(ep)["render"]
    assert entry["status"] == "failed" and entry["rc"] == 1 and entry["ended"]
    assert "PermissionError" in Path(entry["log"]).read_text()


def test_an_error_from_the_launch_fails_the_step_without_leaking_its_message(ep, steps):
    def run(cmd, **kw):
        raise ValueError(r"bad path C:\private\x http://example.test")

    seen, alerts = [], []
    rc = run_film(steps, ep, "plan", run=run, alert=lambda t, m: alerts.append((t, m)))

    assert rc == 1 and alerts == [("film runner", "orbit-ep05: plan failed (ValueError)")]
    assert state_of(ep)["plan"]["status"] == "failed" and "check" not in state_of(ep)
    assert "bad path" in Path(state_of(ep)["plan"]["log"]).read_text()


def test_an_error_before_the_log_exists_goes_to_stderr(ep, steps, monkeypatch, capsys):
    def no_log(*args):
        raise OSError("disk full")

    monkeypatch.setattr(runner, "_open_log", no_log)
    alerts = []

    rc = run_film(steps, ep, "plan", run=fake_run([]), alert=lambda t, m: alerts.append(m))

    assert rc == 1 and alerts == ["orbit-ep05: plan failed (OSError)"]
    assert "disk full" in capsys.readouterr().err
    assert state_of(ep)["plan"]["status"] == "failed" and state_of(ep)["plan"]["log"] is None


def test_an_interrupt_propagates_but_never_leaves_the_step_running(ep, steps):
    def run(cmd, **kw):
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run_film(steps, ep, "plan", run=run, alert=no_alert)

    entry = state_of(ep)["plan"]
    assert entry["status"] == "failed" and entry["rc"] == 1 and entry["ended"]


@pytest.mark.parametrize("brand, ep_name", [
    ("..", "ep05"), ("orbit", ".."), ("a/b", "ep05"), ("orbit", "ep/05"), ("a\\b", "ep05"),
    ("", "ep05"), ("orbit", ""), ("map error", "ep05"), ("orbit", "ep05\n")])
def test_film_steps_refuses_names_that_could_leave_the_episode_folder(root, var, brand, ep_name):
    with pytest.raises(ValueError, match="must be letters"):
        film_steps(brand, ep_name, "floor", root, var)


def test_the_lease_cli_reads_back_the_heavy_command_it_is_given(steps):
    spec = importlib.util.spec_from_file_location("gpu_lease_probe", ROOT / "tools/gpu_lease.py")
    lease = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(lease)
    render = next(s for s in steps if s.name == "render")

    args = lease._parse_args(list(wrapped(render)[3:]))

    assert args.holder == "film-orbit-ep05-render" and args.need_gb == 14.0
    assert args.cmd == list(render.cmd)


def test_an_alert_error_without_a_log_goes_to_stderr_not_a_file(ep, steps, monkeypatch, capsys, tmp_path):
    def no_log(*args):
        raise OSError("disk full")

    def broken(title, message):
        raise RuntimeError("phone is off")

    monkeypatch.setattr(runner, "_open_log", no_log)
    cwd = tmp_path / "elsewhere"
    cwd.mkdir()
    monkeypatch.chdir(cwd)

    assert run_film(steps, ep, "plan", run=fake_run([]), alert=broken) == 1

    assert "phone is off" in capsys.readouterr().err and not list(cwd.iterdir())
