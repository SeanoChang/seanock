"""evals/review_stats.py counts verifier and adversary review outcomes from transcripts.

Every test builds a small synthetic transcript tree in tmp_path (see
tests/review_stats_fixture.py) and runs the script on it, mostly through its
--json output. The report-line parser is also compared with a second, simple
parser written here, on random generated reports.

Run: python3 -m pytest tests/test_review_stats.py -q -p no:cacheprovider
"""
import importlib.util
import json
import random
import re
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from review_stats_fixture import COORDINATOR, Tree, assistant, report, text, tool_result, tool_use, usage, user  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / "evals" / "review_stats.py"


def load():
    spec = importlib.util.spec_from_file_location("review_stats", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run(root, *args):
    return subprocess.run(
        [sys.executable, "-I", str(SCRIPT), "--root", str(root), *args],
        capture_output=True,
        text=True,
        timeout=60,
    )


def run_json(root, *args):
    p = run(root, "--json", *args)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def tier(data, job, t, period=0):
    return data["jobs"][job]["periods"][period]["tiers"][t]


# ---------------------------------------------------------------- end to end


def test_counts_first_pass_rechecks_and_tokens(tmp_path):
    t = Tree(tmp_path / "p")
    u = usage(inp=10, create=5, read=100, out=7)
    # Tier 1 run: first pass fails with 2 Important, a re-check fails, the next passes.
    t.review("proj", "s1", "2026-11-12", reports=[report("fail", 2), report("fail", 1), report("pass", 0)], use=u)
    # Tier 1 run: passes first time.
    t.review("proj", "s1", "2026-11-13", reports=[report("pass", 0, nit=3)], use=u)
    # Tier 2 run: unverified, no Important.
    t.review("proj", "s1", "2026-11-14", prompt="Goal: x\nTier:     2", reports=[report("unverified", 0)], use=u)
    data = run_json(t.write())
    t1 = tier(data, "verifier", "1")
    assert t1["first_passes"] == 2
    assert t1["pass"] == 1
    assert t1["with_important"] == 1
    assert t1["important_0"] == 1
    assert t1["no_count"] == 0
    assert t1["rechecks"] == 2
    assert t1["rechecks_failed"] == 1
    assert t1["mean_rechecks_per_important_first_pass"] == 2.0
    # Run 1 has 3 rounds x 2 messages; run 2 has 1 round x 2 messages.
    assert t1["tokens_new_input"] == 8 * 15
    assert t1["tokens_cache_read"] == 8 * 100
    assert t1["tokens_output"] == 8 * 7
    t2 = tier(data, "verifier", "2")
    assert (t2["first_passes"], t2["unverified_or_inconclusive"], t2["pass"]) == (1, 1, 0)
    assert data["jobs"]["verifier"]["calls_all_dates"] == 3
    assert data["skipped_lines"] == 0


def test_adversary_recheck_fails_on_broken_with_no_count(tmp_path):
    t = Tree(tmp_path / "p")
    reps = [report("broken", 2), "Verdict: not held. One input breaks it.", "Verdict: broke again",
            report("broken, but only by one Nit", 0), report("held", 0)]
    t.review("proj", "s1", "2026-11-12", kind="adversary", prompt="Tier: 2", reports=reps)
    data = run_json(t.write(), "--job", "adversary")
    t2 = tier(data, "adversary", "2")
    assert (t2["rechecks"], t2["rechecks_failed"]) == (4, 2)


def test_verifier_recheck_with_no_count_does_not_fail_on_verdict(tmp_path):
    t = Tree(tmp_path / "p")
    t.review("proj", "s1", "2026-11-12", reports=[report("fail", 1), "Verdict: fail. Still broken."])
    t1 = tier(run_json(t.write()), "verifier", "1")
    assert (t1["rechecks"], t1["rechecks_failed"]) == (1, 0)


def test_review_line_counts_when_no_count_line(tmp_path):
    t = Tree(tmp_path / "p")
    t.review("proj", "s1", "2026-11-12", reports=["Verdict: fail\nreview: fail abc tier=1 important=2",
                                                   "Verdict: pass\nreview: pass abc tier=1 important=0"])
    t1 = tier(run_json(t.write()), "verifier", "1")
    assert (t1["with_important"], t1["no_count"], t1["rechecks"], t1["rechecks_failed"]) == (1, 0, 1, 0)


def test_adversary_with_no_tier_is_tier_2(tmp_path):
    t = Tree(tmp_path / "p")
    t.review("proj", "s1", "2026-11-12", kind="adversary", prompt="Attack the change.", reports=[report("held", 0)])
    t.review("proj", "s1", "2026-11-12", prompt="Check the change.", reports=[report("pass", 0)])
    data = run_json(t.write())
    assert tier(data, "adversary", "2")["first_passes"] == 1
    assert tier(data, "adversary", "assumed 1")["first_passes"] == 0
    assert tier(data, "verifier", "assumed 1")["first_passes"] == 1


def test_adversary_verdicts(tmp_path):
    t = Tree(tmp_path / "p")
    prompt = "Attack the change. Tier: 2"
    t.review("proj", "s1", "2026-11-12", kind="adversary", prompt=prompt, reports=[report("broken", 1), report("held", 0)])
    t.review("proj", "s1", "2026-11-12", kind="adversary", prompt=prompt, reports=[report("held", 0)])
    t.review("proj", "s1", "2026-11-12", kind="adversary", prompt=prompt, reports=[report("inconclusive", 0)])
    data = run_json(t.write(), "--job", "adversary")
    assert "verifier" not in data["jobs"]
    t2 = tier(data, "adversary", "2")
    assert (t2["first_passes"], t2["pass"], t2["with_important"], t2["unverified_or_inconclusive"]) == (3, 1, 1, 1)
    assert (t2["rechecks"], t2["rechecks_failed"]) == (1, 0)


def test_resumed_session_repeats_tool_use_and_messages_once(tmp_path):
    t = Tree(tmp_path / "p")
    use = usage(inp=1, out=1)
    lead = usage(inp=1000, create=0, read=0, out=10)
    t.review("proj", "s1", "2026-11-12", reports=[report("pass", 0)], use=use, lead_use=lead)
    t.write()
    # A resumed session copies the lead's lines into a new session file.
    orig = (tmp_path / "p" / "proj" / "s1.jsonl").read_text()
    (tmp_path / "p" / "proj" / "s2.jsonl").write_text(orig)
    data = run_json(tmp_path / "p")
    assert data["jobs"]["verifier"]["calls_all_dates"] == 1
    assert tier(data, "verifier", "1")["first_passes"] == 1
    total = data["totals"][0]
    # Lead message (1000 + 10) once, and the agent's 2 messages (1 + 1 each).
    assert total["tokens_new_input"] == 1000 + 2
    assert total["tokens_output"] == 10 + 2
    assert total["sessions"] == 2


def test_message_split_over_lines_counts_usage_once(tmp_path):
    t = Tree(tmp_path / "p")
    u = usage(inp=3, read=4, out=5)
    t.line("proj", "s1", assistant("2026-11-12T00:00:00Z", [text("a")], msg_id="m1", use=u))
    t.line("proj", "s1", assistant("2026-11-12T00:00:00Z", [text("b")], msg_id="m1", use=u))
    # Other line types never count.
    t.line("proj", "s1", {"type": "summary", "timestamp": "2026-11-12T00:00:00Z", "message": {"id": "m2", "usage": u}})
    data = run_json(t.write())
    assert data["totals"][0] == {"sessions": 1, "tokens_new_input": 3, "tokens_cache_read": 4, "tokens_output": 5}


def test_refute_job_is_counted_apart(tmp_path):
    t = Tree(tmp_path / "p")
    t.review("proj", "s1", "2026-11-12", prompt="Refute or confirm a finding list. Tier 1.", reports=[report("fail", 3)])
    t.review("proj", "s1", "2026-11-12", prompt="You are a refuter. Tier: 2", reports=[report("pass", 0)])
    t.review("proj", "s1", "2026-11-12", prompt="Goal: verify. Tier: 1. Then the lead will refute nits.", reports=[report("pass", 0)])
    data = run_json(t.write())
    v = data["jobs"]["verifier"]
    assert v["refute_all_dates"] == 2
    assert v["refute_up_to_end"] == 2
    assert v["periods"][0]["refute_jobs"] == 2
    assert tier(data, "verifier", "1")["first_passes"] == 1
    assert tier(data, "verifier", "2")["first_passes"] == 0


def test_assumed_tier(tmp_path):
    t = Tree(tmp_path / "p")
    t.review("proj", "s1", "2026-11-12", prompt="Goal: check the change.", reports=[report("pass", 0)])
    data = run_json(t.write())
    assert tier(data, "verifier", "assumed 1")["first_passes"] == 1
    assert tier(data, "verifier", "1")["first_passes"] == 0


def test_tier_named_twice_takes_the_declared_line(tmp_path):
    t = Tree(tmp_path / "p")
    prompt = "Review the rebase. The earlier card was tier 2, reviewed already.\nTier: 1 for this delta (UI)."
    t.review("proj", "s1", "2026-11-12", prompt=prompt, reports=[report("pass", 0)])
    # No declared line: the first mention wins.
    t.review("proj", "s1", "2026-11-12", prompt="Tier 2 for the parser, tier 1 for the rest.", reports=[report("pass", 0)])
    data = run_json(t.write())
    assert tier(data, "verifier", "1")["first_passes"] == 1
    assert tier(data, "verifier", "2")["first_passes"] == 1


def test_brief_file_pointer_reads_tier_from_first_read(tmp_path):
    t = Tree(tmp_path / "p")
    t.review(
        "proj", "s1", "2026-11-12",
        prompt="Your brief is at /tmp/brief.md. Read it and do it.",
        read_text="Goal: check the parser.\nTier:     2\nDone: tests pass.",
        reports=[report("fail", 1)],
    )
    data = run_json(t.write())
    assert tier(data, "verifier", "2")["with_important"] == 1
    assert tier(data, "verifier", "assumed 1")["first_passes"] == 0


def test_report_with_no_count_line_and_older_text_reports(tmp_path):
    t = Tree(tmp_path / "p")
    # Older run: no SubagentHandback, the last assistant text is the report; no Count line.
    t.review("proj", "s1", "2026-11-01", reports=[report("fail"), report("pass")], handback=False)
    data = run_json(t.write())
    t1 = tier(data, "verifier", "1")
    assert (t1["first_passes"], t1["no_count"], t1["with_important"], t1["important_0"]) == (1, 1, 0, 0)
    assert (t1["rechecks"], t1["rechecks_failed"]) == (1, 0)
    assert t1["mean_rechecks_per_important_first_pass"] is None


def test_two_count_lines_in_one_report(tmp_path):
    t = Tree(tmp_path / "p")
    two = "Verdict: fail\nBranch a: Important 0 · Nit 1 · Pre-existing 0\nBranch b: Important 1 · Nit 0 · Pre-existing 0"
    t.review("proj", "s1", "2026-11-12", reports=[two])
    data = run_json(t.write())
    assert tier(data, "verifier", "1")["with_important"] == 1
    p = run(tmp_path / "p", "--list")
    assert p.returncode == 0
    assert "important=1" in p.stdout


def test_run_with_no_report(tmp_path):
    t = Tree(tmp_path / "p")
    t.review("proj", "s1", "2026-11-12", reports=[])
    data = run_json(t.write())
    t1 = tier(data, "verifier", "1")
    assert (t1["first_passes"], t1["no_report"]) == (0, 1)


def test_link_through_tool_result_when_meta_is_missing(tmp_path):
    t = Tree(tmp_path / "p")
    t.review("proj", "s1", "2026-11-12", reports=[report("fail", 4)], link="result")
    data = run_json(t.write())
    assert tier(data, "verifier", "1")["with_important"] == 1


def test_non_json_line_is_skipped_and_counted(tmp_path):
    t = Tree(tmp_path / "p")
    t.review("proj", "s1", "2026-11-12", reports=[report("pass", 0)])
    t.line("proj", "s1", '{"type": "assistant", "trunc')
    t.line("proj", "s1", "not json at all")
    data = run_json(t.write())
    assert data["skipped_lines"] == 2
    assert tier(data, "verifier", "1")["first_passes"] == 1
    p = run(tmp_path / "p")
    assert re.search(r"skipped lines\s+2", p.stdout)


def test_date_window_and_split(tmp_path):
    t = Tree(tmp_path / "p")
    for d in ("2026-11-01", "2026-11-05", "2026-11-10", "2026-11-20", "2026-12-09"):
        t.review("proj", "s1", d, reports=[report("pass", 0)])
    root = t.write()
    data = run_json(root, "--from", "2026-11-05", "--to", "2026-11-30")
    v = data["jobs"]["verifier"]
    assert v["calls_all_dates"] == 5
    assert v["calls_up_to_end"] == 4
    assert v["periods"][0]["calls"] == 3
    assert tier(data, "verifier", "1")["first_passes"] == 3
    data = run_json(root, "--from", "2026-11-05", "--to", "2026-11-30", "--split", "2026-11-10")
    assert [p["name"] for p in data["periods"]] == ["2026-11-05 to 2026-11-09", "2026-11-10 to 2026-11-30"]
    assert tier(data, "verifier", "1", 0)["first_passes"] == 1
    assert tier(data, "verifier", "1", 1)["first_passes"] == 2


def test_project_glob(tmp_path):
    t = Tree(tmp_path / "p")
    t.review("-Users-x-dev-alpha", "s1", "2026-11-12", reports=[report("pass", 0)])
    t.review("-Users-x-dev-beta", "s2", "2026-11-12", reports=[report("pass", 0)])
    root = t.write()
    data = run_json(root, "--project", "*alpha")
    assert data["jobs"]["verifier"]["calls_all_dates"] == 1
    assert data["totals"][0]["sessions"] == 1
    data = run_json(root, "--project", "*alpha", "--project", "*beta")
    assert data["jobs"]["verifier"]["calls_all_dates"] == 2


def test_exit_codes(tmp_path):
    assert run(tmp_path / "missing").returncode == 2
    (tmp_path / "p").mkdir()
    assert run(tmp_path / "p", "--from", "2026-13-01").returncode == 2
    assert run(tmp_path / "p", "--to", "yesterday").returncode == 2
    p = run(tmp_path / "p")
    assert p.returncode == 0, p.stderr


def test_output_never_prints_transcript_text(tmp_path):
    t = Tree(tmp_path / "p")
    secret = "ZEBRA-PROMPT-TEXT"
    t.review("proj", "s1", "2026-11-12", prompt=f"{secret} Tier: 1", reports=[report("pass", 0, extra="ZEBRA-REPORT")])
    root = t.write()
    for args in ((), ("--json",), ("--list",), ("--split", "2026-11-12")):
        out = run(root, *args).stdout
        assert "ZEBRA" not in out


def test_list_lines(tmp_path):
    t = Tree(tmp_path / "p")
    _, aid = t.review("proj", "s1", "2026-11-12", prompt="Tier: 2", reports=[report("fail", 3)])
    p = run(t.write(), "--list")
    lines = [ln for ln in p.stdout.splitlines() if aid in ln]
    assert len(lines) == 1
    assert lines[0].split() == ["2026-11-12", aid, "verify", "tier=2", "verdict=fail", "important=3"]


def test_json_equals_table(tmp_path):
    t = Tree(tmp_path / "p")
    u = usage(inp=2, create=1, read=9, out=4)
    t.review("proj", "s1", "2026-11-01", reports=[report("fail")], handback=False, use=u)
    t.review("proj", "s1", "2026-11-12", reports=[report("fail", 2), report("pass", 0)], use=u)
    t.review("proj", "s1", "2026-11-13", prompt="Tier: 2", reports=[report("fail", 1), report("fail", 1), report("pass", 0)], use=u)
    t.review("proj", "s1", "2026-11-13", prompt="Goal: none", reports=[report("unverified", 0)], use=u)
    t.review("proj", "s1", "2026-11-14", prompt="Refute a finding list.", reports=[report("pass", 0)], use=u)
    t.review("proj", "s1", "2026-11-14", kind="adversary", prompt="Tier: 2", reports=[report("broken", 1)], use=u)
    t.review("proj", "s1", "2026-11-14", prompt="Tier: 0", reports=[report("pass", 0)], use=u)
    root = t.write()
    mod = load()
    for extra in ((), ("--split", "2026-11-10")):
        data = run_json(root, *extra)
        table = parse_table(run(root, *extra).stdout)
        want = flatten(mod, data)
        assert table == want
        # The check is not empty: it covers every tier row of both jobs in every period.
        assert len(want) >= 2 * len(data["periods"]) * 5 * len(mod.TIER_ROWS)


# ------------------------------------------- quoted text is not a declaration


def test_a_bullet_that_quotes_a_count_is_not_a_count_line(tmp_path):
    t = Tree(tmp_path / "p")
    quote = '  - Count label, the Nit separator, prose such as "closes Important 1 and Nit 1", and the second branch.'
    t.review("proj", "s1", "2026-11-12", reports=[report("pass", 0, nit=5, extra=quote)])
    t1 = tier(run_json(t.write()), "verifier", "1")
    assert (t1["with_important"], t1["important_0"]) == (0, 1)


def test_a_tier_template_in_the_brief_is_not_the_tier(tmp_path):
    t = Tree(tmp_path / "p")
    prompt = "Break the change. Tier 2.\nA brief has a line `Tier: 0 | 1 | 2`, and the script must not read it."
    t.review("proj", "s1", "2026-11-12", kind="adversary", prompt=prompt, reports=[report("held", 0)])
    data = run_json(t.write())
    assert tier(data, "adversary", "2")["first_passes"] == 1
    assert tier(data, "adversary", "0")["first_passes"] == 0


def test_a_file_the_brief_does_not_name_is_not_the_brief(tmp_path):
    t = Tree(tmp_path / "p")
    rules = "Review rules.\nTier:     2\nGive tier 2 work its own task."
    # The agent reads a file of its own choice first: its text names no tier for this run.
    t.review("proj", "s1", "2026-11-12", prompt="Check the change in the worktree.", read_text=rules,
             reports=[report("pass", 0)])
    data = run_json(t.write())
    assert tier(data, "verifier", "assumed 1")["first_passes"] == 1
    assert tier(data, "verifier", "2")["first_passes"] == 0


# ------------------------------------------------------- rounds and reports


def test_a_recheck_sent_as_plain_text_counts(tmp_path):
    t = Tree(tmp_path / "p")
    # The harness refused the second hand-back, so the agent replied in plain text.
    t.review("proj", "s1", "2026-11-12", reports=[report("fail", 2), report("fail", 1), report("pass", 0)],
             handback=[True, False, False])
    t1 = tier(run_json(t.write()), "verifier", "1")
    assert (t1["first_passes"], t1["with_important"]) == (1, 1)
    assert (t1["rechecks"], t1["rechecks_failed"]) == (2, 1)


def test_a_report_sent_again_is_not_a_second_recheck(tmp_path):
    t = Tree(tmp_path / "p")
    again = "I re-checked the fix, and the verdict is fail.\n**Count:** Important 1 · Nit 0 · Pre-existing 0"
    # Round 3 runs no tool: the lead asked for the round 2 report again.
    t.review("proj", "s1", "2026-11-12", reports=[report("fail", 2), report("fail", 1), again],
             handback=[True, True, False], tools=[True, True, False])
    t1 = tier(run_json(t.write()), "verifier", "1")
    assert (t1["rechecks"], t1["rechecks_failed"]) == (1, 1)


def test_a_plain_report_with_no_tool_counts_when_no_report_came_before_it(tmp_path):
    t = Tree(tmp_path / "p")
    # Round 2 gave no report (the agent only said that it waits). Round 3 has
    # no tool call, but it sends nothing again: it is the first report of that re-check.
    t.review("proj", "s1", "2026-11-12", reports=[report("fail", 2), "I wait for the test run.", report("fail", 1)],
             handback=[True, False, False], tools=[True, True, False])
    t1 = tier(run_json(t.write()), "verifier", "1")
    assert (t1["rechecks"], t1["rechecks_failed"]) == (1, 1)


def test_a_run_whose_texts_have_no_verdict_takes_its_last_text(tmp_path):
    t = Tree(tmp_path / "p")
    t.review("proj", "s1", "2026-11-01", reports=["All four checks ran, and I found nothing to report."], handback=False)
    t1 = tier(run_json(t.write()), "verifier", "1")
    assert (t1["first_passes"], t1["no_count"], t1["no_report"]) == (1, 1, 0)


def test_a_reply_with_no_verdict_and_no_count_is_not_a_recheck(tmp_path):
    t = Tree(tmp_path / "p")
    t.review("proj", "s1", "2026-11-12", reports=[report("pass", 0), "Noted. I stop here."], handback=[True, False])
    t1 = tier(run_json(t.write()), "verifier", "1")
    assert (t1["first_passes"], t1["rechecks"]) == (1, 0)


def test_a_message_of_the_lead_before_the_first_report_starts_no_first_pass(tmp_path):
    t = Tree(tmp_path / "p")
    ts = "2026-11-12T10:00:00.000Z"
    _, aid = t.review("proj", "s1", "2026-11-12", reports=[])
    t.agent_line("proj", "s1", aid, assistant(ts, [text("I read the diff first.")]))
    t.agent_line("proj", "s1", aid, user(ts, COORDINATOR + "\nAlso look at the second file."))
    cmd = tool_use("Bash", {"command": "git diff"})
    t.agent_line("proj", "s1", aid, assistant(ts, [text("Both files are read."), cmd]))
    t.agent_line("proj", "s1", aid, user(ts, [tool_result(cmd["id"], "ok")]))
    t.agent_line("proj", "s1", aid, assistant(ts, [tool_use("SubagentHandback", {"message": report("pass", 0)})]))
    t1 = tier(run_json(t.write()), "verifier", "1")
    assert (t1["first_passes"], t1["pass"], t1["important_0"], t1["no_count"], t1["rechecks"]) == (1, 1, 1, 0, 0)


def test_a_notice_of_the_harness_starts_no_round_and_hides_no_report(tmp_path):
    t = Tree(tmp_path / "p")
    ts = "2026-11-12T10:00:00.000Z"
    _, aid = t.review("proj", "s1", "2026-11-12", reports=[report("fail", 1), report("fail", 2)], handback=[True, False])
    # After the plain-text re-check, a notice arrives and the agent answers it.
    t.agent_line("proj", "s1", aid, user(ts, "[SYSTEM NOTIFICATION - NOT USER INPUT]\nA background command ended."))
    t.agent_line("proj", "s1", aid, assistant(ts, [text("That notice is for an old listing. It changes nothing.")]))
    t1 = tier(run_json(t.write()), "verifier", "1")
    assert (t1["first_passes"], t1["rechecks"], t1["rechecks_failed"]) == (1, 1, 1)


def test_a_text_report_that_a_hand_back_repeats_counts_once(tmp_path):
    t = Tree(tmp_path / "p")
    ts = "2026-11-12T10:00:00.000Z"
    _, aid = t.review("proj", "s1", "2026-11-12", reports=[report("fail", 1)], handback=False)
    t.agent_line("proj", "s1", aid, user(ts, "[handback-send-enforce] Your report has not been delivered."))
    t.agent_line("proj", "s1", aid, assistant(ts, [tool_use("SubagentHandback", {"message": report("fail", 1)})]))
    t1 = tier(run_json(t.write()), "verifier", "1")
    assert (t1["first_passes"], t1["with_important"], t1["rechecks"]) == (1, 1, 0)


def test_an_older_run_takes_its_last_text_with_a_verdict(tmp_path):
    t = Tree(tmp_path / "p")
    ts = "2026-11-01T10:00:00.000Z"
    _, aid = t.review("proj", "s1", "2026-11-01", reports=[])
    for words in ("Verdict: fail\nCount: Important 2 · Nit 0", "Two more checks ran.", "Verdict: pass\nCount: Important 0 · Nit 1",
                  "The scratch files are removed."):
        t.agent_line("proj", "s1", aid, assistant(ts, [text(words)]))
    t1 = tier(run_json(t.write()), "verifier", "1")
    assert (t1["first_passes"], t1["pass"], t1["important_0"], t1["with_important"]) == (1, 1, 1, 0)


def test_a_recheck_with_two_count_lines_fails_when_either_is_above_0(tmp_path):
    t = Tree(tmp_path / "p")
    two = "Verdict: fail\n**Count (a1b2):** Important 1 · Nit 0\n**Count (c3d4):** Important 0 · Nit 0"
    t.review("proj", "s1", "2026-11-12", reports=[report("fail", 1), two])
    t1 = tier(run_json(t.write()), "verifier", "1")
    assert (t1["rechecks"], t1["rechecks_failed"]) == (1, 1)


def test_the_to_day_is_in_the_period(tmp_path):
    t = Tree(tmp_path / "p")
    t.review("proj", "s1", "2026-11-30", reports=[report("pass", 0)])
    t.review("proj", "s1", "2026-12-01", reports=[report("pass", 0)])
    data = run_json(t.write(), "--from", "2026-11-01", "--to", "2026-11-30")
    assert tier(data, "verifier", "1")["first_passes"] == 1
    assert data["jobs"]["verifier"]["calls_up_to_end"] == 1


# ------------------------------------------------------------------- tokens


def test_a_message_written_over_lines_takes_its_largest_token_counts(tmp_path):
    t = Tree(tmp_path / "p")
    ts = "2026-11-02T00:00:00Z"
    # Older transcripts: one line for each block; the first gives the output so far.
    t.line("proj", "s1", assistant(ts, [text("thinking")], msg_id="m1", use=usage(inp=3, read=4, out=4)))
    t.line("proj", "s1", assistant(ts, [text("answer")], msg_id="m1", use=usage(inp=3, read=4, out=354)))
    _, aid = t.review("proj", "s1", "2026-11-02", reports=[], lead_use=usage())
    t.agent_line("proj", "s1", aid, assistant(ts, [text("a")], msg_id="m2", use=usage(inp=1, out=2)))
    t.agent_line("proj", "s1", aid, assistant(ts, [tool_use("SubagentHandback", {"message": report("pass", 0)})],
                                              msg_id="m2", use=usage(inp=1, out=90)))
    data = run_json(t.write())
    assert data["totals"][0]["tokens_output"] == 354 + 90
    assert data["totals"][0]["tokens_new_input"] == 3 + 1
    t1 = tier(data, "verifier", "1")
    assert (t1["tokens_new_input"], t1["tokens_output"]) == (1, 90)


# ------------------------------------------------------- hostile transcripts


def test_a_long_line_of_separators_does_not_slow_the_script(tmp_path):
    t = Tree(tmp_path / "p")
    hostile = "Important 1 " + "| " * 500_000
    blank = "\n" * 200_000
    t.review("proj", "s1", "2026-11-12", prompt="Tier: 1 " + hostile + blank + "tier " + " " * 100_000,
             reports=[report("fail", 3, extra=hostile + "\n" + "Count" + " " * 100_000 + blank + '"' * 100_000)])
    # run() stops the script after 60 s. A search that goes back over the line
    # takes hours on this input.
    t1 = tier(run_json(t.write()), "verifier", "1")
    assert (t1["first_passes"], t1["with_important"]) == (1, 1)


def test_the_root_can_be_spelled_in_any_way(tmp_path):
    t = Tree(tmp_path / "p")
    t.review("proj", "s1", "2026-11-12", reports=[report("pass", 0)])
    t.review("proj", "s2", "2026-11-12", reports=[report("pass", 0)])
    root = str(t.write())
    for spelled in (root, root + "/", root + "//", root.replace("/p", "//p"), root + "/.", root + "/proj/.."):
        assert run_json(spelled)["totals"][0]["sessions"] == 2, spelled


def test_odd_transcript_content_never_stops_the_script(tmp_path):
    t = Tree(tmp_path / "p")
    ts = "2026-11-12T10:00:00.000Z"
    _, aid = t.review("proj", "s1", "2026-11-12", reports=[report("fail", 1)])
    # A text block with no text, in the agent and in a user line of the lead.
    t.agent_line("proj", "s1", aid, assistant(ts, [{"type": "text", "text": None}, {"type": "text"}]))
    t.agent_line("proj", "s1", aid, user(ts, [{"type": "text", "text": None}]))
    t.line("proj", "s1", user(ts, [{"type": "text", "text": None}]))
    # Ids that are not text, and a line nested too deep to parse.
    t.line("proj", "s1", assistant(ts, [{"type": "tool_use", "id": ["x"], "name": "Agent",
                                         "input": {"subagent_type": "verifier", "prompt": "p"}}], msg_id=["m"]))
    t.line("proj", "s1", user(ts, [{"type": "tool_result", "tool_use_id": {"a": 1}}], {"agentId": "a1"}))
    t.line("proj", "s1", "[" * 200_000 + "]" * 200_000)
    root = t.write()
    data = run_json(root)
    assert data["skipped_lines"] == 1
    assert tier(data, "verifier", "1")["with_important"] == 1
    assert run(root, "--list").returncode == 0


def test_a_meta_file_that_cannot_be_read_never_stops_the_script(tmp_path):
    t = Tree(tmp_path / "p")
    _, aid = t.review("proj", "s1", "2026-11-12", reports=[report("fail", 1)])
    root = t.write()
    meta = root / "proj" / "s1" / "subagents" / f"agent-{aid}.meta.json"
    for bad in ("[" * 200_000 + "]" * 200_000, "[1, 2]", "not json", '{"toolUseId": ["x"]}', ""):
        meta.write_text(bad)
        # The run is still found, through the tool result of the lead.
        assert tier(run_json(root), "verifier", "1")["with_important"] == 1, bad[:20]


ODD_VALUES = [None, True, 0, -1, 1.5, "", "x", "\x1b[31m", [], ["user"], [["x"]], {}, {"a": 1}, {"type": "text"},
              "user", "assistant", "tool_use", "tool_result", "text", "Agent", "Read", "SubagentHandback", "verifier",
              "2026-11-12T10:00:00Z", "not a date", 10 ** 30]


def _odd(rng):
    """One odd value, as a copy: a later change must not reach the list above."""
    return json.loads(json.dumps(rng.choice(ODD_VALUES)))


def _spots(value, path=()):
    """Every place in a JSON value: (path, value) for each key and each list item, at any depth."""
    out = []
    items = value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()
    for k, v in items:
        out.append((path + (k,), v))
        out += _spots(v, path + (k,))
    return out


def _odd_copy(rng, obj):
    """A copy of one transcript line with one to three values changed to a
    value of another type, or dropped, at random places."""
    obj = json.loads(json.dumps(obj))
    for _ in range(rng.randint(1, 3)):
        spots = _spots(obj)
        if not spots:
            return _odd(rng)
        path, _ = rng.choice(spots)
        holder = obj
        for k in path[:-1]:
            holder = holder[k]
        if rng.random() < 0.2:
            del holder[path[-1]]
        else:
            holder[path[-1]] = _odd(rng)
    return obj


def test_no_change_of_a_value_or_its_type_ends_the_script(tmp_path, capsys):
    """Transcripts with values of the wrong type at random places: every line
    of every file, the meta files too. The script must give a result for
    each tree. A break of this class was found three times by reading the
    code, so this test looks for the next one by trying."""
    mod = load()
    t = Tree(tmp_path / "seed")
    t.review("proj", "s1", "2026-11-12", prompt="Your brief is at /tmp/brief.md.", read_text="Tier: 2",
             reports=[report("fail", 2), report("fail", 1), report("pass", 0)], handback=[True, False, True],
             use=usage(inp=3, create=1, read=5, out=7), lead_use=usage(inp=9, out=2))
    t.review("proj", "s1", "2026-11-13", kind="adversary", prompt="Break it. Tier 2.", reports=[report("held", 0)], link="result")
    t.review("proj", "s2", "2026-11-01", reports=["Verdict: pass"], handback=False)
    seed = t.write()
    files = sorted(p for p in seed.rglob("*") if p.is_file())
    rng = random.Random(20261209)
    changed_results = 0
    for n in range(300):
        root = tmp_path / f"t{n}"
        for src in files:
            dst = root / src.relative_to(seed)
            dst.parent.mkdir(parents=True, exist_ok=True)
            if src.name.endswith(".meta.json"):
                meta = json.loads(src.read_text())
                dst.write_text(json.dumps(_odd_copy(rng, meta) if rng.random() < 0.3 else meta))
                continue
            lines = [json.loads(ln) for ln in src.read_text().splitlines()]
            dst.write_text("".join(json.dumps(_odd_copy(rng, ln) if rng.random() < 0.4 else ln) + "\n" for ln in lines))
        for args in (["--json"], ["--list"], []):
            assert mod.main(["--root", str(root), *args]) == 0, n
        out = capsys.readouterr().out
        changed_results += '"first_passes": 3' not in out
    # The changes reach the parts that the script reads: many trees give other numbers.
    assert changed_results > 50, changed_results


def test_list_prints_an_agent_id_as_an_id(tmp_path):
    t = Tree(tmp_path / "p")
    ts = "2026-11-12T10:00:00.000Z"
    for n, bad in enumerate(("a1\x1b[31m\n2026-01-01  fake  verify", "a2\ud800z")):
        call = tool_use("Agent", {"subagent_type": "verifier", "prompt": "Tier: 1"})
        t.line("proj", f"s{n}", assistant(ts, [call]))
        # As JSON text with escapes: a lone surrogate cannot be written as UTF-8.
        t.line("proj", f"s{n}", json.dumps(user(ts, [tool_result(call["id"], "done")], {"agentId": bad})))
    root = t.write()
    p = subprocess.run([sys.executable, "-I", str(SCRIPT), "--root", str(root), "--list"], capture_output=True, timeout=60)
    assert p.returncode == 0, p.stderr
    out = p.stdout.decode("ascii")
    assert "\x1b" not in out
    assert len(out.splitlines()) == 2
    assert all(ln.startswith("2026-11-12  a") for ln in out.splitlines())


def test_a_split_with_no_day_before_it_is_a_date_that_cannot_be_used(tmp_path):
    (tmp_path / "p").mkdir()
    p = run(tmp_path / "p", "--split", "0001-01-01")
    assert p.returncode == 2
    assert "Traceback" not in p.stderr


def fmt(v):
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:.2f}"
    return str(v)


def flatten(mod, data):
    """The JSON as {(section, block, column, label): cell text}."""
    out = {}
    for job, j in data["jobs"].items():
        for key, label in mod.ALL_DATES_ROWS:
            out[(job, "all dates", 0, label)] = fmt(j[key])
        for i, p in enumerate(j["periods"]):
            for key, label in mod.PERIOD_ROWS:
                out[(job, "runs", i, label)] = fmt(p[key])
            for tk, title in mod.TIER_TITLES:
                for key, label in mod.TIER_ROWS:
                    out[(job, title, i, label)] = fmt(p["tiers"][tk][key])
    for i, p in enumerate(data["totals"]):
        for key, label in mod.TOTAL_ROWS:
            out[("totals", "all sessions and subagents", i, label)] = fmt(p[key])
    return out


def parse_table(out):
    """The table as {(section, block, column, label): cell text}: '== ' opens a
    section, '-- ' a block, a blank line ends the block, and a row is a label
    and cells split by 2+ spaces."""
    vals = {}
    section = block = None
    for ln in out.splitlines():
        if ln.startswith("== "):
            section, block = ln[3:].strip(), None
            continue
        if ln.startswith("-- "):
            block = ln[3:].strip()
            continue
        if not ln.strip():
            block = None
            continue
        if section is None or block is None:
            continue
        label, *cells = re.split(r"\s{2,}", ln.strip())
        for i, c in enumerate(cells):
            vals[(section, block, i, label)] = c
    return vals


# ----------------------------------------------------- unit: tier and job


@pytest.mark.parametrize(
    "brief,want",
    [
        ("Goal: x\nTier:     2\nFiles: y", 2),
        ("Review one commit. Tier 1.", 1),
        ("**Tier:** 0 (docs)", 0),
        ("tier-2 parser work", 2),
        ("Tier 2: it was written as tier 1 (UI), but a check raised it.", 2),
        ("the earlier card was tier 2. Tier: 1 for this delta", 1),
        ("End with `review: pass <sha> tier=<n> important=0`.", None),
        ("three tiers 1 to 2", None),
        ("no tier here", None),
        # A statement with more than one tier is a template or a choice.
        ("Tier:     0 | 1 | 2", None),
        ("**Tier:** 0 | 1 | 2", None),
        ("tier 1 or 2, the diff decides", None),
        ("tier 1/2", None),
        ("Break it. Tier 2.\nThe brief format has a line Tier: 0 | 1 | 2.", 2),
        ("Tier: 0 | 1 | 2\nTier: 1", 1),
        ("Tier 2, 4 files", 2),
        ("Tier: 2, 3 files changed", 2),
        ("Tier 1, 2 commits on dev", 1),
        ("tier 2 / 1 commit", 2),
        ("tier 0|1|2", None),
        # Quoted text and code are not the brief's own words.
        ('The script reads "Tier: 0" wrong. Tier 2.', 2),
        ("```\n+Tier: 1\n```\nTier: 2", 2),
        ("```\nTier: 1\n```", None),
        ("Tier: 1\n```\nan open block that never closes", 1),
        ("```\nan open block that never closes\nTier: 2", 2),
        ("x" * 2500 + " Tier: 2", None),
    ],
)
def test_find_tier(brief, want):
    assert load().find_tier(brief) == want


@pytest.mark.parametrize(
    "brief,want",
    [
        ("Refute a finding list. Tier 1.", True),
        ("Refute or confirm each claim below.", True),
        ("Confirm or refute five claims.", True),
        ("Act as a refuter. Below are 4 findings.", True),
        ("You are the refuter for a review finding list.", True),
        ("Goal: confirm or correct a list of numeric findings.", True),
        ("Refute mode. Read-only.", True),
        ("Goal: verify one commit. Tier 1.", False),
        ("Review one commit, then confirm or refute one finding. Tier 1.", False),
        ("Verify the change. " + "x" * 400 + " then refute nothing", False),
        ("Check one commit. A refuter read the finding list before you.", False),
    ],
)
def test_is_refute(brief, want):
    assert load().is_refute(brief) is want


# ------------------------------------ unit: report parser against a reference


def simple_parse(report_text, kind):
    """A second, deliberately plain parser: token and character scans, no shared regex."""
    names = {"pass": "pass", "fail": "fail", "unverified": "unverified"} if kind == "verifier" else {
        "broken": "broken", "broke": "broken", "held": "held", "inconclusive": "inconclusive"}
    lines = report_text.splitlines()

    def first_word(s):
        """All word tokens of s: runs of letters, digits and '_', lower case."""
        tok = ""
        out = []
        for ch in s.lower() + " ":
            if ch.isalnum() or ch == "_":
                tok += ch
            else:
                if tok:
                    out.append(tok)
                tok = ""
        return out

    def spans(s):
        """(start, end) of each token of first_word(s)."""
        out, start = [], None
        for k, ch in enumerate(s + " "):
            if ch.isalnum() or ch == "_":
                if start is None:
                    start = k
            elif start is not None:
                out.append((start, k))
                start = None
        return out

    def verdict_at(toks, i):
        """The verdict that starts at token i, or None. "not held" is broken."""
        if kind == "adversary" and toks[i] == "not" and toks[i + 1:i + 2] == ["held"]:
            return "broken"
        return names.get(toks[i])

    def first_verdict(toks):
        for i in range(len(toks)):
            v = verdict_at(toks, i)
            if v:
                return v
        return None

    def is_word(ch):
        return ch.isalnum() or ch == "_"

    verdict = None
    for i, ln in enumerate(lines):
        # A Verdict line: its first word is "verdict", or a list number then "verdict".
        toks = first_word(ln)
        if toks[:1] == ["verdict"] or (toks[:1] and toks[0].isdigit() and toks[1:2] == ["verdict"]):
            at = ln.lower().find("verdict")
        else:
            continue
        verdict = first_verdict(first_word(ln[at + 7:]))
        if verdict is None:
            nxt = next((x for x in lines[i + 1:] if x.strip()), "")
            toks = first_word(nxt)
            verdict = (verdict_at(toks, 0) if toks else None) or "other"
        break
    if verdict is None:
        for ln in lines:
            toks = first_word(ln)
            if len(toks) > 1 and toks[0] in ("review", "check", "adversary"):
                verdict = verdict_at(toks, 1)
                if verdict:
                    break
        if verdict is None:
            first = next((x for x in lines if x.strip()), "")
            toks = first_word(first)
            if toks:
                verdict = verdict_at(toks, 0)

    # Count lines are read outside code fences and double quotes.
    fences = [k for k, ln in enumerate(lines) if ln.lstrip(" \t")[:3] in ("```", "~~~")]
    if len(fences) % 2:
        del fences[-1]
    shown = []
    for k, ln in enumerate(lines):
        if any(fences[f] <= k <= fences[f + 1] for f in range(0, len(fences), 2)):
            continue
        out, at = "", 0
        while True:
            q1 = ln.find('"', at)
            q2 = ln.find('"', q1 + 1) if q1 >= 0 else -1
            if q2 < 0:
                out += ln[at:]
                break
            out += ln[at:q1] + '""'
            at = q2 + 1
        shown.append(out)

    def label_end(ln):
        """Where a declared Count label ends (after its colon), or None.
        The label: markup, an optional list number with '.' or ')', markup,
        the word "count", then a colon at most 80 characters on."""
        markup = "*_#`"
        k = 0
        while k < len(ln) and (ln[k] in markup or ln[k].isspace()):
            k += 1
        d = k
        while d < len(ln) and ln[d].isdigit():
            d += 1
        if d > k and d < len(ln) and ln[d] in ".)":
            k = d + 1
            while k < len(ln) and (ln[k] in markup or ln[k].isspace()):
                k += 1
        if ln[k:k + 5].lower() != "count" or is_word(ln[k + 5:k + 6] or " "):
            return None
        colon = ln.find(":", k + 5)
        return colon + 1 if 0 <= colon <= k + 5 + 80 else None

    # "important N" pairs and "nit N" pairs, by tokens. A "nit N" counts only
    # after a list separator: "and Nit 1" is prose.
    declared, loose = [], []
    for ln in shown:
        toks = first_word(ln)
        sp = spans(ln)
        n = len(toks)

        def is_nit(j):
            return toks[j] == "nit" and toks[j + 1].isdigit() and any(
                c in "·|,;" for c in ln[sp[j - 1][1]:sp[j][0]])
        end = label_end(ln)
        frm = end or 0
        starts = [k for k in range(n - 1) if toks[k] == "important" and toks[k + 1].isdigit() and sp[k][0] >= frm]
        if not starts:
            continue
        if end is None and not any(is_nit(j) for j in range(starts[0] + 2, n - 1)):
            continue
        got = [int(toks[starts[0] + 1])]
        # A later "important N" on the line is another branch when "nit N"
        # follows it before the next "important N".
        for a, k in enumerate(starts[1:], 1):
            stop = starts[a + 1] if a + 1 < len(starts) else n
            if any(is_nit(j) for j in range(k + 2, min(stop, n - 1))):
                got.append(int(toks[k + 1]))
        (declared if end is not None else loose).extend(got)
    counts = declared or loose
    if not counts:
        # A "review:" line with important=N.
        for ln in lines:
            k = 0
            while k < len(ln) and not is_word(ln[k]):
                k += 1
            rest = ln[k:]
            if rest[:6].lower() != "review" or (len(rest) > 6 and is_word(rest[6])):
                continue
            if not rest[6:].lstrip().startswith(":"):
                continue
            low = ln.lower()
            p = low.find("important")
            while p >= 0:
                q = p + 9
                if (p == 0 or not is_word(low[p - 1])) and (q >= len(low) or not is_word(low[q])):
                    while q < len(low) and low[q].isspace():
                        q += 1
                    if q < len(low) and low[q] == "=":
                        q += 1
                        while q < len(low) and low[q].isspace():
                            q += 1
                        d = q
                        while d < len(low) and low[d].isdigit():
                            d += 1
                        if d > q and (d >= len(low) or not is_word(low[d])):
                            counts.append(int(low[q:d]))
                            break
                p = low.find("important", p + 1)
    return verdict, counts


def random_report(rng, kind):
    words = ("pass", "fail", "unverified") if kind == "verifier" else (
        "broken", "held", "inconclusive", "broke", "not held", "Not  held", "broken, but only by one Nit")
    decoys = ["The tests pass.", "Nit: a comment typo.", "Important: read the diff.", "nothing failed", "",
              "Held up well.", "review line follows", "important=0 tier=1", "Pre-existing bug in x.",
              "- all three judge verdicts and scores", "The verdict is below.", "Verdicts: see each item",
              "I found 3 Important behaviour gaps.", "Important 2 open items remain.", "Counts: Important 4",
              "Not held up by anything.", "check: see below", "review of the diff: important=3",
              "reviewer: pass important=1", "1count Important 3", "The fix closes Important 1 and Nit 1.",
              "```", "~~~", "  ```text", "adversary: held abc123", "adversary: broke Important 1 · Nit 1",
              '- Count label, the Nit separator, prose such as "closes Important 1 and Nit 1".',
              'The line "Count: Important 4 · Nit 0" is read wrong.', "> **Count:** Important 5 · Nit 1",
              "- Count: Important 6 · Nit 2", "Count (branch a): Important 9", "Count of them, Important 3 · Nit 1",
              'Its real line is `**Count:** Important 0 · Nit 5`, and a "quote', "3) Count: Important 2"]
    lines = []
    for _ in range(rng.randint(0, 2)):
        lines.append(rng.choice(decoys))
    style = rng.randint(0, 5)
    w = rng.choice(words)
    if style == 0:
        lines.append(f"1. **Verdict:** {w}. Some reason.")
    elif style == 1:
        lines.append(f"Verdict: {w.upper()}")
    elif style == 2:
        lines.append("**Verdict:**")
        lines.append(rng.choice([f"{w}, with notes", "see below", ""]) or "\n")
    elif style == 3:
        lines.append(f"review: {w} abc123 tier=1 important={rng.randint(0, 3)}")
    elif style == 4:
        lines.insert(0, f"**{w.capitalize()}**, with one finding.")
    for _ in range(rng.randint(0, 3)):
        sep = rng.choice([" · ", ", ", " | ", "; "])
        b = rng.choice(["", "**"])
        colon = rng.choice(["", ":"])
        note = rng.choice(["", " (F1, F2)", " (one in the parser)", " new", "."])
        parts = [f"{b}Important{b}{colon} {rng.randint(0, 12)}{note}"]
        if rng.random() < 0.7:
            parts.append(f"Nit{colon} {rng.randint(0, 9)}")
            if rng.random() < 0.6:
                parts.append(f"Pre-existing{colon} {rng.randint(0, 3)}")
        if kind == "adversary" and rng.random() < 0.5:
            parts.append(f"Out of scope {rng.randint(0, 2)}")
        if rng.random() < 0.2:
            parts.append(f"Open from before: Important {rng.randint(0, 5)}")
        if rng.random() < 0.2:
            parts.append(f"rim: Important {rng.randint(0, 5)}{note} · Nit {rng.randint(0, 3)}")
        if rng.random() < 0.2:
            parts.append(f"the fix closes Important {rng.randint(0, 3)} and Nit {rng.randint(0, 3)}")
        prefix = rng.choice(["", "2. **Count:** ", "Count: ", "Branch b: ", "- ", "## Count (new): ", "- Count: "])
        tick = rng.choice(["", "`", '"'])
        lines.append(prefix + tick + sep.join(parts) + tick)
    if rng.random() < 0.3:
        lines.append(rng.choice(["review", "Review", "- review", "**review**"]) + rng.choice([": ", " : ", " "]) +
                     f"pass abc tier=2 important{rng.choice(['=', ' = ', '= '])}{rng.randint(0, 3)}")
    for _ in range(rng.randint(0, 2)):
        lines.insert(rng.randint(0, len(lines)), rng.choice(decoys))
    return "\n".join(lines)


def test_parse_report_matches_reference_on_random_reports():
    mod = load()
    rng = random.Random(20261209)
    for n in range(3000):
        kind = rng.choice(["verifier", "adversary"])
        r = random_report(rng, kind)
        assert mod.parse_report(r, kind) == simple_parse(r, kind), (n, r)


@pytest.mark.parametrize(
    "rep,kind,want",
    [
        ("1. **Verdict:** fail. x\n2. **Count:** `Important 2 · Nit 1 · Pre-existing 0`", "verifier", ("fail", [2])),
        ("Verdict: held\nCount: Important 0 · Nit 0 · Pre-existing 0 · Out of scope 2", "adversary", ("held", [0])),
        ("Verdict: pass\nImportant 2 (N7 words, N8 count) · Nit 3 (R1, R4) · Pre-existing 0", "verifier", ("pass", [2])),
        ("check: fail\nno count here", "verifier", ("fail", [])),
        ("**Pass, with one gap.** Items hold.", "verifier", ("pass", [])),
        ("A summary with no outcome word.", "verifier", (None, [])),
        ("Fine overall.\n- all judge verdicts: fail on two", "verifier", (None, [])),
        ("## Verdict\n\n**Fail.** One break.", "verifier", ("fail", [])),
        ("2. Verdict - unverified (no browser)", "verifier", ("unverified", [])),
        # Count spellings seen in real reports.
        ("Count: Important 1 · Nit 4", "verifier", (None, [1])),
        ("Count: `Important 2 · Nit 3`", "verifier", (None, [2])),
        ("Count: Important 1 (merge test changes only)", "verifier", (None, [1])),
        ("Count: Important 1.", "verifier", (None, [1])),
        ("Count: Important 0 new · Nit 1. Open from before: Important 2", "verifier", (None, [0])),
        ("Count: a: Important 0 · Nit 0 · Pre-existing 1. b: Important 1 · Nit 1 · Pre-existing 0", "verifier", (None, [0, 1])),
        ("Count: Important 0 · Nit 1, Important 2 open, Nit 3 old", "verifier", (None, [0, 2])),
        ("Verdict: pass\nreview: pass abc123 tier=1 important=0", "verifier", ("pass", [0])),
        ("review: fail abc tier=2 important=2\nCount: Important 1 · Nit 0", "verifier", ("fail", [1])),
        ("I found 3 Important behaviour gaps.\nImportant 2 remain open.", "verifier", (None, [])),
        ("reviewer: pass important=1", "verifier", (None, [])),
        ("Verdict: held. The fix closes Important 1 and Nit 1.\nCount: Important 0 · Nit 0", "adversary", ("held", [0])),
        ("diff-tab: Important 1 · Nit 2", "verifier", (None, [1])),
        ("Important 2 (N7 words, N8 count) | Nit 3", "verifier", (None, [2])),
        # A declared Count line: the label at the start, a colon, then "Important N".
        ("**Count (new findings only):** Important 1 · Nit 2", "verifier", (None, [1])),
        ("## Count: Important 3", "verifier", (None, [3])),
        ("2) Count: Important 4", "verifier", (None, [4])),
        ("Count: branch a: Important 0 · Nit 0", "verifier", (None, [0])),
        ("Count label, no colon, Important 1", "verifier", (None, [])),
        ("Count" + " x" * 50 + ": Important 1", "verifier", (None, [])),
        # A report quotes Count lines: in prose, in double quotes, in a code block.
        ('**Count:** Important 0 · Nit 5\n  - Count label, prose such as "closes Important 1 and Nit 1".', "verifier", (None, [0])),
        ("**Count:** Important 0 · Nit 5\n- Its line was `Important 2 · Nit 0` before.", "verifier", (None, [0])),
        ("**Count:** Important 0 · Nit 5\n- Count: Important 2 · Nit 0", "verifier", (None, [0])),
        ("**Count:** Important 0 · Nit 5\n> **Count:** Important 2 · Nit 0", "verifier", (None, [0])),
        ("Verdict: pass\n```\n+**Count:** Important 2 · Nit 0\n```\n**Count:** Important 0 · Nit 1", "verifier", ("pass", [0])),
        ("```\nCount: Important 2 · Nit 0\n```", "verifier", (None, [])),
        ('The line "Count: Important 2 · Nit 0" is read wrong.', "verifier", (None, [])),
        ("Count: Important 1 · Nit 0\n```\nan open block that never closes", "verifier", (None, [1])),
        ("```\nan open block that never closes\nCount: Important 1 · Nit 0", "verifier", (None, [1])),
        # With no declared line, a line with "Important N" and "Nit N" counts, in a bullet too.
        ("- Count: Important 2 · Nit 0", "verifier", (None, [2])),
        ("Verdict: pass. Count: Important 0 · Nit 1", "verifier", ("pass", [0])),
        # A review line counts inside a code block: that is where it is written.
        ("```\nreview: pass abc tier=1 important=0\n```", "verifier", ("pass", [0])),
        # Two declared lines are two branches.
        ("**Count (a1b2):** Important 0 · Nit 1\n**Count (c3d4):** Important 2 · Nit 0", "verifier", (None, [0, 2])),
        # A line is read up to 2,000 characters.
        ("x" * 2500 + " Important 1 · Nit 0", "verifier", (None, [])),
        # Adversary verdict spellings.
        ("adversary: held abc123\nCount: Important 0 · Nit 0", "adversary", ("held", [0])),
        ("adversary: broke Important 1 · Nit 1", "adversary", ("broken", [1])),
        ("Verdict: broke on one input", "adversary", ("broken", [])),
        ("Verdict: not held", "adversary", ("broken", [])),
        ("Verdict: broken, but only by one Nit\nCount: Important 0 · Nit 1", "adversary", ("broken", [0])),
        ("Verdict: the change mostly holds.", "verifier", ("other", [])),
    ],
)
def test_parse_report_examples(rep, kind, want):
    assert load().parse_report(rep, kind) == want
