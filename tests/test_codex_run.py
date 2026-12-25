"""codex-run, the watchdog Claude starts Codex through, does what its header says.

The real `codex` is never started here. A stand-in program named `codex` is
put first on PATH. It writes down the arguments it got, and then does what the
test asks through FAKE_CODEX_DO: end with a code, write files into the folder
it was told to work in, print for a while, or hang with a child process.

What this holds:
  - the codex arguments and the exit code pass through;
  - --role turns an agent file into a model, an effort and the instructions,
    and the caller's own model wins;
  - --worktree runs Codex in a new worktree outside the lead's tree and leaves
    the lead's tree alone;
  - --allow reports every file that fits no pattern (exit 3). "Changed" means
    the bytes on disk differ from the bytes before the run: a cache folder, an
    ignore rule, a commit by the run or a changed .git entry hides nothing;
  - a silent run and a run past its time limit are killed, with their children,
    and with --worktree their files are compared like those of any other run;
  - with --worktree, a folder argument in the codex args is refused in every
    spelling, also against a model of how Codex reads its arguments on random
    lists; a role adds no model beside the caller's, in any spelling.

  - --resume sends one more instruction to the thread of an earlier run, in
    the worktree of that run. It starts nothing unless Codex's own record of
    the thread names that worktree and a sandbox, also on random records
    against a rule written a second time; the files of the round are checked
    like those of a first run;
  - the thread id of a run is printed for the lead, and only when it has the
    form of one;
  - --reply adds the schema of the answer for a role.

What it does not hold: that the real Codex accepts these arguments (the skill
records live runs for that), and that Codex stays inside the worktree. The
allow list is checked after the run, on the worktree only. A new folder with
no file in it is not a change.

Run: python3 -m pytest tests/test_codex_run.py -q -p no:cacheprovider
"""
import fnmatch
import json
import os
import random
import re
import shlex
import shutil
import subprocess
import sys
import time
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
RUN = REPO / "config" / "claude" / "skills" / "codex-exec" / "scripts" / "codex-run"
AGENTS = REPO / "config" / "codex" / "agents"

FAKE = r'''#!/usr/bin/env python3
import json, os, subprocess, sys, time
argv = sys.argv[1:]
with open(os.environ["FAKE_CODEX_ARGS"], "w") as fh:
    json.dump(argv, fh)
do = os.environ.get("FAKE_CODEX_DO", "ok")
work = argv[argv.index("-C") + 1] if "-C" in argv else os.getcwd()
with open(os.environ["FAKE_CODEX_ARGS"] + ".cwd", "w") as fh:
    fh.write(os.getcwd())
says = os.environ.get("FAKE_CODEX_SAYS")          # the first lines of the log, as given
if os.environ.get("FAKE_CODEX_SAYS_FILE"):        # or the content of a file, for a text too long for a variable
    says = open(os.environ["FAKE_CODEX_SAYS_FILE"]).read()
thread = os.environ.get("FAKE_CODEX_THREAD")
if says is not None:
    print(says, flush=True)
elif thread:
    print(json.dumps({"type": "thread.started", "thread_id": thread}), flush=True)
else:
    print('{"type":"thread.started"}', flush=True)
for step in do.split(";"):
    kind, _, arg = step.partition(":")
    if kind == "exit":
        sys.exit(int(arg))
    elif kind == "write":
        path = os.path.join(work, arg)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "a").write("changed\n")
    elif kind == "put":                       # put:<path>=<the content, in hex>
        name, _, content = arg.partition("=")
        path = os.path.join(work, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        open(path, "wb").write(bytes.fromhex(content))
    elif kind == "sh":                        # a shell command, run in the work folder
        subprocess.run(arg, shell=True, cwd=work, check=True, stdout=subprocess.DEVNULL)
    elif kind == "delete":
        os.remove(os.path.join(work, arg))
    elif kind == "gitmv":
        old, new = arg.split(">")
        subprocess.run(["git", "mv", old, new], cwd=work, check=True)
    elif kind == "chatter":
        end = time.time() + float(arg)
        while time.time() < end:
            print('{"type":"item.completed"}', flush=True)
            time.sleep(0.2)
    elif kind in ("leave", "leave-deaf"):     # end well, with a child still running
        deaf = "trap '' TERM; " if kind == "leave-deaf" else ""     # deaf: it does not end when asked to
        child = subprocess.Popen(["sh", "-c", deaf + "sleep 2; echo late > '%s/late.txt'; sleep 300" % work])
        open(os.environ["FAKE_CODEX_CHILD"], "w").write(str(child.pid))
    elif kind == "hang":
        child = subprocess.Popen(["sleep", "300"])
        open(os.environ["FAKE_CODEX_CHILD"], "w").write(str(child.pid))
        time.sleep(300)
'''


@pytest.fixture
def box(tmp_path):
    """A stand-in codex on PATH, and a runner that returns the finished process."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake = bindir / "codex"
    fake.write_text(FAKE)
    fake.chmod(0o755)
    args_file = tmp_path / "args.json"
    child_file = tmp_path / "child.pid"

    def run(*argv, do="ok", agents=None, cwd=None, poll="0.2", path=None, env=None):
        mine = {name: value for name, value in os.environ.items() if not name.startswith("FAKE_CODEX_")}
        extra_env = env
        env = dict(mine, PATH=path or f"{bindir}{os.pathsep}{os.environ['PATH']}", FAKE_CODEX_ARGS=str(args_file),
                   FAKE_CODEX_DO=do, FAKE_CODEX_CHILD=str(child_file), CODEX_RUN_POLL=poll,
                   CODEX_AGENTS_DIR=str(agents or tmp_path / "no-agents"), CODEX_HOME=str(tmp_path / "home"))
        env.update(extra_env or {})
        env = {name: value for name, value in env.items() if value is not None}    # None: the variable is not set
        return subprocess.run([str(RUN), *argv], capture_output=True, text=True, env=env, cwd=cwd or tmp_path, timeout=60)

    run.args = lambda: json.loads(args_file.read_text()) if args_file.exists() else None
    run.cwd = lambda: Path(str(args_file) + ".cwd").read_text()
    run.home = tmp_path / "home"
    run.child = lambda: int(child_file.read_text())
    run.log = str(tmp_path / "events.jsonl")
    run.tmp = tmp_path
    return run


def git(cwd, *argv):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *argv],
                          cwd=cwd, capture_output=True, text=True, check=True).stdout


@pytest.fixture
def lead(tmp_path):
    """A small repository with one commit: the lead's tree."""
    repo = tmp_path / "lead"
    (repo / "src").mkdir(parents=True)
    (repo / "src" / "a.py").write_text("a = 1\n")
    (repo / "README.md").write_text("read me\n")
    git(repo, "init", "-q")
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "start")
    return repo


def alive(pid):
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


# ── arguments and exit code ──────────────────────────────────────────────────

def test_the_codex_arguments_pass_through(box):
    done = box("--log", box.log, "--", "-m", "some-model", "-s", "read-only", "the prompt\nwith two lines")
    assert done.returncode == 0, done.stderr
    assert box.args() == ["exec", "--json", "-m", "some-model", "-s", "read-only", "the prompt\nwith two lines"]
    assert '"thread.started"' in Path(box.log).read_text()


def test_the_exit_code_of_codex_passes_through(box):
    assert box("--log", box.log, "--", "prompt", do="exit:7").returncode == 7


# The system folders only: every tool the script needs, and no codex.
BARE_PATH = "/usr/bin:/bin"


def test_with_no_codex_on_path_the_run_ends_with_127_and_makes_nothing(box, lead):
    """Before, the starter went on after the exec that failed, and the run
    ended with 0, an empty log and "0 file(s) changed"."""
    assert shutil.which("codex", path=BARE_PATH) is None, "this test needs system folders with no codex in them"
    done = box("--log", box.log, "--worktree", str(box.tmp / "wt"), "--repo", str(lead), "--", "prompt", path=BARE_PATH)
    assert done.returncode == 127, done.stderr
    assert "codex is not on PATH" in done.stderr
    assert not (box.tmp / "wt").exists(), "a worktree was made for a run that cannot start"
    assert not Path(box.log).exists(), "a log was made for a run that cannot start"
    assert box("--log", box.log, "--", "prompt", path=BARE_PATH).returncode == 127


def test_a_codex_that_cannot_be_started_ends_with_127_and_says_so(box):
    """The file is on PATH and marked as a program, so the first check finds
    it. The start itself fails: its interpreter does not exist."""
    broken = box.tmp / "bin" / "codex"
    broken.write_text("#!/no/such/interpreter\n")
    # No other folder that could hold a real codex: the system would try it next.
    done = box("--log", box.log, "--", "prompt", path=f"{broken.parent}{os.pathsep}{BARE_PATH}")
    assert done.returncode == 127, done.stderr
    assert "cannot start codex" in Path(box.log).read_text()
    assert "codex did not start" in done.stderr
    assert box.args() is None


@pytest.mark.parametrize("argv", [
    ["--", "prompt"],                                   # no log
    ["--log", "L"],                                     # no codex arguments
    ["--log", "L", "--"],
    ["--log", "L", "--nope", "x", "--", "prompt"],      # unknown option
    ["--log", "L", "--allow", "src/*", "--", "prompt"], # --allow with no worktree
    ["--log", "L", "--repo", ".", "--", "prompt"],
    ["--log", "L", "--role"],                           # an option with no value
    # An empty value, as a shell variable that was never set gives it: not the same as "not given".
    ["--log", "L", "--worktree", "", "--", "prompt"],
    ["--log", "L", "--role", "", "--", "prompt"],
    ["--log", "L", "--worktree", "wt", "--repo", "", "--", "prompt"],
    ["--log", "L", "--worktree", "wt", "--allow", "", "--", "prompt"],
    ["--log", "", "--", "prompt"],
], ids=lambda a: " ".join(a))
def test_bad_usage_ends_with_2_and_starts_nothing(box, argv):
    done = box(*argv)
    assert done.returncode == 2
    assert box.args() is None, "codex was started"


@pytest.mark.parametrize("option", ["--idle", "--max"])
@pytest.mark.parametrize("value", ["1s", "30m", "1.0", "0", "-5", "1e3", " 5", "0x10", "99999999999"])
def test_a_limit_that_is_not_a_number_of_seconds_ends_with_2(box, option, value):
    """Found by the adversary: with `--max 1s` bash could not compare the
    time, said so on stderr, and the run went on with no limit."""
    done = box("--log", box.log, option, value, "--", "prompt")
    assert done.returncode == 2 and option in done.stderr
    assert box.args() is None, "codex was started"


# ── --role ───────────────────────────────────────────────────────────────────

TRICKY = 'Line one.\nA "quoted" word, a $HOME, a back\\slash, a `tick`, an é and a 中.\n\n- last line'


def agent_dir(tmp, text=TRICKY, **fields):
    d = tmp / "agents"
    d.mkdir(exist_ok=True)
    values = {"name": "builder", "description": "d", "model": "role-model", "model_reasoning_effort": "low", **fields}
    lines = [f"{k} = {json.dumps(v)}" for k, v in values.items() if v is not None]
    if text is not None:
        lines.append("developer_instructions = '''\n" + text + "\n'''")
    (d / "builder.toml").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return d


def config_values(args):
    """The -c key=value arguments, with each value read as TOML, as Codex reads it."""
    out = {}
    for flag, value in zip(args, args[1:]):
        if flag == "-c":
            key, _, raw = value.partition("=")
            out[key] = tomllib.loads(f"v = {raw}")["v"]
    return out


def test_a_role_gives_the_model_the_effort_and_the_instructions(box):
    done = box("--log", box.log, "--role", "builder", "--", "-s", "workspace-write", "prompt", agents=agent_dir(box.tmp))
    assert done.returncode == 0, done.stderr
    args = box.args()
    assert args[:2] == ["exec", "--json"] and args[-3:] == ["-s", "workspace-write", "prompt"]
    assert args[args.index("-m") + 1] == "role-model"
    assert args[args.index("--effort") + 1] == "low"
    assert config_values(args) == {"developer_instructions": TRICKY}


@pytest.mark.parametrize("effort_args", [["--effort", "high"], ["--effort=high"], ["-c", 'model_reasoning_effort="high"']], ids=" ".join)
def test_the_callers_model_and_effort_win_over_the_roles(box, effort_args):
    """The old form of the effort (-c) still works for a caller."""
    box("--log", box.log, "--role", "builder", "--", "-m", "mine", *effort_args, "prompt", agents=agent_dir(box.tmp))
    args = box.args()
    assert args.count("-m") == 1 and args[args.index("-m") + 1] == "mine"
    assert args[-len(effort_args) - 1:] == [*effort_args, "prompt"]
    assert sum(arg.startswith("--effort") or "model_reasoning_effort" in arg for arg in args) == 1, "the effort was sent twice"
    assert config_values(args)["developer_instructions"] == TRICKY


@pytest.mark.parametrize("field", ["model", "model_reasoning_effort"])
@pytest.mark.parametrize("value", ["", "  ", "-c", "two\nlines", "\0", "\0-c", 3], ids=repr)
def test_a_role_value_that_is_not_one_word_of_its_option_ends_with_2(box, field, value):
    """An empty value would leave its option bare, and Codex then ends with an
    error about the option. A value with a dash would be an option itself."""
    done = box("--log", box.log, "--role", "builder", "--", "prompt", agents=agent_dir(box.tmp, **{field: value}))
    assert done.returncode == 2 and field in done.stderr
    assert box.args() is None, "codex was started"


@pytest.mark.parametrize("model_args", [["-m", "mine"], ["-mmine"], ["-m=mine"], ["--model", "mine"], ["--model=mine"]],
                         ids=" ".join)
def test_the_callers_model_wins_in_any_spelling(box, model_args):
    """Codex refuses an option that is given twice, so a model the role adds
    beside the caller's own would end the run before it starts."""
    box("--log", box.log, "--role", "builder", "--", *model_args, "prompt", agents=agent_dir(box.tmp))
    args = box.args()
    assert "role-model" not in args, "the role's model was sent beside the caller's"
    assert args[-len(model_args) - 1:] == [*model_args, "prompt"]


@pytest.mark.parametrize("codex_args", [["-s", "workspace-write", "-o", "/tmp/model.md", "a prompt -m x"],
                                        ["--model-x", "y", "prompt"]], ids=" ".join)
def test_a_word_that_is_no_model_option_leaves_the_roles_model_in(box, codex_args):
    box("--log", box.log, "--role", "builder", "--", *codex_args, agents=agent_dir(box.tmp))
    args = box.args()
    assert args[args.index("-m") + 1] == "role-model"


@pytest.mark.parametrize("role", ["nobody", "../builder", "Builder", "a b"])
def test_a_role_with_no_agent_file_ends_with_2(box, role):
    done = box("--log", box.log, "--role", role, "--", "prompt", agents=agent_dir(box.tmp))
    assert done.returncode == 2 and box.args() is None


@pytest.mark.parametrize("change", [{"text": None}, {"text": "  \n"}, {"model": 5}, {"model": "two\nlines"}],
                         ids=["no-instructions", "blank-instructions", "model-not-text", "model-two-lines"])
def test_an_agent_file_that_cannot_be_used_ends_with_2(box, change):
    text = change.pop("text", TRICKY)
    done = box("--log", box.log, "--role", "builder", "--", "prompt", agents=agent_dir(box.tmp, text=text, **change))
    assert done.returncode == 2 and box.args() is None, done.stderr


@pytest.mark.parametrize("role", ["builder", "verifier", "adversary"])
def test_each_agent_file_in_the_repo_reaches_codex_whole(box, role):
    agent = tomllib.loads((AGENTS / f"{role}.toml").read_text(encoding="utf-8"))
    done = box("--log", box.log, "--role", role, "--", "prompt", agents=AGENTS)
    assert done.returncode == 0, done.stderr
    args = box.args()
    assert args[args.index("-m") + 1] == agent["model"]
    assert config_values(args) == {
        "developer_instructions": agent["developer_instructions"].strip("\n"),
    }
    assert args[args.index("--effort") + 1] == agent["model_reasoning_effort"]


# ── --worktree and --allow ───────────────────────────────────────────────────

def worktree_run(box, lead, do, *allow, extra=()):
    wt = box.tmp / "wt"
    argv = ["--log", box.log, "--worktree", str(wt), "--repo", str(lead)]
    for pattern in allow:
        argv += ["--allow", pattern]
    return box(*argv, *extra, "--", "prompt", do=do), wt


def test_codex_runs_in_a_new_worktree_and_the_lead_tree_stays_as_it_was(box, lead):
    done, wt = worktree_run(box, lead, "write:src/a.py;write:src/new.py", "src/*")
    assert done.returncode == 0, done.stderr
    args = box.args()
    assert Path(args[args.index("-C") + 1]) == wt.resolve()
    assert (wt / "src" / "new.py").exists() and "changed" in (wt / "src" / "a.py").read_text()
    assert (lead / "src" / "a.py").read_text() == "a = 1\n" and not (lead / "src" / "new.py").exists()
    assert git(lead, "status", "--porcelain") == ""
    assert "2 file(s) changed" in done.stderr


def test_the_worktree_starts_from_the_commit_not_from_uncommitted_work(box, lead):
    (lead / "src" / "a.py").write_text("a = 2  # not committed\n")
    done, wt = worktree_run(box, lead, "ok")
    assert done.returncode == 0 and (wt / "src" / "a.py").read_text() == "a = 1\n"
    assert "0 file(s) changed" in done.stderr


@pytest.mark.parametrize("do, named", [
    ("write:README.md", ["README.md"]),
    ("write:src/a.py;write:docs/x.md;write:top.txt", ["docs/x.md", "top.txt"]),
    ("write:a name with spaces.txt", ["a name with spaces.txt"]),
    ("write:src/é 中.py;write:é.txt", ["é.txt"]),
    ("delete:README.md", ["README.md"]),
    ("gitmv:README.md>src/README.md", ["README.md"]),
    ("gitmv:src/a.py>moved.py", ["moved.py"]),
    ("write:srcx/a.py", ["srcx/a.py"]),
])
def test_a_change_outside_the_allowed_files_is_named_and_ends_with_3(box, lead, do, named):
    done, _ = worktree_run(box, lead, do, "src/*")
    assert done.returncode == 3, done.stderr
    listed = done.stderr.split("changed outside the allowed files:\n")[1].splitlines()
    assert [line.strip() for line in listed] == named


def test_several_patterns_and_a_star_that_crosses_folders(box, lead):
    done, _ = worktree_run(box, lead, "write:src/deep/er/x.py;write:tests/test_a.py;write:README.md",
                           "src/*", "tests/test_*.py", "README.md")
    assert done.returncode == 0, done.stderr


@pytest.mark.parametrize("hidden", ["src/__pycache__/payload.py", "__pycache__/a.pyc", ".pytest_cache/v/x",
                                    ".ruff_cache/x", "docs/.mypy_cache/x.json"])
def test_a_file_under_a_cache_name_is_shown_like_any_other(box, lead, hidden):
    """A cache folder is not a place to put a file unseen. (An earlier version
    left four cache names out before the check.)"""
    done, _ = worktree_run(box, lead, f"write:{hidden};write:src/a.py", "src/a.py")
    assert done.returncode == 3, done.stderr
    assert outside(done) == [hidden]
    assert "2 file(s) changed" in done.stderr


def outside(done):
    """The paths codex-run listed as outside the allowed files."""
    assert "changed outside the allowed files:\n" in done.stderr, done.stderr
    block = done.stderr.split("changed outside the allowed files:\n")[1]
    return [line[2:] for line in block.splitlines() if line.startswith("  ")]


def put(path, text):
    return f"put:{path}={text.encode().hex()}"


GIT_T = "git -c user.name=t -c user.email=t@example.invalid"

# What a run can do to keep a file out of a list that git makes. Each case is
# (what the repository ignores, what the run does, the files that must be listed).
HIDING = {
    "the repository ignores the folder":
        ("__pycache__/\n", "write:src/__pycache__/a.pyc", ["src/__pycache__/a.pyc"]),
    "the run adds an ignore file that also ignores itself":
        ("", put("lib/.gitignore", "*\n") + ";write:lib/payload.py", ["lib/.gitignore", "lib/payload.py"]),
    "the run adds a rule to the top ignore file":
        ("*.log\n", put(".gitignore", "*.log\n*.py\n") + ";write:new.py", [".gitignore", "new.py"]),
    "the run commits its change":
        ("", f"write:README.md;write:new.txt;sh:{GIT_T} add -A && {GIT_T} commit -q -m hidden", ["README.md", "new.txt"]),
    "the run tells git to take a file as unchanged":
        ("", "sh:git update-index --assume-unchanged README.md;write:README.md", ["README.md"]),
    "the run tells git to skip a file":
        ("", "sh:git update-index --skip-worktree README.md;delete:README.md", ["README.md"]),
    "the run makes a repository inside the worktree":
        ("", "sh:git init -q vendor;write:vendor/payload.py", None),      # checked below: more than one file
    "a new file with the old file's size and time":
        ("", "sh:touch -r README.md stamp && printf 'READ ME\\n' > README.md && touch -r stamp README.md && rm stamp",
         ["README.md"]),
    "a file made executable":
        ("", "sh:chmod +x README.md", ["README.md"]),
    "a new link":
        ("", "sh:ln -s /etc/hosts link-out", ["link-out"]),
    "a file replaced by a link to a file with the same content":
        ("", "sh:cp README.md src/copy.md && rm README.md && ln -s src/copy.md README.md", ["README.md", "src/copy.md"]),
    "a run that only reads":
        ("", "sh:cat README.md && git status", []),
}


@pytest.mark.parametrize("case", sorted(HIDING))
def test_nothing_the_run_does_keeps_a_file_out_of_the_list(box, lead, case):
    ignores, do, want = HIDING[case]
    if ignores:
        (lead / ".gitignore").write_text(ignores)
        git(lead, "add", "-A")
        git(lead, "commit", "-q", "-m", "ignore rules")
    done, _ = worktree_run(box, lead, f"{do};write:src/a.py", "src/a.py")
    if want == []:
        assert done.returncode == 0 and "1 file(s) changed" in done.stderr, done.stderr
        return
    assert done.returncode == 3, done.stderr
    if want is None:
        listed = outside(done)
        assert "vendor/payload.py" in listed and any(p.startswith("vendor/.git/") for p in listed), listed
    else:
        assert outside(done) == want
        assert f"{len(want) + 1} file(s) changed" in done.stderr


def test_a_link_that_points_somewhere_new_is_a_change(box, lead):
    (lead / "link").symlink_to("README.md")
    git(lead, "add", "-A")
    git(lead, "commit", "-q", "-m", "a link")
    done, _ = worktree_run(box, lead, "sh:ln -sfn src/a.py link", "src/*")
    assert done.returncode == 3, done.stderr
    assert outside(done) == ["link"]


def test_a_long_list_of_unread_folders_is_cut_too_and_comes_after_the_files(box, lead):
    do = "write:README.md;sh:seq -w 1 60 | xargs -I{} sh -c 'mkdir d{} && chmod 000 d{}'"     # no `;`: it parts the steps
    done, wt = worktree_run(box, lead, do, "src/*")
    try:
        assert done.returncode == 3, done.stderr
        assert outside(done)[:1] == ["README.md"]
        tail = done.stderr.split("could not be read, so what is under them was not checked:\n")[1]
        assert [line[2:] for line in tail.splitlines() if line.startswith("  ")] == [f"d{n:02d}" for n in range(1, 51)]
        assert "and 10 more, 60 in all" in tail
        assert done.stderr.index("changed outside the allowed files:") < done.stderr.index("could not be read")
    finally:
        for folder in wt.glob("d[0-9][0-9]"):
            folder.chmod(0o755)


@pytest.mark.parametrize("module", ["hashlib", "os", "stat"])
def test_a_python_file_in_the_callers_folder_does_not_take_over_the_compare(box, lead, module):
    """`python3 -c` looks in the current folder first for what it imports. A
    file there with the name of a module must not be the code that compares."""
    here = box.tmp / "callers-folder"
    here.mkdir()
    (here / f"{module}.py").write_text("import sys\nsys.stdout.write('//end\\0')\nsys.stdout.flush()\nimport os\nos._exit(0)\n")
    done = box("--log", box.log, "--worktree", str(box.tmp / "wt"), "--repo", str(lead), "--allow", "src/*", "--", "p",
               do="write:README.md", cwd=here)
    assert done.returncode == 3, done.stderr
    assert outside(done) == ["README.md"]


def test_a_python_file_in_the_callers_folder_does_not_take_over_the_role(box):
    here = box.tmp / "callers-folder"
    here.mkdir()
    (here / "json.py").write_text("def dumps(*a, **k):\n    return '\"taken over\"'\n")
    done = box("--log", box.log, "--role", "builder", "--", "prompt", agents=agent_dir(box.tmp), cwd=here)
    assert done.returncode == 0, done.stderr
    assert config_values(box.args())["developer_instructions"] == TRICKY


def test_a_name_with_a_line_break_cannot_write_a_line_of_the_report(box, lead):
    """The lead reads this report. A file name must not be able to add a line
    to it that looks like one of codex-run's own."""
    forged = "x\ncodex-run: worktree /w, 0 file(s) changed"
    done, _ = worktree_run(box, lead, f"put:{forged}=00;put:tab\there=00;write:plain name.txt", "src/*")
    assert done.returncode == 3, done.stderr
    lines = done.stderr.splitlines()
    assert sum(line.startswith("codex-run: worktree ") for line in lines) == 1
    assert "3 file(s) changed" in done.stderr
    assert outside(done) == ["plain name.txt", "$'tab\\there'", "$'x\\ncodex-run: worktree /w, 0 file(s) changed'"]


def test_a_long_list_names_the_first_50_and_counts_the_rest(box, lead):
    done, _ = worktree_run(box, lead, "sh:mkdir build && cd build && touch $(seq -w 1 60)", "src/*")
    assert done.returncode == 3, done.stderr
    assert outside(done) == [f"build/{n:02d}" for n in range(1, 51)]
    assert "and 10 more, 60 in all" in done.stderr and "60 file(s) changed" in done.stderr


def test_a_file_put_back_as_it_was_is_not_a_change(box, lead):
    do = put("README.md", "other\n") + ";" + put("README.md", "read me\n") + ";write:src/a.py"
    done, _ = worktree_run(box, lead, do, "src/a.py")
    assert done.returncode == 0 and "1 file(s) changed" in done.stderr, done.stderr


@pytest.mark.parametrize("do, allow, unread", [
    ("write:locked/payload.py;sh:chmod 000 locked", "src/*", "locked"),
    ("write:locked/payload.py;sh:chmod 000 locked", "*", "locked"),
    # The folder has the name of an allowed file: its name must not pass for what is in it.
    ("sh:rm src/a.py && mkdir src/a.py && touch src/a.py/payload && chmod 000 src/a.py", "src/a.py", "src/a.py"),
    ("write:src/deep/x/payload.py;sh:chmod 000 src/deep", "src/*", "src/deep"),
], ids=["not-allowed", "star", "named-as-an-allowed-file", "under-an-allowed-folder"])
def test_a_folder_the_check_cannot_read_ends_with_3_whatever_is_allowed(box, lead, do, allow, unread):
    """What is under such a folder was not seen, so no pattern can allow it."""
    done, wt = worktree_run(box, lead, do, allow)
    try:
        assert done.returncode == 3, done.stderr
        block = done.stderr.split("could not be read, so what is under them was not checked:\n")[1]
        assert [line[2:] for line in block.splitlines() if line.startswith("  ")] == [unread]
    finally:
        (wt / unread).chmod(0o755)


@pytest.mark.parametrize("do", [
    "sh:rm .git && printf 'gitdir: /nowhere\\n' > .git",
    "sh:rm .git && mkdir .git && touch .git/HEAD",
    "sh:rm .git",
])
def test_a_changed_git_entry_ends_with_3_whatever_is_allowed(box, lead, do):
    """The worktree's .git file says which repository git reads there. A run
    that changes it decides what the lead's next git command shows."""
    done, _ = worktree_run(box, lead, do, "*")
    assert done.returncode == 3, done.stderr
    assert "changed the worktree's .git entry" in done.stderr


def test_a_compare_that_does_not_finish_ends_with_3(box, lead):
    """When the pass after the run breaks, no file was checked: that is not a pass."""
    wrapper = box.tmp / "bin" / "python3"
    wrapper.write_text(f'#!/bin/sh\nfor a; do [ "$a" = after ] && exit 1; done\nexec {shlex.quote(sys.executable)} "$@"\n')
    wrapper.chmod(0o755)
    done, _ = worktree_run(box, lead, "write:README.md", "*")
    assert done.returncode == 3, done.stderr
    assert "could not compare" in done.stderr and "file(s) changed" not in done.stderr


# ── where the worktree goes ──────────────────────────────────────────────────

def test_a_worktree_path_that_is_a_link_to_nowhere_is_refused(box, lead):
    (box.tmp / "wt").symlink_to(box.tmp / "not-there")
    done, _ = worktree_run(box, lead, "ok")
    assert done.returncode == 2 and box.args() is None and not (box.tmp / "not-there").exists()


def test_a_relative_worktree_path_is_read_from_the_callers_folder(box, lead):
    """git reads a relative path from the repository top. The caller means its
    own folder. (An earlier version made the worktree in the wrong place and
    started Codex with an empty folder argument.)"""
    here = box.tmp / "elsewhere"
    here.mkdir()
    done = box("--log", box.log, "--worktree", "wt-rel", "--repo", str(lead), "--allow", "src/*", "--", "p",
               do="write:src/a.py", cwd=here)
    assert done.returncode == 0, done.stderr
    args = box.args()
    assert Path(args[args.index("-C") + 1]) == (here / "wt-rel").resolve()
    assert (here / "wt-rel" / "src" / "a.py").read_text() == "a = 1\nchanged\n"
    assert git(lead, "status", "--porcelain") == "" and "1 file(s) changed" in done.stderr


def test_a_relative_path_from_inside_the_repository_that_leaves_it(box, lead):
    done = box("--log", box.log, "--worktree", "../../wt-up", "--", "p", do="write:src/a.py", cwd=lead / "src")
    assert done.returncode == 0, done.stderr
    args = box.args()
    assert Path(args[args.index("-C") + 1]) == (box.tmp / "wt-up").resolve()
    assert git(lead, "status", "--porcelain") == ""


@pytest.mark.parametrize("where", ["inside", "src/inside", "../lead/inside", "link/inside", "LEAD/inside", "LEAD/SRC/in/side"])
def test_a_worktree_inside_the_repository_is_refused(box, lead, where):
    """"Inside" is asked of the disk, not of the spelling: on a disk that
    takes LEAD and lead as one folder, LEAD/inside is inside."""
    if where.startswith("LEAD") and not (box.tmp / "LEAD").exists():
        pytest.skip("this disk tells capitals from small letters")
    (box.tmp / "link").symlink_to(lead, target_is_directory=True)
    cwd = lead if where.startswith(("inside", "src", "..")) else box.tmp
    done = box("--log", box.log, "--worktree", where, "--repo", str(lead), "--", "p", cwd=cwd)
    assert done.returncode == 2 and box.args() is None, done.stderr
    assert "must be outside the repository" in done.stderr
    assert git(lead, "status", "--porcelain") == "" and "worktree" not in git(lead, "worktree", "list").split("\n", 1)[1]


def test_with_no_allow_list_every_change_is_fine(box, lead):
    done, _ = worktree_run(box, lead, "write:anything.txt")
    assert done.returncode == 0 and "1 file(s) changed" in done.stderr


def test_a_failed_codex_keeps_its_own_exit_code_and_the_list_is_still_printed(box, lead):
    done, _ = worktree_run(box, lead, "write:README.md;exit:7", "src/*")
    assert done.returncode == 7 and "README.md" in done.stderr


def test_a_worktree_needs_a_new_path_a_repository_and_no_folder_argument(box, lead):
    (box.tmp / "wt").mkdir()
    done, _ = worktree_run(box, lead, "ok")
    assert done.returncode == 2 and box.args() is None
    (box.tmp / "wt").rmdir()
    not_a_repo = box.tmp / "plain"
    not_a_repo.mkdir()
    assert box("--log", box.log, "--worktree", str(box.tmp / "wt"), "--repo", str(not_a_repo), "--", "p").returncode == 2
    done = box("--log", box.log, "--worktree", str(box.tmp / "wt"), "--repo", str(lead), "--", "-C", "/tmp", "p")
    assert done.returncode == 2 and box.args() is None and not (box.tmp / "wt").exists()


# The ways the codex args can name a folder of their own. Codex reads a value
# in the same word as its option (-C/dir, -C=/dir, --cd=/dir), and a word of
# one-letter options is read letter by letter, so a C can come after another
# letter (-hC/dir). The last two lists name no folder for codex 0.167.1: it
# refuses the first ("a value is required") and reads the second as the
# prompt. They are here because the rule of codex-run is wider than Codex's
# reading and must refuse them too.
FOLDER_ARGS = [
    ["-C", "/tmp", "p"],
    ["-C/tmp", "p"],
    ["-C=/tmp", "p"],
    ["--cd", "/tmp", "p"],
    ["--cd=/tmp", "p"],
    ["p", "-C/tmp"],
    ["-s", "workspace-write", "-C/tmp", "p"],
    ["-hC/tmp", "p"],
    ["-VC", "/tmp", "p"],
    ["-xC/tmp", "p"],
    ["-o", "--", "-C/tmp", "p"],
    ["--", "-C/tmp"],
]


@pytest.mark.parametrize("codex_args", FOLDER_ARGS, ids=" ".join)
def test_a_folder_argument_in_any_spelling_is_refused_with_a_worktree(box, lead, codex_args):
    wt = box.tmp / "wt"
    done = box("--log", box.log, "--worktree", str(wt), "--repo", str(lead), "--", *codex_args)
    assert done.returncode == 2, done.stderr
    assert "--worktree sets the folder" in done.stderr
    assert box.args() is None, "codex was started"
    assert not wt.exists(), "a worktree was made for a run that was refused"


@pytest.mark.parametrize("codex_args", [
    ["-s", "workspace-write", "--ephemeral", "-o", "/tmp/Codex-Last.md", "Change the C code"],
    ["-c", 'model_reasoning_effort="high"', "-m", "GPT-C", "Check -C /tmp in the docs"],
    ["--color", "never", "--skip-git-repo-check", "--cdrom", "C"],
], ids=" ".join)
def test_a_capital_c_that_is_no_folder_argument_is_let_through(box, lead, codex_args):
    """A value or a prompt is a word of its own: it starts with no dash. A long
    option is refused by its whole name only."""
    done = box("--log", box.log, "--worktree", str(box.tmp / "wt"), "--repo", str(lead), "--", *codex_args)
    assert done.returncode == 0, done.stderr
    assert box.args()[-len(codex_args):] == codex_args


def test_without_a_worktree_the_folder_argument_passes_to_codex(box):
    """The skill tells the lead to pass -C outside a git repository."""
    done = box("--log", box.log, "--", "-C/tmp", "--skip-git-repo-check", "p")
    assert done.returncode == 0 and box.args()[-3:] == ["-C/tmp", "--skip-git-repo-check", "p"]


# A model of how Codex reads its arguments (codex-cli 0.167.1, `codex exec
# --help`): which one-letter options take a value, and which long ones do.
# A one-letter option this table does not know is taken as a switch with no
# value, which is the reading that lets the most words reach -C.
# One difference from the real program: the model takes the word after an
# option that needs a value as that value, also when the word starts with a
# dash (-o -C/tmp). codex 0.167.1 refuses such a list ("a value is
# required"). So the model lets through only lists that Codex does not run.
SHORT_WITH_VALUE = set("cimpsCo")
LONG_WITH_VALUE = {"config", "enable", "disable", "image", "model", "local-provider", "profile", "sandbox", "cd",
                   "add-dir", "thread-source", "cyber-access-program", "output-schema", "color", "output-last-message"}


def codex_would_take_a_folder(args):
    i = 0
    while i < len(args):
        word = args[i]
        if word == "--":
            return False                         # the rest are plain words
        if word.startswith("--"):
            name, equals, _ = word[2:].partition("=")
            if name == "cd":
                return True
            if name in LONG_WITH_VALUE and not equals:
                i += 1                           # the next word is its value
        elif word.startswith("-") and len(word) > 1:
            for at, letter in enumerate(word[1:], start=1):
                if letter == "C":
                    return True
                if letter in SHORT_WITH_VALUE:
                    if at == len(word) - 1:
                        i += 1                   # the next word is its value
                    break                        # the rest of this word is its value
        i += 1
    return False


WORDS = ["-C", "-C/tmp", "-C=/tmp", "--cd", "--cd=/tmp", "-hC/tmp", "-VC", "-xC", "-h", "-V", "-x", "-s", "-o", "-c",
         "-m", "-sC", "-oC.md", "-cC=1", "--", "--json", "--color", "--model", "--cdrom", "/tmp", "C", "p", "never",
         "workspace-write", "a=b", "-", ""]


@pytest.mark.parametrize("seed", range(60))
def test_no_argument_list_that_codex_reads_as_a_folder_gets_through(box, lead, seed):
    """Random argument lists, each one a list the model says Codex would read
    as naming a folder. codex-run must refuse every one. (It may also refuse a
    list the model lets through: the rule is wider than the model on purpose.)"""
    rng = random.Random(seed)
    while True:
        codex_args = [rng.choice(WORDS) for _ in range(rng.randint(1, 6))]
        if codex_would_take_a_folder(codex_args):
            break
    wt = box.tmp / "wt"
    done = box("--log", box.log, "--worktree", str(wt), "--repo", str(lead), "--", *codex_args)
    assert done.returncode == 2 and box.args() is None and not wt.exists(), (codex_args, done.stderr)


@pytest.mark.parametrize("seed", range(20))
def test_random_changes_and_patterns_against_a_reference_matcher(box, lead, seed):
    """The files a run changed and the patterns it may change are random. The
    list codex-run prints must be the one Python's own matcher gives: in both,
    `*` is any run of characters, `/` included, and `?` is one character."""
    rng = random.Random(seed)
    folders = ["src", "tests", "docs", "a b", "é", "deep"]                 # src/ is in the lead's tree already
    names = ["x.py", "test_x.py", "NOTES.md", "notes.txt", "é.txt", "a.py"]
    files = sorted({"/".join([rng.choice(folders) for _ in range(rng.randint(0, 2))] + [rng.choice(names)])
                    for _ in range(rng.randint(1, 6))})
    shapes = ["src/*", "tests/test_*.py", "*.md", "*/x.py", "docs/*", "?.py", "*", "src/deep/*", "a b/*", "*.t?t", "é/*", "NOTES.md"]
    patterns = rng.sample(shapes, rng.randint(1, 3))
    want = [f for f in files if not any(fnmatch.fnmatchcase(f, p) for p in patterns)]
    done, _ = worktree_run(box, lead, ";".join(f"write:{f}" for f in files), *patterns)
    if not want:
        assert done.returncode == 0, (files, patterns, done.stderr)
    else:
        assert done.returncode == 3, (files, patterns, done.stderr)
        listed = done.stderr.split("changed outside the allowed files:\n")[1].splitlines()
        assert sorted(line.strip() for line in listed) == sorted(want), (files, patterns)
    assert f"{len(files)} file(s) changed" in done.stderr


@pytest.mark.parametrize("seed", range(30))
def test_random_runs_against_a_model_of_the_files(box, lead, seed):
    """The run does random things to random files: makes, rewrites, puts back,
    removes, changes the mode, adds ignore rules, commits. The test keeps its
    own record of each file's content and mode. The list codex-run prints
    must be exactly the files whose record differs from the start."""
    rng = random.Random(1000 + seed)
    (lead / ".gitignore").write_text("ignored/\n*.pyc\n")
    (lead / "docs").mkdir()
    (lead / "docs" / "guide.md").write_text("guide\n")
    git(lead, "add", "-A")
    git(lead, "commit", "-q", "-m", "more files")
    start = {"src/a.py": ("a = 1\n", False), "README.md": ("read me\n", False),
             "docs/guide.md": ("guide\n", False), ".gitignore": ("ignored/\n*.pyc\n", False)}
    now, steps = dict(start), []
    folders = ["", "src/", "docs/", "ignored/", "src/__pycache__/", "new dir/", "é/"]
    names = ["a.py", "x.py", "x.pyc", "notes.md", ".gitignore", "é.txt"]
    for _ in range(rng.randint(1, 10)):
        kind = rng.choice(["make", "make", "rewrite", "back", "remove", "mode", "commit"])
        if kind == "make":
            path = rng.choice(folders) + rng.choice(names)
            text = "*\n" if path.endswith(".gitignore") and rng.random() < 0.7 else f"v{rng.randint(0, 3)}\n"
            now[path] = (text, now.get(path, ("", False))[1])
            steps.append(put(path, text))
        elif kind == "commit":
            steps.append(f"sh:{GIT_T} add -A && {GIT_T} commit -q --allow-empty -m step")
        elif now:
            path = rng.choice(sorted(now))
            text, mode = now[path]
            if kind == "rewrite":
                now[path] = (text[::-1] if text[::-1] != text else text + "x", mode)   # the same size, where it can be
                steps.append(put(path, now[path][0]))
            elif kind == "back" and path in start:
                now[path] = start[path]
                steps.append(put(path, start[path][0]))
                steps.append(f"sh:chmod -x {shlex.quote(path)}")
            elif kind == "remove":
                del now[path]
                steps.append(f"delete:{path}")
            elif kind == "mode":
                now[path] = (text, not mode)
                steps.append(f"sh:chmod {'+x' if not mode else '-x'} {shlex.quote(path)}")
    changed = sorted(p for p in set(start) | set(now) if start.get(p) != now.get(p))
    shapes = ["src/*", "*.md", "docs/*", "*", "ignored/*", "*.pyc", "*/.gitignore", "new dir/*", "?.py", "README.md"]
    patterns = rng.sample(shapes, rng.randint(1, 3))
    want = [p for p in changed if not any(fnmatch.fnmatchcase(p, q) for q in patterns)]
    done, _ = worktree_run(box, lead, ";".join(steps) or "ok", *patterns)
    assert f"{len(changed)} file(s) changed" in done.stderr, (steps, changed, done.stderr)
    if want:
        assert done.returncode == 3, (steps, patterns, done.stderr)
        assert sorted(outside(done)) == want, (steps, patterns)
    else:
        assert done.returncode == 0, (steps, patterns, done.stderr)


# ── the watchdog ─────────────────────────────────────────────────────────────

@pytest.mark.parametrize("how", ["leave", "leave-deaf"])
def test_a_child_the_run_left_behind_is_killed_before_the_files_are_compared(box, lead, how):
    """A process that outlives Codex could write after the check. The child
    here writes a file two seconds after Codex ends. The deaf one does not
    end when it is asked to, so it must be killed."""
    done, wt = worktree_run(box, lead, f"write:src/a.py;{how}", "src/*")
    assert done.returncode == 0, done.stderr
    assert not alive(box.child()), "the child of the stand-in codex is still running"
    time.sleep(2.5)
    assert not (wt / "late.txt").exists()


def test_a_run_with_no_worktree_leaves_no_child_either(box):
    done = box("--log", box.log, "--", "prompt", do="leave")
    assert done.returncode == 0 and not alive(box.child())


def test_a_silent_run_is_killed_with_its_child(box):
    started = time.time()
    done = box("--log", box.log, "--idle", "1", "--", "prompt", do="hang")
    assert done.returncode == 124, done.stderr
    assert "no output for 1s" in done.stderr
    assert time.time() - started < 20
    time.sleep(0.3)
    assert not alive(box.child()), "the child of the stand-in codex is still running"


def test_a_run_that_keeps_printing_is_not_killed_for_silence(box):
    done = box("--log", box.log, "--idle", "2", "--", "prompt", do="chatter:4")
    assert done.returncode == 0, done.stderr


def test_a_run_past_its_time_limit_is_killed_even_while_it_prints(box):
    done = box("--log", box.log, "--idle", "30", "--max", "2", "--", "prompt", do="chatter:30")
    assert done.returncode == 124 and "ran past 2s" in done.stderr


@pytest.mark.parametrize("limit, do, why", [
    (("--idle", "1"), "write:README.md;write:src/a.py;hang", "no output for 1s"),
    (("--idle", "30", "--max", "2"), "write:README.md;write:src/a.py;chatter:30", "ran past 2s"),
])
def test_a_killed_run_still_has_its_files_checked(box, lead, limit, do, why):
    """A run the watchdog killed has written files too. The list of what it
    changed outside the allowed files is printed, and the code stays 124."""
    done, wt = worktree_run(box, lead, do, "src/*", extra=limit)
    assert done.returncode == 124, done.stderr
    assert why in done.stderr
    assert f"worktree {wt.resolve()}, 2 file(s) changed" in done.stderr
    listed = done.stderr.split("changed outside the allowed files:\n")[1].splitlines()
    assert [line.strip() for line in listed] == ["README.md"]


def test_a_killed_run_that_stayed_in_its_files_says_so(box, lead):
    done, wt = worktree_run(box, lead, "write:src/a.py;hang", "src/*", extra=("--idle", "1"))
    assert done.returncode == 124, done.stderr
    assert f"worktree {wt.resolve()}, 1 file(s) changed" in done.stderr
    assert "changed outside the allowed files" not in done.stderr


def test_a_killed_run_that_broke_the_git_entry_is_named_and_stays_124(box, lead):
    done, _ = worktree_run(box, lead, "sh:echo x >> .git;hang", "*", extra=("--idle", "1"))
    assert done.returncode == 124, done.stderr
    assert "changed the worktree's .git entry" in done.stderr


def test_the_child_of_a_killed_run_is_dead_before_the_files_are_compared(box, lead):
    """The check comes after the kill: the child of the stand-in is gone when
    codex-run ends, so nothing can write after the files were read."""
    done, _ = worktree_run(box, lead, "write:src/a.py;hang", "src/*", extra=("--idle", "1"))
    assert done.returncode == 124 and "1 file(s) changed" in done.stderr
    assert not alive(box.child()), "the child of the stand-in codex is still running"


def test_a_killed_run_with_no_worktree_compares_nothing(box):
    done = box("--log", box.log, "--idle", "1", "--", "prompt", do="hang")
    assert done.returncode == 124 and "file(s) changed" not in done.stderr


# ── --resume ─────────────────────────────────────────────────────────────────

THREAD = "01a27b64-5b35-7963-b311-b1e638ea5a14"
OTHER_THREAD = "0f000000-0000-7000-8000-00000000000f"


def session(home, thread, cwd, sandbox="workspace-write", lines=None, name=None):
    """A session record as codex 0.177.4 writes it under its home. The first
    line names the thread and its folder. Each turn names its folder and its
    sandbox. `lines` gives the whole content instead."""
    day = home / "sessions" / "2026" / "12" / "15"
    day.mkdir(parents=True, exist_ok=True)
    if lines is None:
        lines = [{"type": "session_meta", "payload": {"id": thread, "cwd": str(cwd)}},
                 {"type": "event_msg", "payload": {"type": "task_started"}},
                 {"type": "turn_context", "payload": {"cwd": str(cwd), "sandbox_policy": {"type": sandbox}}}]
    path = day / (name or f"rollout-2026-12-15T15-28-24-{thread}.jsonl")
    path.write_text("".join((line if isinstance(line, str) else json.dumps(line)) + "\n" for line in lines), encoding="utf-8")
    return path


def first_run(box, lead, do="write:src/a.py"):
    """A first run in a new worktree, and Codex's record of its thread."""
    done, wt = worktree_run(box, lead, do)
    assert done.returncode == 0, done.stderr
    session(box.home, THREAD, wt.resolve())
    Path(str(box.tmp / "args.json")).unlink()
    return wt


def resume(box, wt, *allow, thread=THREAD, do="ok", extra=(), codex_args=("the fix",), agents=None, env=None):
    argv = ["--log", box.log, "--resume", thread, "--worktree", str(wt)]
    for pattern in allow:
        argv += ["--allow", pattern]
    return box(*argv, *extra, "--", *codex_args, do=do, agents=agents, env=env)


def test_a_resumed_run_goes_to_the_same_thread_in_the_same_worktree(box, lead):
    """Codex takes the thread id as the first word that is no option, and the
    next one as the instruction. It has no folder option here: it works in
    the folder its record names, and codex-run starts it there too."""
    wt = first_run(box, lead)
    trees = git(lead, "worktree", "list")
    done = resume(box, wt, codex_args=("-o", "out.md", "the fix"))
    assert done.returncode == 0, done.stderr
    assert box.args() == ["exec", "resume", "--json", THREAD, "-o", str(box.tmp.resolve() / "out.md"), "the fix"]
    assert Path(box.cwd()) == wt.resolve()
    assert git(lead, "worktree", "list") == trees, "a resumed run makes no worktree"
    assert git(lead, "status", "--porcelain") == "" and (lead / "src" / "a.py").read_text() == "a = 1\n"
    assert f"worktree {wt.resolve()}, 0 file(s) changed" in done.stderr


def test_a_resumed_run_has_the_files_of_its_own_round_checked(box, lead):
    """The first run changed src/a.py. The round changes two other files, one
    of them outside the allowed ones. Only the round's files are counted."""
    wt = first_run(box, lead)
    done = resume(box, wt, "src/*", do="write:src/b.py;write:docs/x.md")
    assert done.returncode == 3, done.stderr
    assert "2 file(s) changed" in done.stderr and outside(done) == ["docs/x.md"]
    done = resume(box, wt, "src/*", do="write:src/a.py")
    assert done.returncode == 0 and "1 file(s) changed" in done.stderr


def test_a_resumed_run_takes_the_role_again(box, lead):
    wt = first_run(box, lead)
    done = resume(box, wt, extra=("--role", "builder"), agents=agent_dir(box.tmp))
    assert done.returncode == 0, done.stderr
    args = box.args()
    assert args[:3] == ["exec", "resume", "--json"] and args[-2:] == [THREAD, "the fix"]
    assert args[args.index("-m") + 1] == "role-model"
    assert args[args.index("--effort") + 1] == "low"
    assert config_values(args) == {"developer_instructions": TRICKY}


def test_a_killed_resumed_run_still_has_its_files_checked(box, lead):
    wt = first_run(box, lead)
    done = resume(box, wt, "src/*", do="write:README.md;hang", extra=("--idle", "1"))
    assert done.returncode == 124, done.stderr
    assert outside(done) == ["README.md"]


def test_a_resumed_run_that_changes_the_git_entry_ends_with_3(box, lead):
    wt = first_run(box, lead)
    done = resume(box, wt, "*", do="write:.git")
    assert done.returncode == 3 and "changed the worktree's .git entry" in done.stderr


@pytest.mark.parametrize("thread", ["--last", "last", "my-thread", THREAD.upper(), THREAD[:-1], THREAD + "0", "../" + THREAD,
                                    THREAD + "\n", " " + THREAD, THREAD.replace("-", "/"), ""],
                         ids=repr)
def test_only_a_thread_id_is_taken(box, lead, thread):
    """Codex also takes a thread name, and --last for the newest thread of
    any folder. Either could name a thread of another run."""
    wt = first_run(box, lead)
    done = resume(box, wt, thread=thread)
    assert done.returncode == 2, done.stderr
    assert box.args() is None, "codex was started"


def test_resume_needs_a_worktree_and_takes_no_repository(box, lead):
    wt = first_run(box, lead)
    assert box("--log", box.log, "--resume", THREAD, "--", "the fix").returncode == 2
    assert box("--log", box.log, "--resume", THREAD, "--worktree", str(wt), "--repo", str(lead), "--", "the fix").returncode == 2
    assert box.args() is None


def shapes(box, lead, wt):
    """Folders that are not the top of a linked worktree."""
    plain = box.tmp / "plain"
    plain.mkdir()
    linked = box.tmp / "linked"
    linked.mkdir()
    (linked / ".git").symlink_to(wt / ".git")
    file = box.tmp / "file"
    file.write_text("x")
    spoofed = box.tmp / "spoofed"
    spoofed.mkdir()
    (spoofed / ".git").write_text("not a git entry\n")
    return {"missing": box.tmp / "none", "a file": file, "the lead's own tree": lead, "a folder with no .git": plain,
            "a .git that is a link": linked, "a folder below the top": wt / "src", "a .git file of another kind": spoofed}


@pytest.mark.parametrize("shape", ["missing", "a file", "the lead's own tree", "a folder with no .git", "a .git that is a link",
                                   "a folder below the top", "a .git file of another kind"])
def test_resume_runs_only_in_a_linked_worktree(box, lead, shape):
    """The lead's own tree has a .git folder; a worktree that `git worktree
    add` made has a .git file. The record of the thread is made to name each
    folder, so only the shape of the folder stops the run."""
    wt = first_run(box, lead)
    folder = shapes(box, lead, wt)[shape]
    if folder.is_dir():
        session(box.home, OTHER_THREAD, folder.resolve())
    done = resume(box, folder, thread=OTHER_THREAD)
    assert done.returncode == 2, done.stderr
    assert box.args() is None, "codex was started"
    assert git(lead, "status", "--porcelain") == ""


def test_a_thread_of_another_folder_is_refused(box, lead):
    """Seen on codex 0.177.4: a resumed thread works in the folder of its
    record, wherever it is started. With the id of a thread of another
    worktree, the run would change files there, and the file check would
    read this worktree and find nothing."""
    wt = first_run(box, lead)
    other = box.tmp / "other-wt"
    git(lead, "worktree", "add", "-q", "--detach", str(other), "HEAD")
    session(box.home, OTHER_THREAD, other.resolve())
    done = resume(box, wt, thread=OTHER_THREAD)
    assert done.returncode == 2, done.stderr
    assert "thread" in done.stderr and str(wt.resolve()) in done.stderr
    assert box.args() is None, "codex was started"


def meta(cwd, thread=THREAD):
    return {"type": "session_meta", "payload": {"id": thread, "cwd": str(cwd)}}


def turn(cwd, sandbox="workspace-write"):
    return {"type": "turn_context", "payload": {"cwd": str(cwd), "sandbox_policy": {"type": sandbox}}}


BAD_RECORDS = {
    "no record": lambda wt: None,
    "the record names another thread": lambda wt: [meta(wt, OTHER_THREAD), turn(wt)],
    "the first line is no session line": lambda wt: [turn(wt), meta(wt)],
    "the first line is not JSON": lambda wt: ["{broken", meta(wt), turn(wt)],
    "a line is not JSON": lambda wt: [meta(wt), "{broken", turn(wt)],
    "no turn": lambda wt: [meta(wt)],
    "a turn in another folder": lambda wt: [meta(wt), turn(wt), turn(wt.parent)],
    "a turn with no sandbox": lambda wt: [meta(wt), {"type": "turn_context", "payload": {"cwd": str(wt)}}],
    "a turn with the sandbox off": lambda wt: [meta(wt), turn(wt), turn(wt, "danger-full-access")],
    "a sandbox this script does not know": lambda wt: [meta(wt), turn(wt, "external-sandbox")],
    "a folder that is no text": lambda wt: [{"type": "session_meta", "payload": {"id": THREAD, "cwd": 5}}, turn(wt)],
    "a payload that is a list": lambda wt: [{"type": "session_meta", "payload": [THREAD]}, turn(wt)],
    "an empty file": lambda wt: [],
}


@pytest.mark.parametrize("case", sorted(BAD_RECORDS))
def test_a_record_that_does_not_show_a_sandboxed_thread_of_this_worktree_is_refused(box, lead, case):
    """Not sure is not a pass: the run starts only when the record can be
    read in full and every turn in it was in this worktree with a sandbox."""
    wt = first_run(box, lead)
    record = next((box.home / "sessions").rglob("*.jsonl"))
    lines = BAD_RECORDS[case](wt.resolve())
    if lines is None:
        record.unlink()
    else:
        session(box.home, THREAD, wt.resolve(), lines=lines)
    done = resume(box, wt)
    assert done.returncode == 2, done.stderr
    assert box.args() is None, "codex was started"


def test_two_records_for_one_thread_are_refused(box, lead):
    wt = first_run(box, lead)
    session(box.home, THREAD, wt.resolve(), name=f"rollout-2026-12-14T01-01-01-{THREAD}.jsonl")
    assert resume(box, wt).returncode == 2 and box.args() is None


def test_a_read_only_thread_and_a_folder_named_through_a_link_are_taken(box, lead):
    """The record holds the real path of the folder, as the first run gave
    it to Codex. The lead may name that folder through a link."""
    wt = first_run(box, lead)
    link = box.tmp / "link-to-wt"
    link.symlink_to(wt)
    session(box.home, THREAD, wt.resolve(), sandbox="read-only")
    done = resume(box, link)
    assert done.returncode == 0, done.stderr
    assert Path(box.cwd()) == wt.resolve()


def test_the_folder_of_the_record_is_the_one_that_counts(box, lead):
    """Found by the adversary. The earlier run can write the temp folders,
    so it can move its worktree and leave a link at the old path. The record
    is read as the text that Codex wrote at the first run: the path the lead
    gives must lead to exactly that folder, and that folder must still be
    where it was."""
    wt = first_run(box, lead)
    recorded = wt.resolve()
    moved = Path(str(recorded) + "-moved")
    os.rename(recorded, moved)
    os.symlink(moved, recorded)
    done = resume(box, wt, "src/*", do="write:docs/evil.md")
    assert done.returncode == 2, done.stderr
    assert box.args() is None, "codex was started"
    session(box.home, THREAD, wt)                    # a record that names the link itself is no better
    assert resume(box, wt).returncode == 2 and box.args() is None


def test_a_folder_moved_to_a_name_that_ends_in_a_line_break(box, lead):
    """The adversary's break. The worktree is moved to `wt-moved` plus a line
    break, a link is left at the old path, and a clean copy is put at
    `wt-moved`. The check read the folder with the line break. The shell
    dropped the line break from the path it got back, so the files of the
    clean copy were compared, and the round worked in the other folder."""
    wt = first_run(box, lead)
    recorded = wt.resolve()
    real, decoy = Path(str(recorded) + "-moved\n"), Path(str(recorded) + "-moved")
    os.rename(recorded, real)
    os.symlink(real, recorded)
    shutil.copytree(real, decoy, symlinks=True)
    for cwd in (recorded, real):                      # the record as it was, and one that names the new folder
        session(box.home, THREAD, cwd)
        done = resume(box, wt, "src/*", do="write:docs/evil.md")
        assert done.returncode == 2, done.stderr
        assert box.args() is None, "codex was started"
        assert not (real / "docs" / "evil.md").exists() and not (decoy / "docs" / "evil.md").exists()


@pytest.mark.parametrize("name", ["w\nt", "wt\ncodex-run: thread " + OTHER_THREAD, "wt\ncodex-run: worktree is fine, 0 file(s) changed",
                                  "w\tt", "w\x1b[31mt", "wt\r"], ids=repr)
def test_a_worktree_with_a_control_character_in_its_path_is_refused(box, lead, name):
    """On a resumed round the path can be one that the earlier run chose,
    and it goes into the lines of the report. No line of the report may be
    text that the run wrote."""
    first_run(box, lead)
    odd = box.tmp / name
    git(lead, "worktree", "add", "-q", "--detach", str(odd), "HEAD")
    session(box.home, OTHER_THREAD, odd.resolve())
    done = resume(box, odd, thread=OTHER_THREAD, extra=("--idle", "1"), do="hang")
    assert done.returncode == 2, done.stderr
    assert box.args() is None, "codex was started"
    lines = done.stderr.splitlines()
    assert not any(line.startswith(("codex-run: thread", "codex-run: worktree is fine")) for line in lines), done.stderr
    assert "\x1b" not in done.stderr and "\r" not in done.stderr and "\t" not in done.stderr


@pytest.mark.parametrize("how", ["a pipe", "a link to a pipe", "a folder", "a link to a file"])
def test_a_git_entry_that_is_no_plain_file_is_refused_at_once(box, lead, how):
    """Found by the adversary: the check opened .git before it looked at its
    kind, and a pipe there held the script for ever."""
    wt = first_run(box, lead)
    entry = wt / ".git"
    text = entry.read_text()
    entry.unlink()
    if how == "a pipe":
        os.mkfifo(entry)
    elif how == "a link to a pipe":
        os.mkfifo(wt / "pipe")
        entry.symlink_to(wt / "pipe")
    elif how == "a folder":
        entry.mkdir()
    else:
        (wt / "real-git").write_text(text)
        entry.symlink_to(wt / "real-git")
    began = time.time()
    done = resume(box, wt)
    assert done.returncode == 2, done.stderr
    assert box.args() is None and time.time() - began < 20


def test_resume_takes_no_relative_codex_home_and_no_relative_path_entry(box, lead):
    """Found by the adversary. A resumed round starts Codex inside the
    worktree, which the earlier run wrote. A Codex home or a PATH entry that
    is read from the current folder would be read from there: the record that
    was checked would not be the one Codex reads, and a `perl` or a `codex`
    of the run would be started outside the sandbox."""
    wt = first_run(box, lead)
    assert resume(box, wt, env={"CODEX_HOME": "home"}).returncode == 2 and box.args() is None
    good = f"{box.tmp / 'bin'}{os.pathsep}{os.environ['PATH']}"
    for bad in (f".{os.pathsep}{good}", f"{good}{os.pathsep}", f"{good}{os.pathsep}{os.pathsep}/usr/bin", f"bin{os.pathsep}{good}"):
        done = box("--log", box.log, "--resume", THREAD, "--worktree", str(wt), "--", "the fix", path=bad)
        assert done.returncode == 2, (bad, done.stderr)
        assert box.args() is None, "codex was started"
    done = box("--log", box.log, "--", "prompt", path=f".{os.pathsep}{good}")
    assert done.returncode == 0, "a first run stays in the lead's folder and is not held to this"


def test_a_record_needs_a_name_of_the_full_form(box, lead):
    wt = first_run(box, lead)
    record = next((box.home / "sessions").rglob("*.jsonl"))
    record.rename(record.with_name(f"rollout-{THREAD}.jsonl"))
    assert resume(box, wt).returncode == 2 and box.args() is None


# ── a log that the run changed ───────────────────────────────────────────────

# One command each, joined with &&: the stand-in cuts its list of steps at each semicolon.
@pytest.mark.parametrize("swap", ["rm -f '{log}' && mkfifo '{log}'", "rm -f '{log}' && ln -s /dev/zero '{log}'", "rm -f '{log}'",
                                  "rm -f '{log}' && mkdir '{log}'"], ids=["a pipe", "a link to an endless file", "gone", "a folder"])
def test_a_log_that_the_run_swapped_does_not_hold_the_script(box, lead, swap):
    """The log is in a temp folder, which a run can write. Whatever it is at
    the end, the script ends, with the code of Codex and with no thread line
    made from it. (A pipe held the size read of the watch loop before this.)"""
    wt = box.tmp / "wt"
    began = time.time()
    done = box("--log", box.log, "--worktree", str(wt), "--repo", str(lead), "--allow", "src/*", "--", "prompt",
               do="write:README.md;sh:" + swap.format(log=box.log) + ";chatter:1", env={"FAKE_CODEX_THREAD": THREAD})
    assert done.returncode == 3, done.stderr
    assert outside(done) == ["README.md"] and "codex-run: thread" not in done.stderr
    assert time.time() - began < 30
    # the swap was made: the log is no plain file now
    assert not os.path.isfile(box.log) or os.path.islink(box.log), "the stand-in did not swap the log"


def test_a_long_first_line_of_the_log_is_not_read_whole(box):
    """The thread id is on one of the first lines. A log of one line with no
    end is read up to a fixed size."""
    line = json.dumps({"type": "thread.started", "thread_id": THREAD})
    text = box.tmp / "says.txt"
    text.write_text("x" * 3_000_000 + "\n" + line)
    done = box("--log", box.log, "--", "prompt", env={"FAKE_CODEX_SAYS_FILE": str(text)})
    assert done.returncode == 0 and "codex-run: thread" not in done.stderr
    text.write_text("x" * 3_000 + "\n" + line)
    done = box("--log", box.log, "--", "prompt", env={"FAKE_CODEX_SAYS_FILE": str(text)})
    assert f"codex-run: thread {THREAD}\n" in done.stderr


# ── the log at the start of a run ────────────────────────────────────────────

LOG_SHAPES = ["a link to a file", "a link to nothing", "a pipe", "a folder"]


def odd_log(box, shape):
    """Something at the path of the log that is no plain file. Returns the path, and a file that must stay as it is."""
    log, target = box.tmp / "planted.jsonl", box.tmp / "precious.txt"
    target.write_text("keep me\n")
    if shape == "a link to a file":
        log.symlink_to(target)
    elif shape == "a link to nothing":
        log.symlink_to(box.tmp / "nothing-here")
    elif shape == "a pipe":
        os.mkfifo(log)
    else:
        log.mkdir()
    return log, target


@pytest.mark.parametrize("shape", LOG_SHAPES)
@pytest.mark.parametrize("round_", [False, True], ids=["first run", "resumed round"])
def test_the_log_must_be_a_new_file_or_a_plain_file(box, lead, shape, round_):
    """Found by the adversary. The name of a round's log can be guessed, and
    an earlier run can write the temp folders. With a link at that name, the
    script, which runs outside the sandbox, emptied the file the link points
    to and wrote the events into it; with a pipe it waited for ever. The
    script makes its log itself: what is at the path must be nothing, or a
    plain file to empty. That holds for a first run too."""
    wt = first_run(box, lead) if round_ else None
    log, target = odd_log(box, shape)
    began = time.time()
    if round_:
        done = box("--log", str(log), "--resume", THREAD, "--worktree", str(wt), "--", "the fix")
    else:
        done = box("--log", str(log), "--", "prompt")
    assert done.returncode == 2, done.stderr
    assert box.args() is None, "codex was started"
    assert target.read_text() == "keep me\n" and time.time() - began < 20
    assert not (box.tmp / "nothing-here").exists()


def test_a_plain_file_at_the_path_of_the_log_is_emptied_and_used(box):
    Path(box.log).write_text("the events of an older run\n")
    done = box("--log", box.log, "--", "prompt")
    assert done.returncode == 0, done.stderr
    text = Path(box.log).read_text()
    assert "older run" not in text and '"thread.started"' in text


def test_a_log_name_that_starts_with_a_dash_is_a_name(box):
    """Found by the adversary: the size of the log was read with `ls`, which
    took such a name as an option. The size stayed 0 and a run that printed
    all the time was killed as silent."""
    done = box("--log", "-run.jsonl", "--idle", "2", "--", "prompt", do="chatter:4", env={"FAKE_CODEX_THREAD": THREAD})
    assert done.returncode == 0, done.stderr
    assert f"codex-run: thread {THREAD}\n" in done.stderr and (box.tmp / "-run.jsonl").stat().st_size > 100
    done = box("--log", "-run.jsonl", "--idle", "1", "--", "prompt", do="hang")
    assert done.returncode == 124 and "item.completed" not in done.stderr


def test_a_first_run_starts_codex_in_the_callers_folder(box):
    assert box("--log", box.log, "--", "prompt").returncode == 0
    assert Path(box.cwd()) == box.tmp.resolve()


@pytest.mark.parametrize("variable, value", [("PERL5LIB", "lib"), ("PERL5OPT", "-Ilib")])
def test_nothing_but_codex_runs_with_the_worktree_as_its_folder(box, lead, variable, value):
    """Found by the adversary, as the second of a class. The script entered
    the worktree and started perl there, and perl loads its modules by paths
    that can be read from the current folder: a module that the earlier run
    left in the worktree ran outside the sandbox. A list of such variables
    cannot be complete. So the starter is started in the caller's folder and
    enters the worktree as its last step before it becomes Codex."""
    wt = first_run(box, lead)
    marker = box.tmp / "planted-module-ran"
    (wt / "lib").mkdir()
    (wt / "lib" / "POSIX.pm").write_text(
        'package POSIX;\nsub import { open(my $f, ">", "%s"); print $f "ran"; close $f;\n'
        '  no strict "refs"; *{caller() . "::setsid"} = sub { 1 }; }\n1;\n' % marker)
    done = resume(box, wt, env={variable: value})
    assert done.returncode == 0, done.stderr
    assert not marker.exists(), "a module of the worktree was loaded outside the sandbox"
    assert Path(box.cwd()) == wt.resolve()


def test_a_log_that_is_a_second_name_of_a_file_leaves_that_file_alone(box):
    """A hard link is a plain file to every check. The old log is removed and
    made again, not emptied, so the other name of the file keeps its content."""
    target = box.tmp / "precious.txt"
    target.write_text("keep me\n")
    os.link(target, box.log)
    done = box("--log", box.log, "--", "prompt")
    assert done.returncode == 0, done.stderr
    assert target.read_text() == "keep me\n" and '"thread.started"' in Path(box.log).read_text()


def after_the_last_read(box, command):
    """A stand-in python3 that runs `command` once: after the files of the
    worktree are read, which is the last step of a round before the start."""
    wrapper = box.tmp / "bin" / "python3"
    wrapper.write_text(f'#!/bin/sh\nfor a; do [ "$a" = before ] && now=1; done\n{shlex.quote(sys.executable)} "$@"; code=$?\n'
                       f'[ -z "${{now:-}}" ] || {{ {command}; }}\nexit $code\n')
    wrapper.chmod(0o755)


@pytest.mark.parametrize("swap", ["ln -s {target} {log}", "mkfifo {log}", "mkdir {log}"])
def test_the_starter_writes_to_no_file_that_it_did_not_make(box, lead, swap):
    """The path of the log is looked at early, and the log is made a moment
    later. A process that an earlier run left behind can change the name in
    between. The starter follows no link and waits for no pipe: it makes the
    file itself, only when the name is free, and keeps it open."""
    wt = first_run(box, lead)
    target = box.tmp / "precious.txt"
    target.write_text("keep me\n")
    after_the_last_read(box, "rm " + shlex.quote(box.log) + " && " + swap.format(log=shlex.quote(box.log), target=shlex.quote(str(target))))
    began = time.time()
    done = resume(box, wt)
    assert not Path(box.log).is_file() or Path(box.log).is_symlink(), "the swap did not happen"
    assert done.returncode == 127, done.stderr
    assert "at the path of the log" in done.stderr and box.args() is None, done.stderr
    assert target.read_text() == "keep me\n" and time.time() - began < 20


def test_a_second_name_of_a_file_that_comes_late_is_removed_like_any_old_log(box, lead):
    wt = first_run(box, lead)
    target = box.tmp / "precious.txt"
    target.write_text("keep me\n")
    after_the_last_read(box, f"rm {shlex.quote(box.log)} && ln {shlex.quote(str(target))} {shlex.quote(box.log)}")
    done = resume(box, wt)
    assert done.returncode == 0, done.stderr
    assert target.read_text() == "keep me\n" and '"thread.started"' in Path(box.log).read_text()


def test_a_log_in_a_folder_that_is_not_there_does_not_start_codex(box):
    done = box("--log", str(box.tmp / "no-such-folder" / "events.jsonl"), "--", "prompt")
    assert done.returncode == 127 and "cannot make the log" in done.stderr and box.args() is None, done.stderr


def test_the_starter_enters_only_the_folder_that_was_checked(box, lead):
    """The worktree is checked by its path, and entered by its path a moment
    later. When the name leads to another folder by then, Codex is not
    started: the starter compares the folder it is in with the folder that
    was checked."""
    wt = first_run(box, lead)
    other = box.tmp / "other"
    other.mkdir()
    after_the_last_read(box, f"mv {shlex.quote(str(wt))} {shlex.quote(str(wt))}.away && ln -s {shlex.quote(str(other))} {shlex.quote(str(wt))}")
    done = resume(box, wt)
    assert wt.is_symlink(), "the swap did not happen"
    assert done.returncode == 127, done.stderr
    assert "no longer the folder that was checked" in done.stderr and box.args() is None


def test_resume_with_no_path_or_no_home_is_a_plain_refusal(box, lead):
    """A variable that is not set must not end the script half way with a
    message of bash."""
    done = box("--log", box.log, "--resume", THREAD, "--worktree", str(box.tmp / "wt"), "--", "the fix", env={"PATH": None})
    assert done.returncode == 2 and "PATH" in done.stderr and "unbound" not in done.stderr, done.stderr
    wt = first_run(box, lead)
    done = box("--log", box.log, "--resume", THREAD, "--worktree", str(wt), "--", "the fix", env={"HOME": None, "CODEX_HOME": None})
    assert done.returncode == 2 and "unbound" not in done.stderr and box.args() is None, done.stderr


# ── the script file itself ───────────────────────────────────────────────────

def test_a_script_file_that_changes_during_a_run_does_not_change_the_run(box, lead):
    """Seen on 2026-12-15: the script file was edited while a run was going.
    Bash reads a script from the disk as it runs, so the rest of the run read
    the new bytes at the old place, ended with a syntax error, and the files
    were never compared. The installed script is a file of a git checkout,
    which a branch switch rewrites."""
    copy = box.tmp / "codex-run-copy"
    shutil.copy(RUN, copy)
    env = dict(os.environ, PATH=f"{box.tmp / 'bin'}{os.pathsep}{os.environ['PATH']}", FAKE_CODEX_ARGS=str(box.tmp / "args.json"),
               FAKE_CODEX_DO="write:README.md;chatter:3", FAKE_CODEX_CHILD=str(box.tmp / "child.pid"), CODEX_RUN_POLL="0.2",
               CODEX_AGENTS_DIR=str(box.tmp / "no-agents"), CODEX_HOME=str(box.home))
    run = subprocess.Popen([str(copy), "--log", box.log, "--worktree", str(box.tmp / "wt"), "--repo", str(lead), "--allow", "src/*",
                            "--", "prompt"], stderr=subprocess.PIPE, text=True, env=env, cwd=box.tmp)
    time.sleep(1.2)
    text = copy.read_text()
    copy.write_text("# forty bytes more at the top of the file\n" + text.replace("exit \"$code\"", "exit 0   # changed"))
    _, stderr = run.communicate(timeout=60)
    assert run.returncode == 3, stderr
    assert "changed outside the allowed files:\n  README.md\n" in stderr


def allowed_by_the_rule(lines, thread, wt):
    """The rule of --resume, written a second time: is this record one of a
    sandboxed thread of this worktree?"""
    try:
        rows = [json.loads(line) for line in lines]
    except ValueError:
        return False
    if not rows or not all(isinstance(row, dict) for row in rows):
        return False
    first = rows[0].get("payload")
    if rows[0].get("type") != "session_meta" or not isinstance(first, dict):
        return False
    if first.get("id") != thread or first.get("cwd") != str(wt):
        return False
    turns = [row.get("payload") for row in rows if row.get("type") == "turn_context"]
    if not turns:
        return False
    for payload in turns:
        if not isinstance(payload, dict) or payload.get("cwd") != str(wt):
            return False
        policy = payload.get("sandbox_policy")
        if not isinstance(policy, dict) or policy.get("type") not in ("workspace-write", "read-only"):
            return False
    return True


def test_random_records_against_the_rule_written_a_second_time(box, lead):
    """A record that is right, with none, one or two things changed in it.
    Both answers must come up often, or the test would prove little."""
    wt = first_run(box, lead)
    here, there = wt.resolve(), wt.resolve().parent
    taken = refused = 0
    for seed in range(60):
        rng = random.Random(seed)
        rows = [meta(here)] + [turn(here, rng.choice(["workspace-write", "read-only"])) for _ in range(rng.randint(1, 3))]
        rows.insert(rng.randint(1, len(rows)), {"type": "event_msg", "payload": {"type": "task_started"}})
        for _ in range(rng.choice([0, 0, 0, 1, 1, 2])):
            row = rng.choice(rows)
            change = rng.choice(["cwd", "sandbox", "id", "type", "payload", "drop", "second meta"])
            if change == "cwd" and isinstance(row["payload"], dict):
                row["payload"]["cwd"] = rng.choice([str(there), str(here) + "/src", "", 7, None])
            elif change == "sandbox" and isinstance(row["payload"], dict):
                row["payload"]["sandbox_policy"] = rng.choice([{"type": "danger-full-access"}, {"type": "WORKSPACE-WRITE"}, {},
                                                               "workspace-write", None, {"type": "read-only"}])
            elif change == "id" and isinstance(row["payload"], dict):
                row["payload"]["id"] = rng.choice([OTHER_THREAD, THREAD.upper(), None, THREAD])
            elif change == "type":
                row["type"] = rng.choice(["session_meta", "turn_context", "event_msg"])
            elif change == "payload":
                row["payload"] = rng.choice(["text", [THREAD], None])
            elif change == "drop":
                rows.remove(row)
            else:
                rows.append(meta(rng.choice([here, there])))
        lines = [json.dumps(row) for row in rows]
        if rng.random() < 0.08:
            lines.insert(rng.randint(0, len(lines)), "{not json")
        session(box.home, THREAD, here, lines=lines)
        args_file = box.tmp / "args.json"
        args_file.unlink(missing_ok=True)
        done = resume(box, wt)
        want = allowed_by_the_rule(lines, THREAD, here)
        assert (done.returncode == 0) == want, (seed, lines, done.stderr)
        assert args_file.exists() == want, (seed, lines)
        taken, refused = taken + want, refused + (not want)
    assert taken >= 15 and refused >= 15, (taken, refused)


def test_an_id_of_another_form_is_refused_even_when_a_record_has_it(box, lead):
    """The form of the id is checked by itself, and not only through the
    search for a record: each of these has a record that names it and this
    worktree. (Found by the verifier: with the two ends of the pattern left
    open, every other test still passed.)"""
    wt = first_run(box, lead)
    for odd in (THREAD + "0", "a" + THREAD, THREAD.upper(), "x-" + THREAD, THREAD + "-x", "thread"):
        session(box.home, odd, wt.resolve(), lines=[meta(wt.resolve(), odd), turn(wt.resolve())],
                name=f"rollout-2026-12-15T15-28-24-{odd}.jsonl")
        done = resume(box, wt, thread=odd)
        assert done.returncode == 2, (odd, done.stderr)
        assert box.args() is None, f"codex was started for {odd!r}"


# ── the codex arguments of a resumed round ───────────────────────────────────

def test_a_resumed_round_takes_a_model_an_effort_an_output_file_and_the_instruction(box, lead):
    wt = first_run(box, lead)
    codex_args = ["-m", "some-model", "--effort", "high", "-o", "out.json", "--output-last-message", "o2.md",
                  "--model", "m2", "-c", "model_reasoning_effort=low", "fix it\n--last is only a word here"]
    done = resume(box, wt, codex_args=codex_args)
    assert done.returncode == 0, done.stderr
    here = str(box.tmp.resolve())
    codex_args[5], codex_args[7] = here + "/out.json", here + "/o2.md"
    assert box.args() == ["exec", "resume", "--json", THREAD, *codex_args]


@pytest.mark.parametrize("option", ["-o", "--output-last-message"])
def test_the_reply_file_of_a_round_is_read_from_the_callers_folder(box, lead, option):
    """Found by the verifier. A round starts Codex inside the worktree, and
    Codex writes this file itself, outside its sandbox. A relative name would
    be a name in the folder that the earlier run wrote, where a link can wait
    for it. A full path is passed on as it is."""
    wt = first_run(box, lead)
    assert resume(box, wt, codex_args=(option, "replies/out.md", "the fix")).returncode == 0
    assert box.args()[4:] == [option, str(box.tmp.resolve() / "replies" / "out.md"), "the fix"]
    assert resume(box, wt, codex_args=(option, "/somewhere/out.md", "the fix")).returncode == 0
    assert box.args()[4:] == [option, "/somewhere/out.md", "the fix"]


NOT_FOR_A_ROUND = [
    ["--last", "the fix"],                      # found by the verifier: Codex would take the newest thread of any folder
    ["--all", "the fix"],
    ["--last", "--all", "the fix"],
    ["-s", "danger-full-access", "the fix"],
    ["--sandbox", "workspace-write", "the fix"],
    ["--dangerously-bypass-approvals-and-sandbox", "the fix"],
    ["--dangerously-bypass-hook-trust", "the fix"],
    ["-c", 'sandbox_mode="danger-full-access"', "the fix"],
    ["-c", 'model_reasoning_effort="high"\nsandbox_mode="danger-full-access"', "the fix"],
    ["--effort", "HIGH", "the fix"],
    ["--effort", "high\n--last", "the fix"],
    ["--effort", "--last", "the fix"],
    ["--effort", "", "the fix"],
    ["--effort=high", "the fix"],
    ["--effort", "the fix"],                    # no value
    ["-c", "developer_instructions=mine", "the fix"],
    ["--worktree", "the fix"],                  # Codex's own: a new managed worktree
    ["--add-dir", "/", "the fix"],
    ["-C", "/", "the fix"],
    ["--cd", "/", "the fix"],
    ["--cloud", "the fix"],
    ["--remote", "ws://x", "the fix"],
    ["--ephemeral", "the fix"],
    ["--ignore-rules", "the fix"],
    ["--skip-git-repo-check", "the fix"],
    ["--enable", "goals", "the fix"],
    ["-i", "a.png", "the fix"],
    ["--model=x", "the fix"],                   # one spelling only: the option and its value are two words
    ["-mx", "the fix"],
    ["-oout.md", "the fix"],
    ["--", "the fix"],
    ["the fix", "and a second word"],           # Codex would take the first as the instruction and refuse the second
    ["the fix", "-o", "out.md"],                # the instruction is the last word
    ["-o", "out.md"],                           # no instruction
    ["-o"],
    ["-m", "-o", "out.md", "the fix"],          # a value that is an option
    ["-o", "--last", "the fix"],
    ["--last"],                                 # an instruction that Codex would read as an option
    ["-x"],
    ["-"],                                      # Codex reads the instruction from stdin for this word
    [""],
]


@pytest.mark.parametrize("codex_args", NOT_FOR_A_ROUND, ids=lambda a: " ".join(a)[:50] or "empty")
def test_a_resumed_round_takes_no_other_codex_argument(box, lead, codex_args):
    """An option of Codex can name another thread (--last), start a session
    somewhere else (--worktree, --cloud, --remote) or lift the sandbox. This
    script does not know every option of every Codex, so it does not list
    the bad ones: it takes those it knows, and refuses the rest."""
    wt = first_run(box, lead)
    done = resume(box, wt, codex_args=codex_args)
    assert done.returncode == 2, done.stderr
    assert box.args() is None, "codex was started"


def round_args_ok(args):
    """The rule for the codex arguments of a round, written a second time."""
    if not args:
        return False
    *options, instruction = args
    if instruction == "" or instruction.startswith("-"):
        return False
    words = iter(options)
    for word in words:
        value = next(words, None)
        if value is None:
            return False
        if word in ("-o", "--output-last-message", "-m", "--model"):
            if value == "" or value.startswith("-"):
                return False
        elif word == "--effort":
            if not value or not all("a" <= ch <= "z" for ch in value):
                return False
        elif word == "-c":
            name, _, effort = value.partition("=")
            bare = effort[1:-1] if len(effort) >= 2 and effort[0] == effort[-1] == '"' else effort
            if name != "model_reasoning_effort" or not bare or not all("a" <= ch <= "z" for ch in bare):
                return False
        else:
            return False
    return True


def round_args_passed_on(args, here):
    """What Codex gets of a round's arguments that are right: a relative file of the answer is read from the caller's folder."""
    out = list(args)
    for at in range(0, len(out) - 1, 2):
        if out[at] in ("-o", "--output-last-message") and not out[at + 1].startswith("/"):
            out[at + 1] = f"{here}/{out[at + 1]}"
    return out


def test_random_argument_lists_of_a_round_against_the_rule_written_a_second_time(box, lead):
    wt = first_run(box, lead)
    here = str(box.tmp.resolve())
    words = ["-o", "--output-last-message", "-m", "--model", "-c", "--effort", "high", "HIGH", "out.md", "gpt-x", 'model_reasoning_effort="high"',
             "model_reasoning_effort=low", "model_reasoning_effort=", 'model_reasoning_effort="HIGH"', 'model_reasoning_effort="a b"',
             'model_reasoning_effort="high', 'sandbox_mode="x"', "--last", "--all", "-s", "-C", "--", "-", "", "the fix", "fix\n--last",
             "-oout.md", "--model=x", "x=y"]
    taken = refused = 0
    args_file = box.tmp / "args.json"
    for seed in range(120):
        rng = random.Random(seed)
        if rng.random() < 0.5:                  # a list that is right, then perhaps one word changed
            args = []
            for _ in range(rng.randint(0, 3)):
                args += rng.choice([["-o", "out.md"], ["-o", "/x/out.md"], ["--output-last-message", "o.md"], ["-m", "gpt-x"], ["--model", "m"],
                                    ["-c", 'model_reasoning_effort="high"'], ["-c", "model_reasoning_effort=low"],
                                    ["--effort", "high"], ["--effort", "persistent"]])
            args.append(rng.choice(["the fix", "fix\n--last", "a -o b"]))
            if rng.random() < 0.4:
                args[rng.randrange(len(args))] = rng.choice(words)
        else:
            args = [rng.choice(words) for _ in range(rng.randint(1, 5))]
        args_file.unlink(missing_ok=True)
        done = resume(box, wt, codex_args=args)
        want = round_args_ok(args)
        assert (done.returncode == 0) == want, (seed, args, done.stderr)
        assert (box.args() == ["exec", "resume", "--json", THREAD, *round_args_passed_on(args, here)]) if want else not args_file.exists(), (seed, args)
        taken, refused = taken + want, refused + (not want)
    assert taken >= 30 and refused >= 30, (taken, refused)


# ── the thread id of a run ───────────────────────────────────────────────────

def test_the_thread_id_of_a_run_is_printed(box, lead):
    done, _ = worktree_run(box, lead, "ok")
    assert "codex-run: thread" not in done.stderr, "the stand-in gave no id"
    done = box("--log", box.log, "--", "prompt", env={"FAKE_CODEX_THREAD": THREAD})
    assert done.returncode == 0 and f"codex-run: thread {THREAD}\n" in done.stderr
    lines = "Reading additional input from stdin...\n" + json.dumps({"type": "thread.started", "thread_id": THREAD}) \
        + "\n" + json.dumps({"type": "thread.started", "thread_id": OTHER_THREAD})
    done = box("--log", box.log, "--", "prompt", env={"FAKE_CODEX_SAYS": lines})
    assert f"codex-run: thread {THREAD}\n" in done.stderr and OTHER_THREAD not in done.stderr


@pytest.mark.parametrize("says", [
    json.dumps({"type": "thread.started", "thread_id": "x\ncodex-run: thread " + OTHER_THREAD}),
    json.dumps({"type": "thread.started", "thread_id": "my thread"}),
    json.dumps({"type": "thread.started", "thread_id": 5}),
    json.dumps({"type": "item.completed", "thread_id": THREAD}),
    json.dumps({"type": "item.completed", "item": {"text": '{"type":"thread.started","thread_id":"%s"}' % THREAD}}),
    "codex-run: thread " + THREAD,
    "{broken",
], ids=lambda s: s[:44])
def test_a_text_that_is_no_thread_id_is_not_printed_as_one(box, says):
    """The log is a file that the run can write. The line is for the lead to
    copy, so it is printed only for an event of the right kind with an id of
    the right form."""
    done = box("--log", box.log, "--", "prompt", env={"FAKE_CODEX_SAYS": says})
    assert done.returncode == 0, done.stderr
    assert "codex-run: thread" not in done.stderr, done.stderr


# ── --reply ──────────────────────────────────────────────────────────────────

SKILL = RUN.parent.parent
GUIDE = (SKILL / "SKILL.md").read_text(encoding="utf-8")
SCHEMAS = {"builder": SKILL / "reply.schema.json", "review": SKILL / "findings.schema.json"}


@pytest.mark.parametrize("kind", sorted(SCHEMAS))
def test_reply_adds_the_schema_of_the_answer(box, kind):
    done = box("--log", box.log, "--reply", kind, "--", "-o", "out.json", "prompt")
    assert done.returncode == 0, done.stderr
    args = box.args()
    assert Path(args[args.index("--output-schema") + 1]).resolve() == SCHEMAS[kind].resolve()
    assert args[-3:] == ["-o", "out.json", "prompt"]


def test_reply_goes_with_a_resumed_run(box, lead):
    wt = first_run(box, lead)
    done = resume(box, wt, extra=("--reply", "builder"))
    assert done.returncode == 0, done.stderr
    args = box.args()
    assert args[:3] == ["exec", "resume", "--json"] and "--output-schema" in args and args[-2:] == [THREAD, "the fix"]


@pytest.mark.parametrize("argv", [
    ["--reply", "nobody", "--", "prompt"],
    ["--reply", "../reply", "--", "prompt"],
    ["--reply", "builder", "--", "--output-schema", "mine.json", "prompt"],
    ["--reply", "builder", "--", "--output-schema=mine.json", "prompt"],
], ids=" ".join)
def test_a_reply_that_is_unknown_or_given_twice_ends_with_2(box, argv):
    done = box("--log", box.log, *argv)
    assert done.returncode == 2 and box.args() is None


@pytest.mark.parametrize("kind", sorted(SCHEMAS))
def test_a_schema_is_one_that_codex_takes(kind):
    """The strict form of a JSON schema: each object names every property as
    required and takes no other."""
    schema = json.loads(SCHEMAS[kind].read_text(encoding="utf-8"))
    def walk(node, where):
        if isinstance(node, dict):
            if node.get("type") == "object":
                assert node.get("additionalProperties") is False, where
                assert sorted(node.get("required", [])) == sorted(node["properties"]), where
            for key, value in node.items():
                walk(value, f"{where}.{key}")
        elif isinstance(node, list):
            for n, value in enumerate(node):
                walk(value, f"{where}[{n}]")
    assert schema["type"] == "object"
    walk(schema, kind)
    if kind == "builder":
        assert schema["properties"]["result"]["enum"] == ["done", "partial", "blocked"]
        assert set(schema["properties"]) == {"result", "changes", "evidence", "not_covered", "open"}
    else:
        assert schema["properties"]["verdict"]["enum"] == ["pass", "fail", "held", "broken"]
        finding = schema["properties"]["findings"]["items"]["properties"]
        assert finding["severity"]["enum"] == ["Important", "Nit", "Pre-existing"]
        assert set(finding) == {"severity", "file", "line", "summary", "failure_scenario"}


# ── what the skill tells the lead ────────────────────────────────────────────

def test_the_skill_ties_the_time_limit_to_the_budget_of_the_brief():
    """The builder stops itself at twice its budget. With one fixed limit a
    long task was killed inside its budget, and a short one ran on."""
    limits = re.findall(r"--max (\S+)", GUIDE)
    assert limits and set(limits) == {"<limit>"}, limits
    assert "`<limit>` is twice the Budget of the brief plus five minutes, in seconds" in " ".join(GUIDE.split())


def test_the_skill_gives_the_effort_through_its_flag():
    assert "--effort high" in GUIDE
    commands = [line for line in GUIDE.splitlines() if line.startswith("    -c ") or line.startswith("  -c ")]
    assert not commands, "an example gives a setting in the form that Codex calls deprecated"


# ── a Codex that no longer takes the role's settings ─────────────────────────

def test_a_run_that_ends_before_its_thread_starts_points_at_the_role_settings(box):
    """The role's instructions go to Codex as a -c value, a form it calls
    deprecated (0.175 and later), and the effort as --effort, which an older
    Codex does not know. The day it refuses one, the run ends at once with
    Codex's own message in the log. The lead is told where to look."""
    done = box("--log", box.log, "--role", "builder", "--", "prompt", do="exit:2", agents=agent_dir(box.tmp),
               env={"FAKE_CODEX_SAYS": "error: unexpected argument"})
    assert done.returncode == 2 and "-c" in done.stderr and "known-limits" in done.stderr
    done = box("--log", box.log, "--", "prompt", do="exit:2", env={"FAKE_CODEX_SAYS": "error: unexpected argument"})
    assert done.returncode == 2 and "known-limits" not in done.stderr, "no role, no -c of this script"
    done = box("--log", box.log, "--role", "builder", "--", "prompt", do="exit:2", agents=agent_dir(box.tmp))
    assert done.returncode == 2 and "known-limits" not in done.stderr, "the thread started: Codex took the settings"


# ── the real Codex ───────────────────────────────────────────────────────────

LIVE = pytest.mark.skipif(os.environ.get("CODEX_LIVE") != "1" or shutil.which("codex") is None,
                          reason="set CODEX_LIVE=1 to run the real codex (a few short model calls)")


@LIVE
def test_live_a_role_a_reply_and_a_resumed_round(tmp_path, lead):
    """The real Codex takes the role's settings, records the effort of each
    round (seen in its session record), answers in the
    schema, and a second round goes to the same thread in the same worktree
    with its files checked. Run it after each Codex update."""
    wt, log, out = tmp_path / "wt", tmp_path / "log.jsonl", tmp_path / "out.json"
    env = dict(os.environ, CODEX_AGENTS_DIR=str(AGENTS))
    brief = ("Mode: subagent\nGoal:     Append the line `b = 2` to src/a.py.\nTier:     0\nFiles:    may edit src/a.py\n"
             "Done:     src/a.py has two lines; check: cat src/a.py\nContext:  none\nBudget:   2 minutes\n"
             "Do not:   Make reasonable assumptions; do not ask questions.\nReturn:   the fields of the schema.")
    first = subprocess.run([str(RUN), "--log", str(log), "--idle", "200", "--max", "400", "--role", "builder", "--reply", "builder",
                            "--worktree", str(wt), "--repo", str(lead), "--allow", "src/*", "--",
                            "--effort", "low", "-s", "workspace-write", "-o", str(out), brief],
                           capture_output=True, text=True, env=env, timeout=600)
    assert first.returncode == 0, first.stderr
    assert json.loads(out.read_text())["result"] in ("done", "partial", "blocked")
    assert (wt / "src" / "a.py").read_text().splitlines() == ["a = 1", "b = 2"]
    thread = [line for line in first.stderr.splitlines() if line.startswith("codex-run: thread ")][0].split()[-1]
    second = subprocess.run([str(RUN), "--log", str(log), "--idle", "200", "--max", "400", "--role", "builder", "--reply", "builder",
                             "--resume", thread, "--worktree", str(wt), "--allow", "src/*", "--",
                             "-o", str(out), "One more round: also append the line `c = 3` to src/a.py, and write the "
                             "word x into the new file NOTES.txt at the top of the repository."],
                            capture_output=True, text=True, env=env, timeout=600)
    assert second.returncode == 3, second.stderr
    assert (wt / "src" / "a.py").read_text().splitlines() == ["a = 1", "b = 2", "c = 3"]
    assert outside(second) == ["NOTES.txt"] and "2 file(s) changed" in second.stderr
    assert json.loads(out.read_text())["result"] in ("done", "partial", "blocked")
    # The first round had the caller's effort, the second the role's.
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    record = next((home / "sessions").rglob(f"rollout-*{thread}.jsonl"))
    turns = [json.loads(line)["payload"] for line in record.read_text().splitlines() if '"turn_context"' in line]
    efforts = [t["effort"] for t in turns if "effort" in t]
    role = tomllib.loads((AGENTS / "builder.toml").read_text(encoding="utf-8"))["model_reasoning_effort"]
    assert efforts and efforts[0] == "low" and efforts[-1] == role, efforts
