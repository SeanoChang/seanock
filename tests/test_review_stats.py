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
from review_stats_fixture import Tree, assistant, report, text, tool_use, usage, user  # noqa: E402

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
            if len(toks) > 1 and toks[0] in ("review", "check"):
                verdict = verdict_at(toks, 1)
                if verdict:
                    break
        if verdict is None:
            first = next((x for x in lines if x.strip()), "")
            toks = first_word(first)
            if toks:
                verdict = verdict_at(toks, 0)

    # A Count line: "important N", and either the line's first word is "count"
    # (after a list number) or "nit N" follows. The count is that first N.
    # A "nit N" counts only after a list separator: "and Nit 1" is prose.
    counts = []
    for ln in lines:
        toks = first_word(ln)
        sp = spans(ln)
        n = len(toks)

        def is_nit(j):
            return toks[j] == "nit" and toks[j + 1].isdigit() and any(
                c in "·|,;" for c in ln[sp[j - 1][1]:sp[j][0]])
        i = next((k for k in range(n - 1) if toks[k] == "important" and toks[k + 1].isdigit()), None)
        if i is None:
            continue
        label = toks[:1] == ["count"] or (toks[0].isdigit() and toks[1:2] == ["count"])
        nit = any(is_nit(j) for j in range(i + 2, n - 1))
        if label or nit:
            counts.append(int(toks[i + 1]))
            # A later "important N" on the line is another branch when "nit N"
            # follows it before the next "important N".
            starts = [k for k in range(i + 2, n - 1) if toks[k] == "important" and toks[k + 1].isdigit()]
            for a, k in enumerate(starts):
                stop = starts[a + 1] if a + 1 < len(starts) else n
                if any(is_nit(j) for j in range(k + 2, min(stop, n - 1))):
                    counts.append(int(toks[k + 1]))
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
              "reviewer: pass important=1", "1count Important 3", "The fix closes Important 1 and Nit 1."]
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
        prefix = rng.choice(["", "2. **Count:** ", "Count: ", "Branch b: ", "- "])
        tick = rng.choice(["", "`"])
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
        # Adversary verdict spellings.
        ("Verdict: broke on one input", "adversary", ("broken", [])),
        ("Verdict: not held", "adversary", ("broken", [])),
        ("Verdict: broken, but only by one Nit\nCount: Important 0 · Nit 1", "adversary", ("broken", [0])),
        ("Verdict: the change mostly holds.", "verifier", ("other", [])),
    ],
)
def test_parse_report_examples(rep, kind, want):
    assert load().parse_report(rep, kind) == want
