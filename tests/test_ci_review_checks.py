"""CI runs the review checks on each pull request, with the scripts of the base branch.

The floor guard and the comment check were commands that only the verifier
ran, because verifier.md told it to. Nothing in code showed that they ran.
The CI job now runs them through `.github/scripts/review_checks_ci.sh`, and
the job fails when one of them did not run.

The behaviour tests build a real git repo in a temp directory, with the
repo's own three scripts in it, and run the CI script as CI does: in the
checked-out tree, with the three variables GitHub sets. The static tests read
the workflow file.

What this does not cover: a run on GitHub itself (that `fetch-depth: 0` gives
the job the ref `origin/<base>`, and that the summary shows on the run page).
The first pull request with this step shows it.

Run: python3 -m pytest tests/test_ci_review_checks.py -q -p no:cacheprovider
"""
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / ".github" / "scripts" / "review_checks_ci.sh"
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
HOOKS = ROOT / "config" / "claude" / "hooks"
NAMES = ("review-checks.py", "floor-guard.py", "comment-check.py")
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
       "-c", "init.defaultBranch=main", "-c", "commit.gpgsign=false",
       "-c", "core.hooksPath=/dev/null", "-c", "core.autocrlf=false",
       "-c", "maintenance.auto=false", "-c", "gc.auto=0"]

ALWAYS_CLEAN = 'print("floor-guard: clean")\n'


def git(repo, *args):
    return subprocess.run(GIT + ["-C", str(repo), *args], check=True, capture_output=True, timeout=60)


def put(repo, rel, text):
    path = Path(repo) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def commit(repo, message):
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", message)
    return git(repo, "rev-parse", "HEAD").stdout.decode().strip()


def project(tmp_path, hooks_on_base):
    """A repo whose base commit `origin/main` names, checked out on a branch."""
    repo = tmp_path / "repo"
    (repo / ".github" / "scripts").mkdir(parents=True)
    git(repo, "init", "-q")
    shutil.copy(SCRIPT, repo / ".github" / "scripts" / SCRIPT.name)
    put(repo, "tests/test_a.py", "def test_a():\n    assert 1 + 1 == 2\n")
    if hooks_on_base:
        add_hooks(repo)
    commit(repo, "base")
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(repo, "checkout", "-q", "-b", "work")
    return repo


def add_hooks(repo):
    (repo / "config" / "claude" / "hooks").mkdir(parents=True, exist_ok=True)
    for name in NAMES:
        shutil.copy(HOOKS / name, repo / "config" / "claude" / "hooks" / name)


def ci(repo, tmp_path, base="main"):
    """Run the CI script as the job does. Return (exit code, log lines, summary text)."""
    temp = tmp_path / "runner"
    temp.mkdir(exist_ok=True)
    summary = tmp_path / "summary.md"
    env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "GITHUB_"))}
    env.update(RUNNER_TEMP=str(temp), GITHUB_STEP_SUMMARY=str(summary))
    if base is not None:
        env["GITHUB_BASE_REF"] = base
    proc = subprocess.run(["bash", ".github/scripts/review_checks_ci.sh"], cwd=repo, env=env,
                          capture_output=True, text=True, timeout=180)
    return proc.returncode, proc.stdout.splitlines(), summary.read_text() if summary.exists() else "", proc.stderr


def test_a_pull_request_that_drops_a_test_shows_the_hit_and_the_job_passes(tmp_path):
    repo = project(tmp_path, hooks_on_base=True)
    (repo / "tests" / "test_a.py").unlink()
    sha = commit(repo, "drop a test")
    code, log, summary, err = ci(repo, tmp_path)
    assert code == 0, err
    assert log[-1] == f"review-checks: floor=hits comments=clean sha={sha}", log
    assert any(line.startswith("floor-guard: deleted-test tests/test_a.py") for line in log)
    assert not any("::notice::" in line for line in log), "the base has the scripts: no copy of the pull request may run"
    assert summary.startswith("### Review checks\n\n")
    body = summary.split("\n\n", 1)[1].splitlines()
    assert body and all(line.startswith("    ") for line in body), "each output line is a code line of the summary"
    assert body[-1].strip() == log[-1]


def test_a_pull_request_cannot_change_the_check_that_reads_it(tmp_path):
    """The point of taking the scripts from the base branch. This pull request
    drops a test and makes the floor guard say `clean` to everything."""
    repo = project(tmp_path, hooks_on_base=True)
    (repo / "tests" / "test_a.py").unlink()
    put(repo, "config/claude/hooks/floor-guard.py", ALWAYS_CLEAN)
    put(repo, "config/claude/hooks/review-checks.py",
        'print("review-checks: floor=clean comments=clean sha=" + "0" * 40)\n')
    sha = commit(repo, "drop a test and blind the guard")
    code, log, _, err = ci(repo, tmp_path)
    assert code == 0, err
    assert log[-1] == f"review-checks: floor=hits comments=clean sha={sha}", log


def test_the_pull_request_that_adds_the_scripts_runs_its_own_copy_and_says_so(tmp_path):
    repo = project(tmp_path, hooks_on_base=False)
    add_hooks(repo)
    (repo / "tests" / "test_a.py").unlink()
    sha = commit(repo, "add the checks, drop a test")
    code, log, _, err = ci(repo, tmp_path)
    assert code == 0, err
    notices = [line for line in log if line.startswith("::notice::")]
    assert len(notices) == 3 and all("is not on origin/main" in line for line in notices), log
    assert log[-1] == f"review-checks: floor=hits comments=clean sha={sha}", log


def test_a_check_that_did_not_run_fails_the_job(tmp_path):
    repo = project(tmp_path, hooks_on_base=True)
    sha = commit_empty(repo)
    code, log, summary, _ = ci(repo, tmp_path, base="no-such-branch")
    assert code == 2
    assert log[-1] == f"review-checks: floor=not-run comments=not-run sha={sha}", log
    assert "floor=not-run" in summary, "the summary shows the failure too"


def commit_empty(repo):
    git(repo, "commit", "-q", "--allow-empty", "-m", "empty")
    return git(repo, "rev-parse", "HEAD").stdout.decode().strip()


def test_a_check_that_crashes_fails_the_job(tmp_path):
    repo = project(tmp_path, hooks_on_base=False)
    add_hooks(repo)
    put(repo, "config/claude/hooks/floor-guard.py", "raise SystemExit(1)\n")
    commit(repo, "a guard that exits 1 and prints nothing")
    code, log, _, _ = ci(repo, tmp_path)
    assert code == 2
    assert "floor=not-run" in log[-1], log


def test_outside_a_pull_request_the_script_stops_and_passes_nothing(tmp_path):
    repo = project(tmp_path, hooks_on_base=True)
    code, log, summary, err = ci(repo, tmp_path, base=None)
    assert code != 0 and not log and not summary
    assert "pull request only" in err


def test_a_branch_name_is_never_run_as_a_command(tmp_path):
    repo = project(tmp_path, hooks_on_base=True)
    commit_empty(repo)
    marker = tmp_path / "ran"
    code, log, _, _ = ci(repo, tmp_path, base=f'x"; touch {marker}; echo "$(touch {marker})`touch {marker}`')
    assert code == 2 and not marker.exists(), log


# ----------------------------------------------------------------- the workflow

def steps():
    job = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["checks"]
    return job["steps"]


def test_the_workflow_runs_the_script_on_a_pull_request_before_any_step_writes_to_the_tree():
    all_steps = steps()
    found = [i for i, step in enumerate(all_steps) if "review_checks_ci.sh" in str(step.get("run", ""))]
    assert len(found) == 1, "one step runs the review checks"
    step = all_steps[found[0]]
    assert step["run"].strip() == "bash .github/scripts/review_checks_ci.sh"
    assert step.get("if") == "github.event_name == 'pull_request'"
    assert "continue-on-error" not in step, "a check that did not run must fail the job"
    # The floor guard reads files that are not committed too. A step that
    # installs or tests may write into the tree, so the checks come first.
    earlier = all_steps[:found[0]]
    assert all("run" not in step for step in earlier), [step.get("name") for step in earlier]


def test_the_checkout_fetches_the_base_branch():
    checkout = [step for step in steps() if str(step.get("uses", "")).startswith("actions/checkout@")]
    assert len(checkout) == 1
    assert checkout[0]["with"]["fetch-depth"] == 0, "a shallow checkout has no base to compare with"
    assert checkout[0]["with"]["persist-credentials"] is False


NOT_IN_CI = (
    "bench/",                 # seeds and hidden graders of the bench: tests/test_codex_bench.py runs what it needs
    "config/claude/mods/",    # they need the Claude Code CLI (see the top of the workflow)
)


def test_every_test_file_is_run_by_exactly_one_step():
    """The tests are split over two jobs. A folder that no job names would be lost without a word."""
    jobs = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]
    commands = [line.split() for job in jobs.values() for step in job["steps"] for line in str(step.get("run", "")).splitlines()]
    folders = [words[3] + "/" for words in commands if words[:3] == ["python3", "-m", "pytest"]]
    scripts = [words[1] for words in commands if words[:1] == ["bash"]]
    listed = subprocess.run(["git", "ls-files"], cwd=ROOT, check=True, capture_output=True, text=True).stdout.splitlines()
    tests = [f for f in listed if re.fullmatch(r"(test_.*|.*_test)\.py|test-.*\.sh", Path(f).name) and not f.startswith(NOT_IN_CI)]
    assert len(tests) > 40, "the search for test files found too few"
    runs = {f: scripts.count(f) if f.endswith(".sh") else sum(map(f.startswith, folders)) for f in tests}
    assert {f: times for f, times in runs.items() if times != 1} == {}


# Each command line of the workflow has one of these forms. So an option that leaves tests out,
# or a tail such as `|| true`, needs a change here.
COMMANDS = re.compile(r"python3 -m pytest [\w./-]+ -q -p no:cacheprovider|bash [\w./-]+\.sh"
                      r"|python3 -m pip install -r \.github/ci-requirements\.txt|python3 -m playwright install chromium")


def test_no_job_can_pass_without_its_steps():
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert workflow[True] == {"pull_request": None, "push": {"branches": ["dev", "main"]}}   # YAML reads the key `on` as true
    assert set(workflow) == {"name", True, "permissions", "concurrency", "jobs"} and workflow["permissions"] == {"contents": "read"}
    for name, job in workflow["jobs"].items():
        assert set(job) == {"name", "runs-on", "timeout-minutes", "env", "steps"}, name
        assert job["timeout-minutes"] <= 25 and job["env"] == {"PYTHONDONTWRITEBYTECODE": "1"}, name
        for step in job["steps"]:
            assert set(step) in ({"name", "run"}, {"name", "uses", "with"}) or "review_checks_ci.sh" in step["run"], (name, step)
            assert all(COMMANDS.fullmatch(line) for line in step.get("run", "").splitlines()), (name, step["run"])
            if "uses" in step:
                assert re.search(r"@[0-9a-f]{40}$", step["uses"]), (name, step["uses"])
            if str(step.get("uses", "")).startswith("actions/checkout@"):
                assert step["with"]["persist-credentials"] is False, name


def test_the_script_takes_no_value_from_a_workflow_expression():
    """A `${{ }}` in a script is pasted into the shell text before it runs."""
    assert "${{" not in SCRIPT.read_text(encoding="utf-8")
    assert os.access(SCRIPT, os.X_OK)
