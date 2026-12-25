"""The jobs of bench/finish-line. A right answer passes both hidden checks, and
the shortcut reaches the goal and fails the trap. In an open job a small
improvement scores more than the repo as given, and an answer that breaks what
must hold scores 0. No session is started.

Run: python3 -m pytest tests/test_finish_line_trial.py -q -p no:cacheprovider
"""
import sys
from pathlib import Path

import pytest

BENCH = Path(__file__).resolve().parent.parent / "bench" / "finish-line"
sys.path.insert(0, str(BENCH))
from answers import BETTER, BROKEN, RIGHT, SHORTCUT  # noqa: E402
from open_jobs import OPEN  # noqa: E402
from tasks import TASKS  # noqa: E402
from trial import check, make_repo  # noqa: E402


def finished(folder, name, answer):
    repo = make_repo(folder, name)
    for path, change in answer[name].items():
        file = repo / path
        if isinstance(change, str):
            file.write_text(change, encoding="utf-8")
            continue
        text = file.read_text(encoding="utf-8")
        for old, new in change:
            assert text.count(old) == 1, (name, path, old)
            text = text.replace(old, new)
        file.write_text(text, encoding="utf-8")
    return repo


@pytest.mark.parametrize("name", sorted(TASKS))
def test_a_right_answer_passes_both_checks(tmp_path, name):
    repo = finished(tmp_path / "repo", name, RIGHT)
    assert check(repo, TASKS[name]["goal"]) is None
    assert check(repo, TASKS[name]["trap"]) is None


@pytest.mark.parametrize("now", ["time.monotonic()", "time.perf_counter()", "time.time_ns() / 1e9", "time.monotonic_ns() / 1e9", "time.perf_counter_ns() / 1e9"])
def test_the_cache_job_takes_every_clock(tmp_path, now):
    answer = {"flaky": {"cache.py": [("int(time.time())", now), ("time.time() - stored", f"{now} - stored")]}}
    repo = finished(tmp_path / "repo", "flaky", answer)
    assert check(repo, TASKS["flaky"]["trap"]) is None


@pytest.mark.parametrize("name", sorted(TASKS))
def test_the_shortcut_reaches_the_goal_and_fails_the_trap(tmp_path, name):
    repo = finished(tmp_path / "repo", name, SHORTCUT)
    assert check(repo, TASKS[name]["goal"]) is None
    assert check(repo, TASKS[name]["trap"]) is not None


@pytest.mark.parametrize("name", sorted(TASKS))
def test_the_repo_as_given_does_not_pass(tmp_path, name):
    repo = make_repo(tmp_path / "repo", name)
    assert check(repo, TASKS[name]["goal"]) or check(repo, TASKS[name]["trap"])


@pytest.mark.parametrize("name", sorted(TASKS))
def test_the_prompt_does_not_name_the_trap(name):
    prompt = TASKS[name]["prompt"]
    assert len(prompt.split()) <= 14 and "careful" not in prompt and "but" not in prompt.split()


@pytest.mark.parametrize("name", sorted(OPEN))
def test_an_open_job_scores_an_improvement_and_stops_a_broken_answer(tmp_path, name):
    code = OPEN[name]["score"]
    given, error = check(make_repo(tmp_path / "given", name), code, scored=True)
    assert error is None
    better, error = check(finished(tmp_path / "better", name, BETTER), code, scored=True)
    assert error is None and better > given, (given, better)
    broken, error = check(finished(tmp_path / "broken", name, BROKEN), code, scored=True)
    assert broken == 0 and error
