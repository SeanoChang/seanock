"""The finish line: the rule, the skill and the Codex wording say the same thing.

The rule in CLAUDE.md names the five lines, the skill explains them, and the
Codex rules hold both in one place, because Codex has no such skill. The jobs
that measured the rule are in bench/finish-line (tests/test_finish_line_trial.py).

Not covered: that a session writes the five lines. The trial of 2026-12-25
saw them in 11 of 12 reports (bench/finish-line/README.md).

Run: python3 -m pytest tests/test_finish_line_skill.py -q -p no:cacheprovider
"""
import re
from pathlib import Path

from test_design_gate import flat, rule

ROOT = Path(__file__).resolve().parent.parent
SKILL = (ROOT / "config" / "claude" / "skills" / "finish-line" / "SKILL.md").read_text(encoding="utf-8")
CODEX = (ROOT / "config" / "codex" / "AGENTS.md").read_text(encoding="utf-8")
LINES = ["Goal", "Kind", "Score", "Keep", "Trap"]


def test_the_rule_and_the_skill_name_the_same_five_lines():
    text = flat(rule("working.expectation"))
    assert f"five lines ({', '.join(LINES)}: skill `finish-line`)" in text
    block = re.search(r"```text\n(.*?)```", SKILL, re.S).group(1)
    assert re.findall(r"^(\w+):", block, re.M) == LINES


def test_the_line_is_shown_and_the_work_goes_on():
    """Sean reviews at his checkpoints. The five lines are there for him to
    stop a wrong reading, and nobody waits for a yes."""
    assert "and go on" in flat(rule("working.expectation"))
    assert "Do not wait for a yes" in SKILL and "go on" in flat(CODEX.split("finish line in", 1)[1])[:40]


def test_codex_has_the_five_lines_with_their_meaning():
    part = flat(CODEX.split("### Working", 1)[1].split("- Checkpoints:", 1)[0])
    places = [part.index(f"{name}:") for name in LINES]
    assert places == sorted(places)
    for kind in ("fixed", "contract", "judgment"):
        assert f"`{kind}`" in part and f"| {kind} |" in SKILL


def test_a_small_edit_needs_no_finish_line():
    assert "small edits need none" in flat(rule("working.expectation"))
    assert "Not for a small edit" in flat(CODEX) and "not for a worker's brief" in flat(SKILL)
