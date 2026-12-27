"""tools/stills.py: one command waits for the card, renders the sheets and says where they are."""
import json

import pytest

from tools import stills


class World:
    """The clock, and a render that ends after `takes` seconds and writes `text` to its log."""

    def __init__(self, tmp_path):
        self.now, self.takes, self.text, self.started, self.dir = 1000.0, 30.0, "out/A.jpg: 1 2\n", [], tmp_path
        self.jobs = tmp_path / "jobs.json"
        self.jobs.write_text(json.dumps({"A": [1, 2]}))

    def sleep(self, seconds):
        self.now += seconds
        self._finish()

    def _finish(self):
        if self.started and self.now >= self.started[-1][0] + self.takes:
            self.started[-1][1].write_text(self.text)

    def start(self, cmd, log, cwd, env=None):
        log.parent.mkdir(parents=True, exist_ok=True)
        log.write_text("waiting for the lease held by film-willow-ep07-render:12\n")
        self.started.append((self.now, log, cmd))
        return 500 + len(self.started)

    def alive(self, pid, started=None):
        return self.now < self.started[pid - 501][0] + self.takes

    def go(self, *args, who="willow-builder"):
        lines = []
        rc = stills.main(["--who", who, str(self.jobs), str(self.dir / "out"), *args], start=self.start, alive=self.alive,
                         now=lambda: self.now, sleep=self.sleep, say=lines.append, state_dir=self.dir / "state")
        return rc, "\n".join(lines)


@pytest.fixture
def world(tmp_path):
    return World(tmp_path)


def test_it_blocks_until_the_sheets_are_there(world):
    rc, out = world.go()
    assert rc == 0 and out.startswith("READY") and "out/A.jpg: 1 2" in out and "waiting for" not in out


def test_the_render_goes_through_the_lease_with_the_memory_guard(world):
    world.go("--cols", "3")
    cmd = " ".join(world.started[0][2])
    assert "gpu_lease.py --holder stills-willow-builder --need-gb 8 -- node scripts/stillsbatch.mjs" in cmd and cmd.endswith(" 3 0.4")


def test_a_failed_sheet_is_reported_with_the_good_ones(world):
    world.jobs.write_text(json.dumps({"A": [1], "B": [2]}))
    world.text = "out/A.jpg: 1\nB: FAILED no such composition\n"
    rc, out = world.go()
    assert rc == 1 and out.startswith("FAILED") and "out/A.jpg" in out and "B: FAILED" in out


def test_a_render_that_died_without_a_word_is_a_failure(world):
    world.text = "Error: Cannot find module x\n"
    rc, out = world.go()
    assert rc == 1 and "Cannot find module" in out


def test_a_long_queue_comes_back_before_the_shell_limit_and_the_same_call_carries_on(world):
    world.takes = 900
    rc, out = world.go()
    assert rc == 0 and out.startswith("NOT YET") and "film-willow-ep07-render" in out
    assert world.now - 1000 <= stills.LONGEST_S < 600
    rc, out = world.go()
    assert rc == 0 and out.startswith("READY") and len(world.started) == 1


def test_sheets_that_finished_between_two_calls_are_handed_over_not_drawn_again(world):
    world.takes = 700
    world.go()
    world.sleep(500)
    assert world.go()[1].startswith("READY") and len(world.started) == 1
    world.go()
    assert len(world.started) == 2


def test_other_frames_under_the_same_name_wait_for_the_first_batch(world):
    world.takes = 900
    world.go()
    world.jobs.write_text(json.dumps({"A": [9]}))
    rc, out = world.go()
    assert rc == 2 and "still" in out and len(world.started) == 1


def test_changed_frames_after_the_first_batch_ended_are_drawn(world):
    world.takes = 700
    world.go()
    world.sleep(500)
    world.jobs.write_text(json.dumps({"A": [9]}))
    world.go()
    assert len(world.started) == 2


def test_a_missing_jobs_file_starts_nothing(world):
    world.jobs.unlink()
    assert world.go()[0] == 2 and not world.started
