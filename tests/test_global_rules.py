"""The global rules file keeps its key rules and stays inside a size budget.

Two things went wrong with config/claude/CLAUDE.md before, both with no error:

- A rewrite on 2026-10-31 kept "pick the best design" and dropped the reason
  for it (build cost is low for an agent). Nobody saw the loss for ten days.
- The file loads into every session of every project, so each added line costs
  attention on every task. Nothing stopped it from growing.

So this file pins the rules that must survive a rewrite, by a short phrase
each, and caps the size. To add a rule when the cap is reached, cut another
line first, or raise the cap on purpose in the same commit.

Both checks read the text as a session gets it: Claude Code leaves HTML
comments out of the file when it loads it (seen in 2.1.319), so a comment
costs no attention, and a rule that sits only in a comment is not a rule.
A pin catches a deleted phrase. It does not catch a rule that was negated or
moved into another rule.

Run: python3 -m pytest tests/test_global_rules.py -q -p no:cacheprovider
"""
import re
from pathlib import Path

import pytest

CLAUDE = Path(__file__).resolve().parent.parent / "config" / "claude"
RULES = CLAUDE / "CLAUDE.md"
# Rules that apply only at certain moments load on demand, from a skill.
REVIEW_MERGE = CLAUDE / "skills" / "review-merge" / "SKILL.md"
DELEGATE = CLAUDE / "skills" / "delegate" / "SKILL.md"

# Raised on purpose on 2026-11-14, from 15,100 characters and 220 lines, for
# two rules that Sean decided that day: checkpoints and the design gate. The
# planned move of the merge and delegation procedure into files that load on
# demand is to bring both numbers down again.
# Raised on purpose again on 2026-11-17, from 15,650 characters and 230 lines,
# for the reference rule and one more sentence on unattended runs. Both come
# from a measured session; tests/test_reference_rule.py has the story.
# Lowered on 2026-12-09, from 16,450 characters and 241 lines: the rules for
# review rounds, merges and delegation moved to the skills `review-merge` and
# `delegate`, which a session loads when it reviews, merges or delegates. That
# is the move that the note of 2026-11-14 above planned.
# The same change gave six kept rules a short reason. Five of them are lines
# that only Claude loads (`<name>.why`), so the Codex file did not grow.
MAX_CHARS = 10_198
MAX_LINES = 160

# phrase -> what is lost when it goes missing
PINNED = {
    "you build far faster than a human": "why build cost must not pick the design",
    "take the smallest": "bold design still means the smallest one that meets the need",
    "from the outside in": "a feature starts with an end-to-end check, then unit tests",
    "before the first review": "the reference test comes before a reviewer, not after",
    "its own task": "a tier 2 change does not hold up lower-tier work",
    "Time box": "a time budget fixes the time and varies the scope",
    "cut list": "a time box names what to cut, in order, before work starts",
    "do not stop to ask about reversible work": "between checkpoints the agent decides and goes on",
    "signatures with empty bodies": "the design gate shows the interfaces before any code",
    "After three, stop and ask me": "a fix that fails three times goes back to Sean",
    "that reference is the spec": "a prototype Sean points at decides what is built",
    "A cut is never yours to take": "a part of a reference is dropped only with Sean's yes",
    "do not pick work of your own": "a blocked run ends; it does not start work nobody asked for",
    "load the skill `review-merge`": "the rules for a review, a pull request and a merge load when they apply",
    "load the skill `delegate`": "the rules for handing work to an agent load when they apply",
    "Build the work yourself, unless a piece has its own context": "the default when no delegation rule is loaded",
}

# phrase -> what is lost, for the rules that load on demand
PINNED_ON_DEMAND = {
    REVIEW_MERGE: {
        "Only an Important finding starts a fix round": "what starts a fix round",
        "At the second bug of one class, stop patching": "when to stop patching",
        "A reviewer may fail one task at most 3 times": "the limit on fix rounds",
        "A review passes one commit": "commit before a review",
        "A fix is a change of its own": "a fix gets a failing test and a search for its cause in other places",
        "`main`, `master` and `trunk` are release branches": "no task pull request goes to a release branch",
        "--squash --match-head-commit <sha>": "the merge command that the gate checks",
        "never go around the gate": "a repo with no CI waits for its first workflow",
    },
    DELEGATE: {
        "Split by context, not by role": "what may be handed to another agent",
        "Do not send a brief with a line missing": "a brief has all eight lines",
        "name also the tests, the checkers and the built files": "a brief names every file the change must update",
        "never the implementation history": "a reviewer gets the diff and the goal only",
        "a digest is a lossy handoff": "why bulky output is filtered in the lead first",
        "never inherit Fable by omission": "every agent call has a model",
    },
}

BRIEF_LINES = ["Goal:", "Tier:", "Files:", "Done:", "Context:", "Budget:", "Do not:", "Return:"]


def text():
    """The rules as a session loads them: the file without its HTML comments.

    A line that holds only a rule name (`<!-- rule: x -->`, read by the build
    of the Codex file) goes out whole, with its line end, so that naming the
    rules does not count as growth. Every other comment leaves its line ends
    behind, as before."""
    raw = RULES.read_text(encoding="utf-8")
    raw = re.sub(r"^<!-- rule: [a-z0-9.-]+ -->\n", "", raw, flags=re.M)
    return re.sub(r"<!--.*?-->", "", raw, flags=re.S)


def flat():
    """The text with each run of whitespace as one space, so a phrase that
    wraps over two lines is still found."""
    return " ".join(text().split())


def test_the_file_stays_inside_its_size_budget():
    body = text()
    assert len(body) <= MAX_CHARS, (
        f"CLAUDE.md is {len(body)} characters, over the cap of {MAX_CHARS}. "
        "It loads into every session: cut a line, or raise the cap on purpose."
    )
    lines = body.count("\n")
    assert lines <= MAX_LINES, f"CLAUDE.md is {lines} lines, over the cap of {MAX_LINES}"


@pytest.mark.parametrize("phrase", sorted(PINNED), ids=lambda p: p.replace(" ", "-"))
def test_a_pinned_rule_is_still_in_the_file(phrase):
    assert phrase in flat(), f"CLAUDE.md lost the rule: {PINNED[phrase]} ({phrase!r})"


def test_the_brief_keeps_all_eight_lines():
    body = DELEGATE.read_text(encoding="utf-8")
    missing = [name for name in BRIEF_LINES if f"  {name}" not in body]
    assert not missing, f"the builder brief in the `delegate` skill lost: {missing}"


@pytest.mark.parametrize("path, phrase", [(path, phrase) for path, phrases in PINNED_ON_DEMAND.items() for phrase in phrases],
                         ids=lambda v: v.parent.name if isinstance(v, Path) else v.replace(" ", "-"))
def test_a_rule_that_loads_on_demand_is_in_its_skill_and_only_there(path, phrase):
    skill = " ".join(path.read_text(encoding="utf-8").split())
    assert phrase in skill, f"{path.parent.name} lost the rule: {PINNED_ON_DEMAND[path][phrase]} ({phrase!r})"
    assert phrase not in flat(), f"{phrase!r} is in CLAUDE.md again: a rule is written once"


WHY = {
    "working.expectation.why": "a wrong reading then shows before the work",
    "working.checkpoints.why": "a question costs me a round trip",
    "working.design-gate.why": "a shape is cheap to change on a page",
    "working.craft.why": "each one reads as done to whoever comes next",
    "verify.checks.why": "a mock of our own code agrees with whatever was written against it",
}


@pytest.mark.parametrize("name", sorted(WHY))
def test_a_reason_reads_as_the_end_of_its_rule_and_only_claude_loads_it(name):
    """A reason sits in a rule of its own, right under the rule it explains.
    A session loads the file without the comment lines, so the reason reads
    as the last sentence of that rule's last bullet. The Codex file leaves
    these rules out: it has no room for them (tests/test_codex_rules.py)."""
    raw = RULES.read_text(encoding="utf-8")
    found = re.search(rf"^<!-- rule: {re.escape(name[:-4])} -->\n.*?^<!-- rule: {re.escape(name)} -->\n((?:  \S.*\n)+)",
                      raw, flags=re.M | re.S)
    assert found, f"{name} is not right under the rule it explains, as indented lines"
    between = raw[found.start():found.start(1)]
    assert between.count("<!-- rule: ") == 2, f"another rule stands between {name[:-4]} and its reason"
    assert WHY[name] in " ".join(found.group(1).split())
    assert found.group(1).lstrip().startswith("Why")
    frame = (CLAUDE.parent / "codex" / "AGENTS.src.md").read_text(encoding="utf-8")
    only = [n for line in re.findall(r"<!-- claude-only: (.*?) -->", frame) for n in line.split(", ")]
    assert name in only, f"{name} must be claude-only in AGENTS.src.md"
    assert WHY[name] not in " ".join((CLAUDE.parent / "codex" / "AGENTS.md").read_text(encoding="utf-8").split())


# Words for a rule that moved to a skill. A line that names CLAUDE.md beside
# one of them sends a reader to the file the rule left.
MOVED = re.compile(r"Delegation\b|eight-line brief|agent count|\branking\b|merge command|as `?CLAUDE\.md`? picks", re.I)


def test_no_text_points_at_the_rules_file_for_a_rule_that_moved():
    """Found in review on 2026-12-09: five places still said that the brief,
    the agent count or the model ranking is in CLAUDE.md, after those rules
    had moved to the `delegate` skill. This is that class, line by line. It
    does not see a pointer that runs over two lines."""
    config = CLAUDE.parent
    found = []
    for path in sorted(config.rglob("*")):
        if path.suffix not in (".md", ".py", ".toml", ".sh", ".txt") or not path.is_file():
            continue
        if path in (RULES, REVIEW_MERGE, DELEGATE) or path.name in ("AGENTS.md", "AGENTS.src.md"):
            continue  # the rule files themselves, and the Codex file, which holds every rule
        for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if "CLAUDE.md" in line and MOVED.search(line):
                found.append(f"{path.relative_to(config)}:{number}: {line.strip()[:90]}")
    assert not found, "a pointer to CLAUDE.md for a rule that is now in a skill:\n" + "\n".join(found)


def test_the_rules_file_says_when_each_skill_loads_and_why():
    """A rule that is not loaded is not followed. The pointer is the one part
    of each skill that every session has, so it names the moment and the
    reason."""
    body = flat()
    assert "Before you ask for a review, open a pull request or merge, load the skill `review-merge`" in body
    assert "Before you start an agent or Codex, load the skill `delegate`" in body
    assert body.count("load on demand, because") + body.count("loads on demand, because") == 2
    for path in (REVIEW_MERGE, DELEGATE):
        head = path.read_text(encoding="utf-8").split("\n---\n", 1)[0]
        assert f"name: {path.parent.name}\n" in head
        assert "Load it before you" in head, f"{path.parent.name}: the description says when to load it"
