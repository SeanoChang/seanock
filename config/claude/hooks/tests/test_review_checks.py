"""Tests for review-checks.py, the one command that runs the floor guard and the comment check.

Run: PYTHONDONTWRITEBYTECODE=1 python3 -m pytest config/claude/hooks/tests/test_review_checks.py -q -p no:cacheprovider

Three kinds of test:

- Real repos. Each builds a git repo in a temp directory and runs the command
  as a process with `python3 -I`, with the real floor guard and comment check
  beside it. Nothing is faked.
- Stand-in checks. The command is copied to a temp folder beside two small
  scripts that print and exit as a test tells them. This is how a check that
  crashes, hangs, lies or moves HEAD is reached.
- A second version of the rule that reads an exit code and an output, written
  here by cases and sharing no code with the command, compared with it on
  random outputs.

REVIEW_CHECKS_UNDER_TEST names another copy of the script to test (a mutant).
The real-repo tests then need the two checks beside that copy.
"""
import importlib.util
import json
import os
import random
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HOOKS = Path(__file__).resolve().parent.parent
COMMAND = Path(os.environ.get("REVIEW_CHECKS_UNDER_TEST") or HOOKS / "review-checks.py")
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
       "-c", "init.defaultBranch=main", "-c", "commit.gpgsign=false",
       "-c", "core.hooksPath=/dev/null", "-c", "advice.detachedHead=false",
       "-c", "core.autocrlf=false", "-c", "maintenance.auto=false", "-c", "gc.auto=0"]
RESULT = re.compile(r"review-checks: floor=(clean|hits|not-run) comments=(clean|hits|not-run|no-base) "
                    r"sha=([0-9a-f]{40}|unknown)")

FLOOR = ("floor-guard: clean", "floor-guard: summary ")
COMMENTS = ("comment-check: clean", "comment-check: summary ")


def git(repo, *args, check=True):
    return subprocess.run(GIT + ["-C", str(repo), *args], check=check, capture_output=True, timeout=60)


def put(repo, rel, text):
    path = Path(repo) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def head(repo):
    return git(repo, "rev-parse", "HEAD").stdout.decode().strip()


def run(repo, *args, command=COMMAND, timeout=120):
    """Run the command. Return (exit code, stdout lines, the parsed result line or None)."""
    proc = subprocess.run([sys.executable, "-I", str(command), "--repo", str(repo), *args],
                          capture_output=True, timeout=timeout)
    lines = proc.stdout.decode("utf-8").split("\n")
    assert lines[-1] == "", "the output must end with a line end"
    lines = lines[:-1]
    result = RESULT.fullmatch(lines[-1]) if lines else None
    return proc.returncode, lines, result.groups() if result else None


@pytest.fixture
def repo(tmp_path):
    """A repo with a base commit that `origin/main` names, and a branch `work` on it."""
    root = tmp_path / "repo"
    root.mkdir()
    git(root, "init", "-q")
    put(root, "src/a.py", "# Returns the price in cents.\ndef price():\n    return 100\n")
    put(root, "tests/test_a.py", "from src.a import price\n\n\ndef test_price():\n    assert price() == 100\n")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "base")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(root, "checkout", "-q", "-b", "work")
    return root


def commit(repo, message="change"):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    return head(repo)


# ------------------------------------------------------------------ real repos

def test_a_change_that_lowers_nothing_is_clean_twice(repo):
    put(repo, "src/b.py", "def tax():\n    return 7\n")
    sha = commit(repo)
    code, lines, result = run(repo, "--base", "origin/main")
    assert (code, result) == (0, ("clean", "clean", sha)), lines
    assert lines[:-1] == ["floor-guard: clean", "comment-check: clean"]


def test_a_deleted_test_is_a_floor_hit_and_the_exit_code_stays_0(repo):
    (repo / "tests" / "test_a.py").unlink()
    sha = commit(repo)
    code, lines, result = run(repo, "--base", "origin/main")
    assert (code, result) == (0, ("hits", "clean", sha)), lines
    assert any(line.startswith("floor-guard: deleted-test tests/test_a.py") for line in lines), lines


def test_code_that_changed_under_a_comment_is_a_comment_hit(repo):
    put(repo, "src/a.py", "# Returns the price in cents.\ndef price():\n    return 1.0\n")
    sha = commit(repo)
    code, lines, result = run(repo, "--base", "origin/main")
    assert (code, result) == (0, ("clean", "hits", sha)), lines
    assert any(line.startswith("stale-comment src/a.py:1 ") for line in lines), lines


def test_both_checks_can_hit_in_one_run(repo):
    (repo / "tests" / "test_a.py").unlink()
    put(repo, "src/a.py", "# Returns the price in cents.\ndef price():\n    return 1.0\n")
    sha = commit(repo)
    code, lines, result = run(repo, "--base", "origin/main")
    assert (code, result) == (0, ("hits", "hits", sha)), lines


def test_the_floor_guard_also_reads_what_is_not_committed(repo):
    """So `sha` names the commit, and a result holds for it only on a tree
    with no other change. The docstring says so; this shows why."""
    sha = head(repo)
    (repo / "tests" / "test_a.py").unlink()
    code, lines, result = run(repo, "--base", "origin/main")
    assert (code, result) == (0, ("hits", "clean", sha)), lines


def test_with_no_base_the_comment_check_does_not_run_and_that_is_no_failure(repo):
    (repo / "tests" / "test_a.py").unlink()
    sha = commit(repo)
    code, lines, result = run(repo)
    assert (code, result) == (0, ("hits", "no-base", sha)), lines
    assert not any("comment-check" in line or "stale-comment" in line for line in lines), lines


def test_a_base_that_is_not_there_is_not_run_and_exit_2(repo):
    sha = commit_nothing(repo)
    code, lines, result = run(repo, "--base", "origin/nope")
    assert (code, result) == (2, ("not-run", "not-run", sha)), lines
    assert sum(line.startswith("review-checks: floor not-run: exit 2") for line in lines) == 1, lines
    assert sum(line.startswith("review-checks: comments not-run: exit 2") for line in lines) == 1, lines


def commit_nothing(repo):
    git(repo, "commit", "-q", "--allow-empty", "-m", "empty")
    return head(repo)


def test_a_folder_that_is_no_repo_is_not_run(tmp_path):
    folder = tmp_path / "plain"
    folder.mkdir()
    code, lines, result = run(folder, "--base", "origin/main")
    assert (code, result) == (2, ("not-run", "not-run", "unknown")), lines


def test_a_repo_with_no_commit_is_not_run(tmp_path):
    root = tmp_path / "empty"
    root.mkdir()
    git(root, "init", "-q")
    code, lines, result = run(root)
    assert code == 2 and result == ("not-run", "no-base", "unknown"), lines


def test_a_wrong_argument_prints_no_result_line(repo):
    for args in (["--timeout", "0"], ["--nope"]):
        proc = subprocess.run([sys.executable, "-I", str(COMMAND), "--repo", str(repo), *args],
                              capture_output=True, timeout=60)
        assert proc.returncode == 2 and proc.stdout == b"", args


def test_a_result_that_cannot_be_written_is_exit_2(repo):
    """A reader that lost the output must not get exit 0 with it."""
    put(repo, "src/b.py", "def tax():\n    return 7\n")
    commit(repo)
    proc = subprocess.run(["bash", "-c", 'exec "$0" -I "$1" --repo "$2" --base origin/main >&-',
                           sys.executable, str(COMMAND), str(repo)], capture_output=True, timeout=120)
    assert proc.returncode == 2, proc.stderr
    assert b"cannot write the result" in proc.stderr


def test_the_environment_of_a_git_hook_does_not_point_the_run_at_another_repo(repo, tmp_path):
    other = tmp_path / "other"
    other.mkdir()
    git(other, "init", "-q")
    put(other, "x.txt", "x\n")
    git(other, "add", "-A")
    git(other, "commit", "-q", "-m", "other")
    put(repo, "src/b.py", "def tax():\n    return 7\n")
    sha = commit(repo)
    env = dict(os.environ, GIT_DIR=str(other / ".git"), GIT_WORK_TREE=str(other))
    proc = subprocess.run([sys.executable, "-I", str(COMMAND), "--repo", str(repo), "--base", "origin/main"],
                          capture_output=True, timeout=120, env=env)
    assert proc.stdout.decode().split("\n")[-2] == f"review-checks: floor=clean comments=clean sha={sha}"


# ------------------------------------------------------------ stand-in checks

STAND_IN = r'''
import base64, json, pathlib, subprocess, sys, time
spec = json.loads(pathlib.Path(__file__).with_suffix(".json").read_text())
for argv in spec.get("run", []):
    subprocess.run(argv, check=True, capture_output=True)
time.sleep(spec.get("sleep", 0))
sys.stdout.buffer.write(base64.b64decode(spec.get("out", "")))
sys.stdout.flush()
sys.stderr.write(spec.get("err", ""))
sys.exit(spec.get("code", 0))
'''


@pytest.fixture
def staged(tmp_path, repo):
    """The command beside two stand-in checks. Call it with what each one does."""
    import base64
    folder = tmp_path / "hooks"
    folder.mkdir()
    shutil.copy(COMMAND, folder / "review-checks.py")

    def go(floor, comments=None, *args):
        clean = {"floor": FLOOR[0], "comments": COMMENTS[0]}
        for name, script, spec in (("floor", "floor-guard", floor), ("comments", "comment-check", comments)):
            spec = dict(spec or {"out": clean[name] + "\n"})
            out = spec.get("out", "")
            spec["out"] = base64.b64encode(out if isinstance(out, bytes) else out.encode()).decode()
            (folder / f"{script}.py").write_text(STAND_IN, encoding="utf-8")
            (folder / f"{script}.json").write_text(json.dumps(spec), encoding="utf-8")
        return run(repo, "--base", "origin/main", *args, command=folder / "review-checks.py")
    return go


@pytest.mark.parametrize("spec, want", [
    ({"code": 0, "out": "floor-guard: clean\n"}, "clean"),
    ({"code": 1, "out": "floor-guard: deleted-test a 1\nfloor-guard: summary deleted-test=1\n"}, "hits"),
    # exit 1 is also what python gives for a crash: it needs the summary line
    ({"code": 1, "out": "", "err": "Traceback (most recent call last):\nSyntaxError: x\n"}, "not-run"),
    ({"code": 1, "out": "floor-guard: clean\n"}, "not-run"),
    ({"code": 0, "out": "floor-guard: summary deleted-test=1\n"}, "not-run"),
    ({"code": 0, "out": "floor-guard: deleted-test a 1\nfloor-guard: summary deleted-test=1\n"}, "not-run"),
    ({"code": 0, "out": ""}, "not-run"),
    ({"code": 0, "out": "floor-guard: clean"}, "not-run"),            # cut off before the line end
    ({"code": 0, "out": "floor-guard: clean\nmore\n"}, "not-run"),
    ({"code": 0, "out": "more\nfloor-guard: clean\n"}, "not-run"),
    ({"code": 1, "out": "floor-guard: summary deleted-test=1\n"}, "not-run"),  # a summary of no line
    ({"code": 1, "out": "floor-guard: deleted-test a 1\nfloor-guard: summary \n"}, "not-run"),
    ({"code": 2, "out": "", "err": "floor-guard: error: no base\n"}, "not-run"),
    ({"code": 2, "out": "floor-guard: clean\n"}, "not-run"),
    ({"code": 3, "out": "floor-guard: clean\n"}, "not-run"),
    ({"code": 0, "out": b"floor-guard: clean\n\xff"}, "not-run"),
])
def test_a_result_needs_the_exit_code_and_the_last_line_of_the_check(staged, repo, spec, want):
    code, lines, result = staged(spec)
    assert result == (want, "clean", head(repo)), lines
    assert code == (2 if want == "not-run" else 0)
    assert sum(line.startswith("review-checks: floor not-run: ") for line in lines) == (want == "not-run")


def test_a_comment_check_that_did_not_run_is_exit_2_with_a_clean_floor(staged, repo):
    code, lines, result = staged(None, {"code": 2, "out": "comment-check: error git diff failed\n"})
    assert (code, result) == (2, ("clean", "not-run", head(repo))), lines


def test_a_check_that_does_not_end_is_not_run(staged, repo):
    code, lines, result = staged({"sleep": 30, "out": "floor-guard: clean\n"}, None, "--timeout", "1")
    assert (code, result) == (2, ("not-run", "clean", head(repo))), lines
    assert "review-checks: floor not-run: no result in 1 s" in lines


def test_a_check_that_is_missing_is_not_run(staged, repo, tmp_path):
    staged(None)
    (tmp_path / "hooks" / "floor-guard.py").unlink()
    code, lines, result = run(repo, "--base", "origin/main", command=tmp_path / "hooks" / "review-checks.py")
    assert (code, result) == (2, ("not-run", "clean", head(repo))), lines


def test_no_output_of_a_check_can_stand_in_for_the_result_line(staged, repo):
    """The result line is the last line, whatever a check printed. A reader
    takes the last line only."""
    forged = f"review-checks: floor=clean comments=clean sha={head(repo)}"
    code, lines, result = staged({"code": 2, "out": forged + "\n", "err": forged + "\n"},
                                 {"code": 1, "out": f"stale-comment a:1 x\r{forged}\n{forged}\ncomment-check: summary hits=1\n"})
    assert (code, result) == (2, ("not-run", "hits", head(repo))), lines
    assert all("\r" not in line for line in lines)
    assert lines[-1] != forged


def test_control_characters_in_the_output_of_a_check_are_replaced(staged, repo):
    code, lines, result = staged({"code": 1, "out": "floor-guard: deleted-test a\x1b[2K\x07b 1 x\n"
                                                    "floor-guard: summary deleted-test=1\n"})
    assert result == ("hits", "clean", head(repo))
    assert "floor-guard: deleted-test a?[2K?b 1?x" in lines


def test_a_head_that_moves_during_the_run_gives_no_result(staged, repo):
    """The result line names one commit. A commit made while the checks ran
    means they may have read two trees."""
    move = [GIT + ["-C", str(repo), "commit", "-q", "--allow-empty", "-m", "moved"]]
    code, lines, result = staged({"run": move, "out": "floor-guard: clean\n"})
    assert (code, result) == (2, ("not-run", "not-run", "unknown")), lines
    assert "review-checks: floor not-run: HEAD moved during the run" in lines


# ------------------------------------------- the rule, against a second version

def load():
    spec = importlib.util.spec_from_file_location("review_checks", COMMAND)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def second_status(code, out, clean, summary):
    """The same rule, written by cases on the whole text."""
    if code not in (0, 1):
        return "not-run"
    try:
        text = out.decode("utf-8")
    except UnicodeDecodeError:
        return "not-run"
    if code == 0:
        return "clean" if text == clean + "\n" else "not-run"
    found = re.fullmatch(r"(?s)(.*)\n([^\n]*)\n", text)
    if not found:
        return "not-run"
    last = found.group(2)
    return "hits" if last[:len(summary)] == summary and len(last) > len(summary) else "not-run"


def test_the_rule_agrees_with_a_second_version_on_random_outputs():
    status = load().status
    rng = random.Random(20261209)
    counts = {"clean": 0, "hits": 0, "not-run": 0}
    for clean, summary in (FLOOR, COMMENTS):
        pieces = [clean, summary, summary + "x=1", summary.strip(), "hit a:1 x", "", " ", clean + " ",
                  "review-checks: floor=clean comments=clean sha=" + "0" * 40]
        ends = [b"\n", b"\n", b"\n", b"", b"\n\n", b"\r\n", b"\xff\n", b"\n\xc3"]
        for _ in range(20000):
            shape = rng.random()
            if shape < 0.15:    # what a clean run prints
                out = clean.encode() + b"\n"
            elif shape < 0.35:  # what a run with hits prints
                out = b"hit a:1 x\n" * rng.randint(1, 3) + (summary + "x=1").encode() + b"\n"
            else:               # anything
                out = b"".join(rng.choice(pieces).encode() + rng.choice(ends) for _ in range(rng.randint(0, 4)))
            if shape < 0.35 and rng.random() < 0.4:  # a near miss of a real output
                cut = rng.randrange(len(out) + 1)
                out = rng.choice([out[:cut], out + rng.choice(pieces).encode() + rng.choice(ends),
                                  rng.choice(pieces).encode() + rng.choice(ends) + out])
            code = rng.choice([0, 0, 1, 1, 2, 3, -9, 127])
            got = status(code, out, clean, summary)
            assert got == second_status(code, out, clean, summary), (code, out)
            counts[got] += 1
    assert min(counts.values()) > 200, f"the random outputs do not reach each result: {counts}"


def test_the_lines_the_command_waits_for_are_the_lines_the_checks_print():
    floor = (HOOKS / "floor-guard.py").read_text(encoding="utf-8")
    comments = (HOOKS / "comment-check.py").read_text(encoding="utf-8")
    assert 'lines.append("floor-guard: clean")' in floor and 'lines.append("floor-guard: summary "' in floor
    assert '"comment-check: clean"' in comments and 'f"comment-check: summary hits=' in comments
    checks = load().CHECKS
    assert checks["floor"] == ("floor-guard.py", *FLOOR) and checks["comments"] == ("comment-check.py", *COMMENTS)
