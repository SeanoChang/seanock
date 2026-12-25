"""The settings template agrees with the model table in the rules.

The model table of the rules says which model does what, at which effort. It
is in the `delegate` skill (in CLAUDE.md until 2026-12-09). The
settings template is what makes a session start that way. The two drifted with
no error: the table named Fable 5.2 from 2026-11-10, and the template saved an
effort level for Fable 5.1 only until 2026-12-09. A model with no saved level
runs at its own default (`medium` for the 5.5 models and Fable 5.2), not at the
level in the table.

What Claude Code does with these keys (docs read on 2026-12-09, v2.1.337,
and again on 2026-12-25):

- `modelSettings.<id>.effortLevel` is the saved level of one model, by its
  full name. An entry for another version of the model does not apply.
- The top-level `effortLevel` is ignored in the user settings file for
  Opus 5.5, Sonnet 5.5, Haiku 5.5, Fable 5.2 and newer models. So it is no
  fallback for a model that the template forgot.
- A subagent runs on the first of: the `model` of the Agent call, the `model`
  of its worker file, `CLAUDE_CODE_SUBAGENT_MODEL`, the lead's model. The
  variable is the default for an agent that names no model. With
  `CLAUDE_CODE_SUBAGENT_MODEL_FORCE` it goes first, and then the verifier and
  the adversary run on that model, whatever their files say.

These tests read the template and the rules. They do not start a session, so
they do not prove what Claude Code does with the keys, and they do not see the
live settings file, which Claude Code also writes to.

Run: python3 -m pytest tests/test_settings_models.py -q -p no:cacheprovider
"""
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = ROOT / "config" / "claude" / "settings.json.tmpl"
# The model table is a rule that loads on demand: it is in the `delegate` skill.
RULES = ROOT / "config" / "claude" / "skills" / "delegate" / "SKILL.md"

# A model that can be the lead of a session: its name in the table -> the name
# under which Claude Code saves its effort level.
LEADS = {
    "Opus 5.6": "claude-opus-5-6",
    "Fable 5.2": "claude-fable-5-2",
}

ROW = re.compile(r"^\| \*\*(?P<name>[^*]+)\*\*[^|]*\|[^|]*\|(?P<effort>[^|]*)\|\s*$", re.M)
LEVEL = re.compile(r"`(low|medium|high|xhigh|max)`")


def settings():
    return json.loads(TEMPLATE.read_text(encoding="utf-8"))


def table_efforts():
    """Model name -> the first effort level of its row in the model table.

    A row can name several levels ("`high` lead/review · `medium` builder").
    The first one is the level for the lead's own work."""
    efforts = {}
    for row in ROW.finditer(RULES.read_text(encoding="utf-8")):
        level = LEVEL.search(row.group("effort"))
        if level:
            efforts[row.group("name").strip()] = level.group(1)
    return efforts


def test_the_model_table_is_found():
    """Guards the two tests below: a table that the pattern no longer reads
    would make them fail for the wrong reason."""
    assert set(LEADS) <= set(table_efforts()), (
        f"the model table in the `delegate` skill names {sorted(table_efforts())}; "
        f"LEADS in this file expects {sorted(LEADS)}"
    )


@pytest.mark.parametrize("name", sorted(LEADS))
def test_a_lead_model_has_the_effort_of_the_table(name):
    want = table_efforts().get(name)
    assert want, f"the model table in the `delegate` skill has no row for {name}"
    saved = settings().get("modelSettings", {}).get(LEADS[name], {}).get("effortLevel")
    assert saved == want, (
        f"{name}: the table says `{want}`, the template saves {saved!r} under "
        f"modelSettings.{LEADS[name]}. With no saved level the model runs at its "
        "own default."
    )


def test_the_subagent_default_does_not_override_a_worker_file():
    env = settings().get("env", {})
    assert env.get("CLAUDE_CODE_SUBAGENT_MODEL") == "sonnet", (
        "an agent that names no model must not inherit the lead's model: "
        "CLAUDE_CODE_SUBAGENT_MODEL is the default for it"
    )
    assert "CLAUDE_CODE_SUBAGENT_MODEL_FORCE" not in env, (
        "with CLAUDE_CODE_SUBAGENT_MODEL_FORCE the default goes before the "
        "`model` of a worker file, and the reviewers run on Sonnet"
    )


def test_compaction_is_left_to_claude_code():
    """The percent override makes the window 1M on the 1M models, so a session
    compacted near 500K tokens in place of Claude Code's own point near 400K."""
    assert "CLAUDE_AUTOCOMPACT_PCT_OVERRIDE" not in settings().get("env", {})


def test_auto_mode_keeps_the_defaults():
    """A list without "$defaults" replaces the trust list of Claude Code. A
    copy of that list then stays as it was on the day of the copy."""
    auto = settings().get("autoMode", {})
    assert "environment" in auto, "the template gives the trust list by name, so an added entry has its place"
    for name in ("environment", "allow", "soft_deny", "hard_deny"):
        entries = auto.get(name, ["$defaults"])
        assert isinstance(entries, list), f"autoMode.{name} is not a list, and Claude Code ignores it"
        assert "$defaults" in entries, (
            f"autoMode.{name} replaces Claude Code's own list: put \"$defaults\" in it "
            "and add only your own entries"
        )
        copied = [e for e in entries if e.startswith("###") or "None configured" in e]
        assert not copied, f"autoMode.{name} holds a copy of the default text: {copied[:3]}"
