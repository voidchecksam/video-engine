"""tools/quiet.py: a check prints its last lines and keeps the rest in a file."""
import sys

from tools import quiet


def go(tmp_path, code, *args):
    lines = []
    rc = quiet.main([*args, "--", sys.executable, "-I", "-c", code], logs=tmp_path, say=lines.append)
    return rc, "\n".join(lines)


def test_only_the_last_lines_are_printed_and_the_log_has_them_all(tmp_path):
    rc, out = go(tmp_path, "[print('line', i) for i in range(500)]", "--name", "many")
    assert rc == 0 and "line 499" in out and "line 100\n" not in out
    assert len(out.splitlines()) <= quiet.LINES + 1
    assert "line 0" in (tmp_path / "many.log").read_text()


def test_the_exit_code_of_the_check_is_kept(tmp_path):
    rc, out = go(tmp_path, "import sys; print('bad', file=sys.stderr); sys.exit(3)")
    assert rc == 3 and "bad" in out and "exit 3" in out


def test_a_failure_shows_the_lines_that_name_it_even_when_they_are_early(tmp_path):
    rc, out = go(tmp_path, "print('FAILED test_x - boom'); [print('.') for _ in range(300)]; raise SystemExit(1)")
    assert rc == 1 and "FAILED test_x - boom" in out


def test_one_endless_line_is_cut(tmp_path):
    assert len(go(tmp_path, "print('x' * 90000)")[1]) < 1000


def test_colour_codes_are_dropped(tmp_path):
    assert "\x1b" not in go(tmp_path, "print('\\x1b[31mred\\x1b[0m')")[1]


def test_a_command_that_does_not_exist_is_said_plainly(tmp_path):
    lines = []
    assert quiet.main(["--", "no-such-program-here"], logs=tmp_path, say=lines.append) == 127
    assert "no-such-program-here" in lines[-1]
