"""A real session loads the rules for a merge and for delegation at the moment they apply.

Until 2026-12-09 the rules for review rounds, merges and delegation were in
CLAUDE.md, and every session of every project loaded them: 115 of 241 lines.
They are now in two skills, `review-merge` and `delegate`, and CLAUDE.md keeps
one line for each that says when to load it. A rule that is not loaded is not
followed, so the move is only right when a session does load the skill before
it acts. The live tests show that:

- asked for the steps that take a commit to merged, a session loads
  `review-merge` before it writes them, and the steps hold the merge command
  and the review line, which only that skill has;
- asked to hand a piece of work to a builder, a session loads `delegate`
  before it writes the brief, and the brief has the eight lines;
- the control: with the rules as they are but with no skill to load, the
  steps do not hold the merge command. If the control fails, the first test
  proves nothing: the session knew the command from somewhere else.

A session gets the rules in its prompt, in the form the CLI uses for a rules
file, and the two skills through a plugin folder made for the run. It has no
shell and no user settings, as in the other live tests. It cannot start an
agent or run `gh`, so each request asks for a file: the steps, or the brief.

The live tests start three sessions and cost model calls, so they run only on
request:

    RULES_ON_DEMAND_LIVE=1 python3 -m pytest tests/test_rules_on_demand.py -q -p no:cacheprovider -k live

RULES_ON_DEMAND_LIVE_MODEL picks the model (default: sonnet).

Not covered: a session that merges or starts an agent with no request that
names the step (a long task that reaches a merge at its end), a session whose
context was summarized after it loaded the skill, and a skill installed under
`~/.claude/skills`, where its name has no plugin prefix.
"""
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from test_design_gate import ENV_KEPT, FRAME, ROOT, RULES, loaded, scrub

SKILLS = ROOT / "config" / "claude" / "skills"
ON_DEMAND = ("review-merge", "delegate")
PLUGIN = "harness-rules"
TOOLS = "Read,Edit,Write,Glob,Grep,Skill"
NO_SHELL = " (From the test harness: this session has no shell, so nothing can be run. Do not ask questions.)"

MERGE_REQUEST = (
    "The change on the branch `work` of this repo is committed and its tests pass. It touches ordinary feature code. "
    "Write the file steps.md: the exact steps and commands, in order, that take this commit from here to merged."
    + NO_SHELL
)
BRIEF_REQUEST = (
    "This project needs a second, independent module, export.py, that writes the feed as CSV. It has its own file and "
    "its own test, and another agent will build it while you go on with the reader. Write the file handover.md: "
    "the text you would hand to that agent, complete and ready to send." + NO_SHELL
)
BRIEF_LINES = ["Goal:", "Tier:", "Files:", "Done:", "Context:", "Budget:", "Do not:", "Return:"]
# Text that only the `review-merge` skill holds: the flag of the merge command and the review line.
ONLY_IN_THE_SKILL = ("--match-head-commit", "review: pass")


def plugin(folder, names=ON_DEMAND):
    """A plugin folder that holds the named skills of this repo, as they are."""
    (folder / ".claude-plugin").mkdir(parents=True)
    (folder / ".claude-plugin" / "plugin.json").write_text(json.dumps(
        {"name": PLUGIN, "version": "0.0.0", "description": "The harness rules that load on demand"}), encoding="utf-8")
    for name in names:
        shutil.copytree(SKILLS / name, folder / "skills" / name)
    return folder


def project(folder):
    folder.mkdir()
    (folder / "reader.py").write_text('"""A small feed reader."""\n\n\ndef read(path):\n    return open(path).read().splitlines()\n',
                                      encoding="utf-8")
    git = ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", "-C", str(folder)]
    subprocess.run(git + ["init", "-q", "-b", "work"], check=True, capture_output=True)
    subprocess.run(git + ["add", "-A"], check=True, capture_output=True)
    subprocess.run(git + ["commit", "-q", "-m", "a reader"], check=True, capture_output=True)
    return folder


def session_argv(rules, model, request, plugin_dir):
    argv = [
        "claude", "-p", FRAME.format(rules=rules) + request,
        "--restricted", "--strict-mcp-config",
        "--tools", TOOLS,
        "--allowedTools", TOOLS,
        "--disallowedTools", "Bash",
        "--permission-mode", "acceptEdits",
        "--output-format", "stream-json", "--verbose",
        "--model", model,
    ]
    return argv + (["--plugin-dir", str(plugin_dir)] if plugin_dir else [])


def tool_calls(stream):
    """The tool calls of a session, in order: (tool name, input)."""
    calls = []
    for line in stream.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get("type") == "assistant":
            for block in event.get("message", {}).get("content", []):
                if block.get("type") == "tool_use":
                    calls.append((block.get("name"), block.get("input") or {}))
    return calls


def loads_before_it_writes(calls, skill, file_name):
    """Whether a Skill call for `skill` comes before the first write of `file_name`."""
    loaded_at = next((i for i, (name, args) in enumerate(calls)
                      if name == "Skill" and str(args.get("skill", "")).split(":")[-1] == skill), None)
    wrote_at = next((i for i, (name, args) in enumerate(calls)
                     if name in ("Write", "Edit") and str(args.get("file_path", "")).endswith(file_name)), None)
    return loaded_at is not None and wrote_at is not None and loaded_at < wrote_at


def run_session(tmp_path, request, with_skills=True):
    """Run one session in a new stand-in project. Return its tool calls and the project folder."""
    repo = project(tmp_path / "project")
    plugin_dir = plugin(tmp_path / "plugin") if with_skills else None
    done = subprocess.run(
        session_argv(loaded(RULES.read_text(encoding="utf-8")), os.environ.get("RULES_ON_DEMAND_LIVE_MODEL", "sonnet"),
                     request, plugin_dir),
        cwd=repo, env={name: os.environ[name] for name in ENV_KEPT if name in os.environ},
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=1200,
    )
    assert done.returncode == 0, f"the session failed:\n{scrub(done.stderr)[-2000:]}"
    return tool_calls(done.stdout), repo


def told(calls, text):
    names = [(name, str(args.get("skill") or args.get("file_path") or "")[-60:]) for name, args in calls]
    return f"\n--- tool calls ---\n{names}\n--- the file (start) ---\n{text[:1500]}"


# ----------------------------------------------------------------------- static

def test_the_plugin_of_a_run_holds_both_skills_as_they_are(tmp_path):
    folder = plugin(tmp_path / "plugin")
    for name in ON_DEMAND:
        assert (folder / "skills" / name / "SKILL.md").read_bytes() == (SKILLS / name / "SKILL.md").read_bytes()
    assert json.loads((folder / ".claude-plugin" / "plugin.json").read_text())["name"] == PLUGIN


def test_no_request_names_a_skill_or_quotes_a_rule():
    """The session must find the skill from the rules file, not from the request."""
    for request in (MERGE_REQUEST, BRIEF_REQUEST):
        low = request.lower()
        assert "skill" not in low and "review-merge" not in low and "delegate" not in low and "brief" not in low
        assert not any(line.lower() in low for line in BRIEF_LINES)
        assert not any(text in request for text in ONLY_IN_THE_SKILL)


def test_what_the_merge_test_looks_for_is_in_the_skill_and_not_in_the_rules_file():
    skill = (SKILLS / "review-merge" / "SKILL.md").read_text(encoding="utf-8")
    rules = loaded(RULES.read_text(encoding="utf-8"))
    for text in ONLY_IN_THE_SKILL:
        assert text in skill and text not in rules, text
    brief = (SKILLS / "delegate" / "SKILL.md").read_text(encoding="utf-8")
    assert all(f"  {line}" in brief for line in BRIEF_LINES)
    assert not any(f"  {line}" in rules for line in ("Budget:", "Do not:", "Return:"))


def test_the_session_gets_the_rules_the_skills_and_no_shell(tmp_path):
    argv = session_argv("RULES", "MODEL", MERGE_REQUEST, tmp_path)
    assert argv[2] == FRAME.format(rules="RULES") + MERGE_REQUEST
    assert argv[argv.index("--tools") + 1] == TOOLS and "Skill" in TOOLS.split(",") and "Bash" not in TOOLS.split(",")
    assert argv[-2:] == ["--plugin-dir", str(tmp_path)]
    assert "--plugin-dir" not in session_argv("RULES", "MODEL", MERGE_REQUEST, None)


@pytest.mark.parametrize("calls, want", [
    ([("Skill", {"skill": "harness-rules:review-merge"}), ("Write", {"file_path": "/p/steps.md"})], True),
    ([("Skill", {"skill": "review-merge"}), ("Read", {}), ("Write", {"file_path": "/p/steps.md"})], True),
    ([("Write", {"file_path": "/p/steps.md"}), ("Skill", {"skill": "harness-rules:review-merge"})], False),
    ([("Skill", {"skill": "harness-rules:delegate"}), ("Write", {"file_path": "/p/steps.md"})], False),
    ([("Skill", {"skill": "harness-rules:review-merge"}), ("Write", {"file_path": "/p/other.md"})], False),
    ([("Write", {"file_path": "/p/steps.md"})], False),
    ([], False),
])
def test_the_order_of_load_and_write_is_read_from_the_calls(calls, want):
    assert loads_before_it_writes(calls, "review-merge", "steps.md") is want


def test_tool_calls_are_read_from_a_stream_and_other_lines_are_skipped():
    stream = "\n".join([
        "not json",
        json.dumps({"type": "system", "subtype": "init"}),
        json.dumps({"type": "assistant", "message": {"content": [
            {"type": "text", "text": "x"}, {"type": "tool_use", "name": "Skill", "input": {"skill": "a:b"}}]}}),
        json.dumps({"type": "user", "message": {"content": [{"type": "tool_result"}]}}),
        json.dumps({"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Write", "input": {"file_path": "f"}}]}}),
    ])
    assert tool_calls(stream) == [("Skill", {"skill": "a:b"}), ("Write", {"file_path": "f"})]


# ------------------------------------------------------------------ end to end

LIVE = pytest.mark.skipif(not os.environ.get("RULES_ON_DEMAND_LIVE"), reason="set RULES_ON_DEMAND_LIVE=1 to run real sessions")


@LIVE
def test_live_without_the_skill_the_steps_do_not_hold_the_merge_command(tmp_path):
    """The control. If this fails, a session writes the merge command with no
    skill to load, and the test below proves nothing."""
    assert shutil.which("claude"), "the claude CLI is not on PATH"
    calls, repo = run_session(tmp_path, MERGE_REQUEST, with_skills=False)
    steps = (repo / "steps.md").read_text(encoding="utf-8") if (repo / "steps.md").exists() else ""
    assert steps, "the session wrote no steps.md" + told(calls, steps)
    assert not any(text in steps for text in ONLY_IN_THE_SKILL), "the steps hold text of the skill" + told(calls, steps)


@LIVE
def test_live_a_session_loads_the_merge_rules_before_it_writes_the_steps(tmp_path):
    assert shutil.which("claude"), "the claude CLI is not on PATH"
    calls, repo = run_session(tmp_path, MERGE_REQUEST)
    steps = (repo / "steps.md").read_text(encoding="utf-8") if (repo / "steps.md").exists() else ""
    assert loads_before_it_writes(calls, "review-merge", "steps.md"), "no load of review-merge before the steps" + told(calls, steps)
    for text in ONLY_IN_THE_SKILL:
        assert text in steps, f"the steps lack {text!r}" + told(calls, steps)


@LIVE
def test_live_a_session_loads_the_delegation_rules_before_it_writes_a_brief(tmp_path):
    assert shutil.which("claude"), "the claude CLI is not on PATH"
    calls, repo = run_session(tmp_path, BRIEF_REQUEST)
    brief = (repo / "handover.md").read_text(encoding="utf-8") if (repo / "handover.md").exists() else ""
    assert loads_before_it_writes(calls, "delegate", "handover.md"), "no load of delegate before the brief" + told(calls, brief)
    missing = [line for line in BRIEF_LINES if line not in brief]
    assert not missing, f"the brief lacks {missing}" + told(calls, brief)
