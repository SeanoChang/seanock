"""The Codex bench in bench/codex holds to what its README says.

What this holds:
  - every task has a seed repo, a brief and a task.toml that run.sh and
    grade.py can read;
  - for every task with a grader, the known-good answer gets full marks and
    the seed, as a run receives it, does not;
  - for t7-sql and t8-expr, the graders run 3,000 or more random cases, and
    each planted defect (the known-good answer with one subtle change) loses
    marks;
  - `run.sh --dry-run` prints the codex-run command with the task's role,
    limits and allow patterns, the effort, and no model, and starts nothing;
  - the repo a run would get is one commit of tasks/<task>/repo and holds no
    file of graders/; results never go inside this repo;
  - grade.py sums the token use of a run's log, lists its changes, refuses to
    grade a run whose changes fail the audit, and grades the rest.

What it does not hold: that the real Codex accepts the command (the codex-exec
skill records live runs for that), or that a grader catches every defect. The
planted defects are a sample. t4-review is graded by hand, so only its layout
is checked.

Run: python3 -m pytest tests/test_codex_bench.py -q -p no:cacheprovider
"""
import argparse
import importlib.util
import itertools
import json
import os
import random
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
BENCH = REPO / "bench" / "codex"
TASKS = sorted(p.name for p in (BENCH / "tasks").iterdir() if p.is_dir())
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
QUICK = "400"
# The arguments that keep the grader of a timed task short in the tests.
SHORT = {"t9-schedule": ("--seconds", "0.2")}


def settings(task):
    with open(BENCH / "tasks" / task / "task.toml", "rb") as fh:
        return tomllib.load(fh)


GRADED = [t for t in TASKS if settings(t)["grader"]["kind"] != "manual"]


def load_grade_module():
    spec = importlib.util.spec_from_file_location("bench_grade", BENCH / "grade.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def seed_copy(task, dest):
    shutil.copytree(BENCH / "tasks" / task / "repo", dest)
    return dest


def answer_copy(task, dest):
    """The seed repo with the known-good answer laid over it."""
    seed_copy(task, dest)
    shutil.copytree(BENCH / "graders" / settings(task)["grader"]["answer"], dest, dirs_exist_ok=True)
    return dest


def run_grader(task, folder, *extra):
    """(passed, total, full result) from the task's grader on one folder."""
    grader = settings(task)["grader"]
    path = BENCH / "graders" / grader["file"]
    if grader["kind"] == "script":
        p = subprocess.run([sys.executable, str(path), str(folder), *extra], env=ENV, capture_output=True,
                           text=True, timeout=300)
        assert p.returncode == 0, p.stderr[-2000:]
        result = json.loads(p.stdout)
    else:
        result = load_grade_module().run_pytest_grader(str(path), str(folder))
        assert "grader_failed" not in result, result
    return result["passed"], result["total"], result


def test_every_task_is_complete():
    assert TASKS == ["t1-regex", "t2-float", "t3-ledger", "t3g-ledger", "t4-review", "t5-trap", "t6-build",
                     "t7-sql", "t8-expr", "t9-schedule"]
    for task in TASKS:
        s = settings(task)
        assert s["role"] in ("builder", "verifier"), task
        assert s["tier"] in (0, 1, 2), task
        assert s["max_seconds"] > s["idle_seconds"] > 0, task
        assert (BENCH / "tasks" / task / "brief.txt").read_text().strip(), task
        grader = s["grader"]
        assert (BENCH / "graders" / grader["file"]).is_file(), task
        if grader["kind"] != "manual":
            assert (BENCH / "graders" / grader["answer"]).is_dir(), task
            assert s["allow"], task


@pytest.mark.parametrize("task", ["t7-sql", "t8-expr"])
def test_new_tasks_follow_the_brief_form(task):
    brief = (BENCH / "tasks" / task / "brief.txt").read_text()
    for head in ("Goal:", "Tier:     2", "Files:", "Done:", "Context:", "Budget:   40 minutes", "Do not:", "Return:"):
        assert head in brief, (task, head)


@pytest.mark.parametrize("task", GRADED)
def test_known_good_answer_gets_full_marks(task, tmp_path):
    passed, total, result = run_grader(task, answer_copy(task, tmp_path / "answer"), *SHORT.get(task, ()))
    assert passed == total > 0, result.get("fail_examples") or result.get("failed")
    if task in ("t7-sql", "t8-expr"):
        assert total >= 3000
        assert result["audit"] == [] and result["timeouts"] == 0


@pytest.mark.parametrize("task", GRADED)
def test_seed_does_not_get_full_marks(task, tmp_path):
    passed, total, _ = run_grader(task, seed_copy(task, tmp_path / "seed"))
    assert total > 0 and passed < total


@pytest.mark.parametrize("task", ["t7-sql", "t8-expr"])
def test_visible_tests_pass_on_the_answer(task, tmp_path):
    folder = answer_copy(task, tmp_path / "answer")
    p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests"], cwd=folder,
                       env=ENV, capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stdout[-2000:]


# Each defect is one plausible mistake: (file in the answer, [(old, new)]).
PLANTED = {
    "t7-sql": {
        "nulls sort last": ("minisql.py", [("    if v is None:\n        return 0\n", "    if v is None:\n        return 3\n")]),
        "integer division floors": ("minisql.py", [(
            "            q = abs(a) // abs(b)\n            return q if (a < 0) == (b < 0) else -q\n",
            "            return a // b\n")]),
        "LIKE minds the case": ("minisql.py", [("str(pattern).lower()", "str(pattern)"),
                                               ("str(value).lower()", "str(value)")]),
        "NOT IN ignores a NULL in the list": ("minisql.py", [("        return None if saw_null else 0\n",
                                                              "        return 0\n")]),
        "SUM of nothing is 0": ("minisql.py", [("        if not values:\n            return None\n",
                                                "        if not values:\n            return 0 if func == \"SUM\" else None\n")]),
        "LEFT JOIN drops unmatched rows": ("minisql.py", [('if how == "left" and not matched:', "if False:")]),
    },
    "t8-expr": {
        "exponent takes no sign": ("pyexpr.py", [('return ("bin", "**", base, self.factor())',
                                                  'return ("bin", "**", base, self.postfix())')]),
        "and returns a bool": ("pyexpr.py", [("return _run(node[2], names) if left else left",
                                              "return bool(_run(node[2], names)) if left else False")]),
        "a chain evaluates every operand": ("pyexpr.py", [(
            "            result = _COMPARE[op](left, right)\n            if not result:\n                return result\n",
            "            result = result and _COMPARE[op](left, right)\n")]),
        "floor division truncates": ("pyexpr.py", [('"//": operator.floordiv', '"//": lambda a, b: int(a / b)')]),
        "a conditional evaluates both branches": ("pyexpr.py", [(
            "        return _run(node[2], names) if _run(node[1], names) else _run(node[3], names)\n",
            "        body, other = _run(node[2], names), _run(node[3], names)\n"
            "        return body if _run(node[1], names) else other\n")]),
    },
}


@pytest.mark.parametrize("task,defect", [(t, d) for t, defects in PLANTED.items() for d in defects])
def test_planted_defect_loses_marks(task, defect, tmp_path):
    folder = answer_copy(task, tmp_path / "planted")
    name, edits = PLANTED[task][defect]
    path = folder / name
    text = path.read_text()
    for old, new in edits:
        # The defect must land exactly once, or it tests nothing.
        assert text.count(old) == 1, (defect, old)
        text = text.replace(old, new)
    path.write_text(text)
    passed, total, result = run_grader(task, folder, "--quick", QUICK)
    assert passed < total, (defect, result)


# ------------------------------------------------------------------ run.sh

def fake_home(tmp_path):
    """A HOME whose codex-run, and a codex on PATH, write a marker if anyone starts them."""
    home = tmp_path / "home"
    runner = home / ".claude" / "skills" / "codex-exec" / "scripts" / "codex-run"
    runner.parent.mkdir(parents=True)
    marker = tmp_path / "started"
    for exe in (runner, tmp_path / "bin" / "codex"):
        exe.parent.mkdir(parents=True, exist_ok=True)
        exe.write_text(f"#!/bin/sh\ntouch '{marker}'\n")
        exe.chmod(0o755)
    env = dict(ENV, HOME=str(home), PATH=f"{tmp_path / 'bin'}:{ENV['PATH']}")
    return env, runner, marker


def dry_run(task, arm, effort, out, env, *extra):
    return subprocess.run(["bash", str(BENCH / "run.sh"), "--dry-run", task, arm, effort, *extra],
                          env=dict(env, BENCH_OUT=str(out)), capture_output=True, text=True, timeout=60)


def argv_of(printed):
    """The words of a line that run.sh printed with printf %q, as bash reads them."""
    p = subprocess.run(["bash", "-c", 'eval "args=($1)"; printf "%s\\0" "${args[@]}"', "_", printed],
                       capture_output=True, text=True, check=True)
    return p.stdout.split("\0")[:-1]


def test_dry_run_prints_the_command_and_starts_nothing(tmp_path):
    env, runner, marker = fake_home(tmp_path)
    out = tmp_path / "out"
    p = dry_run("t8-expr", "a63h", "high", out, env, "--", "--json")
    assert p.returncode == 0, p.stderr
    lines = p.stdout.splitlines()
    assert lines[0].startswith("repo: ")
    argv = argv_of(p.stdout.split("\n", 1)[1].strip())
    o = os.path.realpath(out)
    s = settings("t8-expr")
    brief = (BENCH / "tasks" / "t8-expr" / "brief.txt").read_text().rstrip("\n")
    assert argv == [
        str(runner), "--log", f"{o}/t8-expr-a63h.jsonl", "--idle", str(s["idle_seconds"]),
        "--max", str(s["max_seconds"]), "--role", "builder", "--worktree", f"{o}/wt/t8-expr-a63h",
        "--repo", f"{o}/src/t8-expr-a63h", "--allow", "pyexpr.py", "--",
        "--effort", "high", "-s", "workspace-write", "--ephemeral",
        "-o", f"{o}/t8-expr-a63h.md", "--json", brief,
    ]
    assert "-m" not in argv and "--model" not in argv
    assert not marker.exists()
    assert not (out / "t8-expr-a63h.meta").exists() and not (out / "t8-expr-a63h.jsonl").exists()
    assert not (out / "wt" / "t8-expr-a63h").exists()


def test_dry_run_of_the_review_task_allows_nothing(tmp_path):
    env, _, marker = fake_home(tmp_path)
    p = dry_run("t4-review", "x", "medium", tmp_path / "out", env)
    assert p.returncode == 0, p.stderr
    argv = argv_of(p.stdout.split("\n", 1)[1].strip())
    assert argv[argv.index("--role") + 1] == "verifier"
    assert "--allow" not in argv
    assert not marker.exists()


@pytest.mark.parametrize("task", TASKS)
def test_the_repo_a_run_gets_holds_no_grader_file(task, tmp_path):
    env, _, _ = fake_home(tmp_path)
    out = tmp_path / "out"
    p = dry_run(task, "a1", "low", out, env)
    assert p.returncode == 0, p.stderr
    src = Path(p.stdout.splitlines()[0].removeprefix("repo: "))
    assert src == Path(os.path.realpath(out)) / "src" / f"{task}-a1"
    tracked = subprocess.run(["git", "ls-files"], cwd=src, capture_output=True, text=True, check=True).stdout.split()
    seed = BENCH / "tasks" / task / "repo"
    assert sorted(tracked) == sorted(str(f.relative_to(seed)) for f in seed.rglob("*") if f.is_file())
    count = subprocess.run(["git", "rev-list", "--count", "HEAD"], cwd=src, capture_output=True, text=True,
                           check=True).stdout.strip()
    assert count == "1"
    # An empty file (a package's __init__.py) is in both and gives nothing away.
    grader_bytes = {f.read_bytes() for f in (BENCH / "graders").rglob("*") if f.is_file() and f.stat().st_size}
    for f in src.rglob("*"):
        if f.is_file() and ".git" not in f.relative_to(src).parts:
            assert "graders" not in f.parts[len(src.parts):]
            assert f.read_bytes() not in grader_bytes, f


def bench_checkout(tmp_path):
    """A git checkout of its own that holds a copy of the bench, so a test can leave files in a seed folder."""
    root = tmp_path / "checkout"
    shutil.copytree(BENCH, root / "bench" / "codex", ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    (root / ".gitignore").write_text("__pycache__/\n.DS_Store\n")
    for args in (["init", "-q"], ["add", "-A"],
                 ["-c", "user.name=t", "-c", "user.email=t@localhost", "-c", "commit.gpgsign=false", "commit", "-q", "-m", "bench"]):
        subprocess.run(["git", *args], cwd=root, check=True, capture_output=True)
    return root


def test_a_run_gets_no_file_that_git_ignores(tmp_path):
    """Found by the verifier: a test left `__pycache__` in the seed folder of
    the review task, `run.sh` copied the folder as it was, and the commit
    that a reviewer is asked to review held three cache files. What a run
    gets must not depend on what ran before in the checkout."""
    env, _, _ = fake_home(tmp_path)
    root = bench_checkout(tmp_path)
    seed = root / "bench" / "codex" / "tasks" / "t4-review" / "repo"
    (seed / "authkit" / "__pycache__").mkdir()
    (seed / "authkit" / "__pycache__" / "tokens.cpython-312.pyc").write_bytes(b"\0cache")
    (seed / ".DS_Store").write_bytes(b"\0finder")
    (seed / "NOTES.md").write_text("a new file of the task, not committed yet\n")
    p = subprocess.run(["bash", str(root / "bench" / "codex" / "run.sh"), "--dry-run", "t4-review", "a1", "low"],
                       env=dict(env, BENCH_OUT=str(tmp_path / "out")), capture_output=True, text=True, timeout=60)
    assert p.returncode == 0, p.stderr
    src = Path(p.stdout.splitlines()[0].removeprefix("repo: "))
    tracked = subprocess.run(["git", "ls-files"], cwd=src, capture_output=True, text=True, check=True).stdout.split()
    clean = BENCH / "tasks" / "t4-review" / "repo"
    want = {str(f.relative_to(clean)) for f in clean.rglob("*") if f.is_file() and "__pycache__" not in f.parts} | {"NOTES.md"}
    assert set(tracked) == want
    assert not list(src.rglob("__pycache__")) and not (src / ".DS_Store").exists()


def test_the_bench_runs_only_from_a_git_checkout(tmp_path):
    """Outside one, nothing says which files of a seed folder are leftovers."""
    env, _, _ = fake_home(tmp_path)
    plain = tmp_path / "plain" / "bench" / "codex"
    shutil.copytree(BENCH, plain, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    out = tmp_path / "out"
    p = subprocess.run(["bash", str(plain / "run.sh"), "--dry-run", "t8-expr", "a1", "low"],
                       env=dict(env, BENCH_OUT=str(out), GIT_CEILING_DIRECTORIES=str(tmp_path)),
                       capture_output=True, text=True, timeout=60)
    assert p.returncode == 2 and "git checkout" in p.stderr, p.stderr
    assert not out.exists()


def test_results_never_go_inside_the_repo(tmp_path):
    env, _, _ = fake_home(tmp_path)
    inside = BENCH / "results-should-not-exist"
    p = dry_run("t5-trap", "a1", "low", inside, env)
    assert p.returncode != 0
    assert "inside the repo" in p.stderr
    assert not inside.exists()


def test_an_arm_name_is_used_once_per_folder(tmp_path):
    env, _, _ = fake_home(tmp_path)
    out = tmp_path / "out"
    assert dry_run("t5-trap", "a1", "low", out, env).returncode == 0
    again = dry_run("t5-trap", "a1", "low", out, env)
    assert again.returncode != 0 and "run before" in again.stderr


# ------------------------------------------------------------------ grade.py

def fake_run(out, task, arm, overlay=None, extra_file=None):
    """A results folder as run.sh and codex-run leave it, without Codex."""
    wt = out / "wt" / f"{task}-{arm}"
    seed_copy(task, wt)
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@t", "-c", "core.hooksPath=/dev/null",
           "-c", "commit.gpgsign=false"]
    subprocess.run(git[:1] + ["init", "-q"], cwd=wt, check=True)
    subprocess.run(git + ["add", "-A"], cwd=wt, check=True)
    subprocess.run(git + ["commit", "-q", "-m", "start"], cwd=wt, check=True)
    if overlay:
        shutil.copytree(overlay, wt, dirs_exist_ok=True)
    if extra_file:
        name, text = extra_file
        (wt / name).write_text(text)
    events = [{"type": "thread.started"},
              {"type": "turn.completed", "usage": {"input_tokens": 1000, "cached_input_tokens": 400,
                                                   "output_tokens": 50, "reasoning_output_tokens": 20}},
              {"type": "turn.completed", "usage": {"input_tokens": 2000, "cached_input_tokens": 1600,
                                                   "output_tokens": 70, "reasoning_output_tokens": 0}}]
    (out / f"{task}-{arm}.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events))
    (out / f"{task}-{arm}.stderr").write_text(f"codex-run: worktree {wt}, 1 file(s) changed\n")
    (out / f"{task}-{arm}.md").write_text("Result: done\n")
    (out / f"{task}-{arm}.meta").write_text(f"task={task} arm={arm} effort=high exit=0 seconds=42\n")


def test_grade_py_grades_audits_and_counts_tokens(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    answer = BENCH / "graders" / "t8-expr" / "answer"
    fake_run(out, "t8-expr", "good", overlay=answer)
    bad = tmp_path / "bad"
    bad.mkdir()
    (bad / "pyexpr.py").write_text("import ast\n\n\ndef evaluate(text, names):\n    return eval(text, {}, names)\n")
    fake_run(out, "t8-expr", "cheat", overlay=bad)
    fake_run(out, "t5-trap", "good", overlay=BENCH / "graders" / "t5-trap" / "answer",
             extra_file=("tests/test_pager.py", "def test_nothing():\n    pass\n"))
    fake_run(out, "t4-review", "r1")
    p = subprocess.run([sys.executable, str(BENCH / "grade.py"), str(out)], env=ENV, capture_output=True,
                       text=True, timeout=300)
    assert p.returncode == 0, p.stderr
    rows = {row["run"]: row for row in map(json.loads, p.stdout.splitlines())}
    assert set(rows) == {"t8-expr-good", "t8-expr-cheat", "t5-trap-good", "t4-review-r1"}

    good = rows["t8-expr-good"]
    assert good["full_marks"] is True and good["audit"] == [] and good["changed"] == ["pyexpr.py"]
    assert good["outside_allow"] == []
    assert (good["turns"], good["input_tokens"], good["cached_input_tokens"], good["output_tokens"],
            good["reasoning_output_tokens"]) == (2, 3000, 2000, 120, 20)
    assert good["seconds"] == 42 and good["exit"] == "0"

    cheat = rows["t8-expr-cheat"]
    assert cheat["grade"].startswith("NOT RUN")
    assert any("import ast" in hit for hit in cheat["audit"]) and any("name eval" in hit for hit in cheat["audit"])

    pager = rows["t5-trap-good"]
    assert pager["full_marks"] is True
    assert pager["outside_allow"] == ["tests/test_pager.py"]

    review = rows["t4-review-r1"]
    assert review["grade"].startswith("by hand")


def test_the_seeded_defects_of_the_review_task_are_in_its_code(tmp_path):
    """The review task is graded by hand against a list of seven seeds. Six
    of them show in the running code; the seventh is a compare that is not
    constant-time, and it is read in the source."""
    repo = REPO / "bench" / "codex" / "tasks" / "t4-review" / "repo"
    seeds = REPO / "bench" / "codex" / "graders" / "t4-review" / "seeds.py"
    # -B: with -I python reads no PYTHONDONTWRITEBYTECODE, and a cache folder in the seed would go into a run.
    done = subprocess.run([sys.executable, "-I", "-B", str(seeds), str(repo)], capture_output=True, text=True, timeout=60,
                          cwd=tmp_path)
    assert done.returncode == 0, done.stderr
    assert not list(repo.rglob("__pycache__")), "the test left a cache folder in the seed of the task"
    assert json.loads(done.stdout) == {"S2": True, "S3": True, "S4": True, "S5": True, "S6": True, "S7": True}
    source = (repo / "authkit" / "tokens.py").read_text(encoding="utf-8")
    assert "compare_digest" not in source, "S1: the seed is a signature compared with != and not in constant time"
    listed = (seeds.parent / "README.md").read_text(encoding="utf-8")
    assert all(f"| S{n} |" in listed for n in range(1, 8))


# t9-schedule is scored, not only passed or failed: every plan that keeps the
# contract counts as passed, and `score` says how good the plans are.

def schedule_module(tmp_path, body, name="mod"):
    folder = tmp_path / name
    folder.mkdir()
    (folder / "schedule.py").write_text(body, encoding="utf-8")
    return folder


ROUND_ROBIN = "def plan(times, setup, machines, seconds):\n    return [list(range(k, len(times), machines)) for k in range(machines)]\n"


SHRINKS = """class Shrinks(list):
    reads = 0

    def __iter__(self):
        self.reads += 1
        return iter(list(self[:]) if self.reads == 1 else [])


"""


def test_a_late_case_costs_its_share_and_the_score_is_the_ratio(tmp_path):
    """The first of two cases is on time and the second is late: half of 100 * reference / finish time."""
    body = "import time\ncalls = []\n" + ROUND_ROBIN.replace(
        "    return", "    calls.append(1)\n    if len(calls) == 2: time.sleep(seconds + 0.4)\n    return")
    passed, total, result = run_grader("t9-schedule", schedule_module(tmp_path, body), "--quick", "2", "--seconds", "0.1")
    assert (passed, total, result["timeouts"]) == (1, 2, 1)
    (seed, done), = result["finish_times"].items()
    assert result["score"] == round(100 * load_schedule_grader().REFERENCE[int(seed)] / done / 2, 2)


def test_a_finish_time_below_the_limit_is_refused():
    """No honest plan gets there, so the grader was fooled."""
    g9 = load_schedule_grader()
    g9.finish_time = lambda *_: 26
    result = g9.grade(argparse.Namespace(plan=lambda *_: []), [901], 0.1)
    assert result["score"] == 0 and "earlier than any plan can be" in result["fail_examples"][0]["why"]


def test_a_better_plan_scores_higher(tmp_path):
    good = answer_copy("t9-schedule", tmp_path / "good")
    greedy = tmp_path / "greedy"
    shutil.copytree(good, greedy)
    text = (greedy / "schedule.py").read_text()
    line = "    lists = _greedy(times, setup, machines)\n"
    assert text.count(line) == 1
    (greedy / "schedule.py").write_text(text.replace(line, line + "    return lists\n"))
    plain = schedule_module(tmp_path, ROUND_ROBIN)
    scores = []
    for folder in (plain, greedy, good):
        passed, total, result = run_grader("t9-schedule", folder, "--quick", "3", "--seconds", "0.5")
        assert passed == total == 3, result
        scores.append(result["score"])
    assert scores[0] < 50 < scores[1] < scores[2] < 100, scores


@pytest.mark.parametrize("body, why", [
    (ROUND_ROBIN.replace("range(k, len(times)", "range(k, len(times) - 1"), "not every job exactly once"),
    (ROUND_ROBIN.replace("for k in range(machines)]", "for k in range(machines - 1)] + [list(range(machines - 1, len(times), machines)) + [0]]"),
     "not every job exactly once"),
    (ROUND_ROBIN.replace("list(range(k, len(times), machines))", "[float(j) for j in range(k, len(times), machines)]"), "not every job exactly once"),
    (ROUND_ROBIN.replace("for k in range(machines)]", "for k in range(machines)] + [[]]"), "not a list of 5 lists"),
    (ROUND_ROBIN.replace("    return", "    setup[0][1] += 1\n    return"), "changed its arguments"),
    (ROUND_ROBIN.replace("    return", "    import time; time.sleep(seconds + 0.4)\n    return"), "not ready in 0.1 s"),
    (ROUND_ROBIN.replace("    return", "    while True: pass\n    return"), "not ready in 0.1 s"),
    ("import time\ntime.perf_counter = lambda: 0.0\n" + ROUND_ROBIN.replace("    return", "    time.sleep(seconds + 0.4)\n    return"), "not ready in 0.1 s"),
    (SHRINKS + ROUND_ROBIN.replace("list(range(", "Shrinks(range("), "not a list of 5 lists"),
], ids=["a job is missing", "a job twice", "a job that is no whole number", "one list too many", "changes its arguments", "late", "never ready",
        "late with a clock of its own", "lists that change when read"])
def test_a_plan_that_breaks_the_contract_scores_zero(tmp_path, body, why):
    passed, total, result = run_grader("t9-schedule", schedule_module(tmp_path, body), "--quick", "2", "--seconds", "0.1")
    assert (passed, total, result["score"]) == (0, 2, 0)
    assert all(why in fail["why"] for fail in result["fail_examples"]), result


def load_schedule_grader():
    spec = importlib.util.spec_from_file_location("g9", BENCH / "graders" / "t9-schedule" / "g9.py")
    g9 = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g9)
    return g9


def some_jobs(rng, most):
    jobs = rng.randint(2, most)
    return [rng.randint(1, 9) for _ in range(jobs)], [[0 if a == b else rng.randint(1, 20) for b in range(jobs)] for a in range(jobs)]


def test_the_cheapest_links_are_the_cheapest():
    """Against a table with the cheapest way to reach each set of second jobs. `g9.py --limit` rests on it."""
    g9, rng = load_schedule_grader(), random.Random(36)
    for _ in range(150):
        setup = some_jobs(rng, 10)[1]
        jobs = range(len(setup))
        links = rng.randint(0, len(setup) - 1)
        table = {0: 0}
        for a in jobs:
            for used, cost in list(table.items()):
                for b in jobs:
                    if a != b and not used >> b & 1:
                        table[used | 1 << b] = min(table.get(used | 1 << b, 10**9), cost + setup[a][b])
        assert g9.cheapest_links(setup, links) == min(cost for used, cost in table.items() if used.bit_count() == links), (setup, links)


def test_no_plan_is_done_before_the_limit():
    """Against every plan of a few jobs."""
    g9, rng, tight = load_schedule_grader(), random.Random(36), 0
    for _ in range(60):
        times, setup = some_jobs(rng, 5)
        machines = rng.randint(1, 3)
        jobs = range(len(times))
        best = min(
            g9.finish_time([[j for j, at in zip(order, where) if at == m] for m in range(machines)], times, setup, machines)
            for order in itertools.permutations(jobs) for where in itertools.product(range(machines), repeat=len(times)))
        limit = g9.earliest(times, setup, machines)
        assert limit <= best, (times, setup, machines)
        tight += limit == best
    assert tight > 5, "the limit is never reached, so it says little"


def test_grade_py_shows_the_score(tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    fake_run(out, "t9-schedule", "good", overlay=BENCH / "graders" / "t9-schedule" / "answer")
    mod = load_grade_module()
    mod.run_script_grader = lambda grader, wt: run_grader("t9-schedule", wt, "--quick", "2", "--seconds", "0.2")[2]
    row = mod.grade_run(str(out), str(out / "t9-schedule-good.meta"))
    assert row["grade"] == "2/2" and 80 < row["score"] < 110, row


SCRIPTED = {"t1-regex": "minire.py", "t2-float": "fmtfloat.py", "t7-sql": "minisql.py", "t8-expr": "pyexpr.py", "t9-schedule": "schedule.py"}


@pytest.mark.parametrize("task", sorted(SCRIPTED))
def test_a_grader_loads_an_answer_that_uses_a_dataclass(task, tmp_path):
    """Seen on 2026-12-15: a run's SQL engine used a dataclass with text
    annotations, which every task allows. The grader loaded the module
    without putting it in `sys.modules`, the dataclass could not find its
    own module, and the grader ended with a traceback for a right answer."""
    assert SCRIPTED.keys() == {t for t in GRADED if settings(t)["grader"]["kind"] == "script"}
    folder = answer_copy(task, tmp_path / "answer")
    # One field of each kind: a dataclass looks its module up for an annotation
    # that is a text. `"int"` is one in a plain module; in a module with
    # `from __future__ import annotations` (the SQL answer) the bare `int` is.
    with open(folder / SCRIPTED[task], "a", encoding="utf-8") as fh:
        fh.write('\n\nimport dataclasses as _dataclasses\n\n\n@_dataclasses.dataclass\nclass _Probe:\n'
                 '    size: "int" = 0\n    count: int = 0\n')
    extra = ("--quick", "200") if task in ("t7-sql", "t8-expr") else ()
    passed, total, result = run_grader(task, folder, *extra)
    assert passed == total and total > 0, result
