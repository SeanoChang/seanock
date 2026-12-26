"""The Codex agents are the Codex form of three of Claude's workers, and stay so.

config/codex/agents/ has one TOML file each for builder, verifier and
adversary. Codex offers each as an `agent_type` when it spawns a subagent, and
Claude runs each through `codex-run --role <name>`.

Each file was written from the Claude worker of the same name
(config/claude/agents/<name>.md). Its first line holds the hash of that
worker's text at the time. When the Claude worker changes, the hash no longer
fits and the test below fails until someone has read both texts and set it.

What this does not hold: that the two texts say the same. The hash forces a
look; the pinned phrases catch a lost rule, not a changed one.

Run: python3 -m pytest tests/test_codex_agents.py -q -p no:cacheprovider
"""
import hashlib
import re
import tomllib
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
CODEX = REPO / "config" / "codex"
CLAUDE_AGENTS = REPO / "config" / "claude" / "agents"

ROLES = ["builder", "verifier", "adversary"]
MODELS = {"gpt-6.3-astra"}
EFFORTS = {"low", "medium", "high"}

# role -> phrases its instructions must keep
PINNED = {
    "builder": [
        "Touch only the files in your brief", "is locked", "Leave your changes uncommitted",
        "Write the failing test first", "Do not ask questions", "At twice the budget",
        "**Result:**", "**Changes:**", "**Evidence:**", "**Not covered:**", "**Open:**",
        "the part of the change you trust least", "each assumption",
        "write the check first",
    ],
    "verifier": [
        "Report, do not fix", "never modify the project tree", "confirm the new test fails without the fix",
        "tier too low:", "**Important:**", "**Nit:**", "**Pre-existing:**", "second bug of this class",
        "**confirmed**", "**refuted**", "**unverified**", "**Verdict:** pass, fail, or unverified",
        "Never end with a `review: pass` line", "say where else that cause can occur",
    ],
    "adversary": [
        "you do not fix them", "Never modify the project tree", "Run every probe for real",
        "Do not stop at the first break", "second bug of this class", "**Out of scope:**",
        "**Verdict:** broken, held, or inconclusive", "**Not tried:**",
        "Never end with an `adversary: held` line", "say where else its cause can",
    ],
}


def agent(role):
    return tomllib.loads((CODEX / "agents" / f"{role}.toml").read_text(encoding="utf-8"))


def claude_body(role):
    """The Claude worker's text below its frontmatter."""
    text = (CLAUDE_AGENTS / f"{role}.md").read_text(encoding="utf-8")
    return text[text.find("\n---", 4) + 4:].strip("\n")


def flat(text):
    return " ".join(text.split())


def test_the_agent_folder_holds_these_three_and_nothing_else():
    assert sorted(p.name for p in (CODEX / "agents").iterdir()) == sorted(f"{r}.toml" for r in ROLES)


@pytest.mark.parametrize("role", ROLES)
def test_an_agent_file_has_what_codex_needs(role):
    a = agent(role)
    assert a["name"] == role
    assert 40 <= len(a["description"]) <= 400, "the description is shown with every spawn: keep it short"
    assert a["model"] in MODELS and a["model_reasoning_effort"] in EFFORTS
    assert len(a["developer_instructions"].strip()) > 400
    assert set(a) == {"name", "description", "model", "model_reasoning_effort", "developer_instructions"}


@pytest.mark.parametrize("role", ROLES)
def test_an_agent_file_was_read_against_the_claude_worker_as_it_is_now(role):
    first = (CODEX / "agents" / f"{role}.toml").read_text(encoding="utf-8").splitlines()[0]
    match = re.fullmatch(rf"# adapts: config/claude/agents/{role}\.md@([0-9a-f]{{10}})", first)
    assert match, f"{role}.toml: the first line must name the Claude worker and its hash, got {first!r}"
    now = hashlib.sha256(claude_body(role).encode("utf-8")).hexdigest()[:10]
    assert match.group(1) == now, (
        f"config/claude/agents/{role}.md changed since config/codex/agents/{role}.toml was written. "
        f"Read both, update the Codex text when it needs it, then set the hash to {now}."
    )


@pytest.mark.parametrize("role, phrase", [(r, p) for r in ROLES for p in PINNED[r]],
                         ids=lambda v: v.replace(" ", "-")[:40])
def test_a_pinned_rule_is_in_the_agent(role, phrase):
    assert phrase in flat(agent(role)["developer_instructions"]), f"{role}.toml lost: {phrase!r}"


@pytest.mark.parametrize("role", ["verifier", "adversary"])
def test_a_reviewer_reports_and_never_writes_the_merge_gates_line(role):
    """The lines `review: pass <sha> ...` and `adversary: held <sha>` open the
    merge gate. Only Claude's reviewers write them, so the Codex text must not
    ask for one."""
    text = agent(role)["developer_instructions"]
    assert "<sha>" not in text and "git rev-parse HEAD" not in text


def test_the_builder_runs_on_the_one_codex_model_at_medium():
    """Every Codex role runs on GPT-6.3 Astra (the user, 2026-12-15: "for any
    sol use cases use gpt 6.3 astra"). The builder's effort is from the runs
    of that day: at `medium` it passed every hidden test of four build tasks."""
    assert agent("builder")["model"] == "gpt-6.3-astra" and agent("builder")["model_reasoning_effort"] == "medium"


def test_no_instruction_sends_work_to_a_sol_model():
    """The rule table, the Codex rule file and the part of the `codex-exec`
    skill that tells an agent what to do name no Sol model. The dated
    evidence sections of the skill keep the names of the models that were
    run: they are a record."""
    skill = (REPO / "config" / "claude" / "skills" / "codex-exec" / "SKILL.md").read_text(encoding="utf-8")
    assert "\n## Evidence" in skill
    texts = {
        "codex-exec, before Evidence": skill.split("\n## Evidence")[0],
        "delegate": (REPO / "config" / "claude" / "skills" / "delegate" / "SKILL.md").read_text(encoding="utf-8"),
        "AGENTS.src.md": (CODEX / "AGENTS.src.md").read_text(encoding="utf-8"),
        "AGENTS.md": (CODEX / "AGENTS.md").read_text(encoding="utf-8"),
        "CLAUDE.md": (REPO / "config" / "claude" / "CLAUDE.md").read_text(encoding="utf-8"),
    }
    texts.update({f"{role}.toml": (CODEX / "agents" / f"{role}.toml").read_text(encoding="utf-8") for role in ROLES})
    for name, text in texts.items():
        assert not re.findall(r"\bSol\b|-sol\b", text), name


def test_the_docs_name_the_models_that_the_role_files_hold():
    """Found by the verifier of 0.14.0: the known limits still named the builder's model of the version before."""
    def spoken(model):                      # gpt-6.3-astra -> GPT-6.3 Astra
        family, version, name = model.split("-")
        return f"{family.upper()}-{version} {name.capitalize()}"
    limits = (REPO / "docs" / "known-limits.md").read_text(encoding="utf-8")
    builder = agent("builder")
    assert f"**The builder runs on {spoken(builder['model'])} at `{builder['model_reasoning_effort']}`.**" in limits
    skill = (REPO / "config" / "claude" / "skills" / "codex-exec" / "SKILL.md").read_text(encoding="utf-8")
    rules = (REPO / "config" / "claude" / "skills" / "delegate" / "SKILL.md").read_text(encoding="utf-8")
    table = [[cell.strip() for cell in line.strip("|").split("|")] for line in skill.splitlines() if line.startswith("| `")]
    for role in ROLES:
        model, effort = agent(role)["model"], agent(role)["model_reasoning_effort"]
        rows = [row for row in table if row[0] == f"`{role}`"]
        assert len(rows) == 1 and rows[0][2] == f"`{model}`, `{effort}`", (role, rows)      # the row of the role itself
        assert f"**{spoken(model)}** (Codex)" in rules, role
    named = set(re.findall(r"\*\*(GPT-[\d.]+ \w+)\*\* \(Codex\)", rules))
    assert named == {spoken(agent(role)["model"]) for role in ROLES}, "the rules name no Codex model that no role runs on"
    codex_rules = (CODEX / "AGENTS.src.md").read_text(encoding="utf-8")
    listed = set(re.findall(r"^\| `(gpt-[\w.-]+)` +\|", codex_rules, re.M))
    assert listed == {agent(role)["model"] for role in ROLES}, "the Codex model table lists the models of the roles, and no other"


def test_the_reviewers_run_on_the_strongest_codex_model():
    for role in ("verifier", "adversary"):
        assert agent(role)["model"] == "gpt-6.3-astra" and agent(role)["model_reasoning_effort"] == "high"


def test_the_rules_file_names_exactly_these_agents():
    rules = (CODEX / "AGENTS.md").read_text(encoding="utf-8")
    table = rules[rules.index("| `agent_type`"):rules.index("- A builder or Codex brief")]
    assert set(re.findall(r"`(builder|verifier|adversary|[a-z]+er)`", table)) == set(ROLES)


def test_the_install_manifest_links_the_agents():
    manifest = (REPO / "manifest.txt").read_text(encoding="utf-8")
    assert re.search(r"^merge\s+config/codex/agents\s+~/\.codex/agents$", manifest, re.M)


def test_a_goal_brief_is_told_the_same_way_in_every_place():
    """A goal brief has a Done line with no command: "write the check first".
    On 2026-12-15 the builder returned a brief with no check command in 16
    seconds, and with a role that allowed one the answer changed with the
    effort, because the role and the rule file disagreed. So the rule, both
    builder files and the skill say the same thing, and the Codex rule file
    says nothing against it."""
    rules = (REPO / "config" / "claude" / "skills" / "delegate" / "SKILL.md").read_text(encoding="utf-8")
    assert "<!-- rule: delegation.goal -->" in rules
    goal = " ".join(rules.split("<!-- rule: delegation.goal -->")[1].split("<!-- rule:")[0].split())
    for phrase in ("write the check first", "Tier 0 and 1 only", "contract"):
        assert phrase in goal, phrase
    places = {
        "builder.md": (CLAUDE_AGENTS / "builder.md").read_text(encoding="utf-8"),
        "builder.toml": agent("builder")["developer_instructions"],
        "codex-exec": (REPO / "config" / "claude" / "skills" / "codex-exec" / "SKILL.md").read_text(encoding="utf-8").split("\n## Evidence")[0],
    }
    for name, text in places.items():
        flat = " ".join(text.split())
        assert "write the check first" in flat, name
        assert "see them fail" in flat, name
    # The Codex rule file has no room for the rule (its size budget), and it
    # needs none: it returns a brief only when a line is missing, and a goal
    # brief has its Done line. The builder role carries the rule to Codex.
    codex_rules = " ".join((CODEX / "AGENTS.md").read_text(encoding="utf-8").split())
    assert "If Goal, Files or Done is missing, return what is missing" in codex_rules
    assert "exact command" not in codex_rules.split("## Subagent mode")[1], "the subagent rules must not ask for a command"
