#!/usr/bin/env python3
"""Count how the verifier and adversary reviews went, from Claude Code transcripts.

For one period, or two side by side, and for each tier (0, 1, assumed 1, 2),
it prints: first passes, passes, first passes with at least one Important
finding, unverified or inconclusive verdicts, reports with no Count line,
re-checks and failed re-checks, the mean number of re-checks after a first
pass with an Important finding, and the tokens of the review agents. It also
prints the tokens and the number of sessions of everything in scope.

It reads the transcripts and writes nothing. It prints counts only: never a
brief, a report or other transcript text. --list prints one line per run with
its date and agent id.

The data it reads:

- A session is <root>/<project>/<session>.jsonl. A subagent is
  <root>/<project>/<session>/subagents/agent-<id>.jsonl, with
  agent-<id>.meta.json beside it (agentType, toolUseId).
- A review run starts with an Agent tool_use whose input.subagent_type is
  "verifier" or "adversary". Its tool_result line links it to the agent
  through toolUseResult.agentId; the meta file links it through toolUseId.
- A run has rounds. The brief starts the first round, and each message of
  the lead ("The coordinator sent a message ...") starts the next one. Other
  user lines (a notice of the harness, an image) start no round.
- A run's reports are its SubagentHandback calls. A round with none can
  still hold a report, as plain text (older runs, and a hand-back that the
  harness refused): the round's last assistant text that has a verdict or a
  count. Such a round, when it ran no tool and follows a round with a
  report, sends that report again and adds none. A run with no report at
  all takes its last assistant text.
- The first report is the first pass. Each later report is a re-check. A
  re-check fails when its Important count is above 0; an adversary re-check
  with no count also fails when its verdict is broken.
- A report has a Verdict line (verifier: pass, fail, unverified; adversary:
  broken, held, inconclusive, where "broke" and "not held" are broken) and,
  from 2026-11-10, a Count line "Important N · Nit N · Pre-existing N".
- A report or a brief also quotes such lines, so a line declares something
  only outside a code fence, and only with its text outside double quotes.
  A line is read up to 2,000 characters.
- A declared Count line starts with the label "Count" (after a list number
  or markup, not after a bullet), has a colon after the label, and then
  "Important N". Its count is that N. When a report has a declared Count
  line, only declared lines count. With none, a line that has "Important N"
  and then "Nit N" behind a list separator is a Count line. With none of
  those either, "important=N" on a line that starts with "review:" is the
  count. A report with no count goes in the "no count" row and has no
  Important number. A report with two Count lines (two branches) has an
  Important finding when either is above 0.
- The tier comes from the brief: the first "Tier: N" with a colon, else the
  first "tier N" mention. "Tier: 0 | 1 | 2" names more than one tier, so it
  is a template and not a tier. When the brief names no tier and names a
  file, the first Read of such a file is read as the brief (a brief can be a
  pointer to a file). No tier anywhere is tier 1 for a verifier, shown as
  "assumed 1", and tier 2 for an adversary (the review rules send only tier
  2 work to the adversary).
- A verifier brief whose first sentence asks to refute or confirm a list is a
  refute job. Refute jobs are counted apart, not in the first-pass rows.
- Resumed sessions repeat lines, and older transcripts write one line for
  each block of a message, with the output tokens so far. Each tool_use id
  and each assistant message id counts once, and a message's tokens are the
  largest value that any of its lines gives. Tokens come from
  type == "assistant" lines only. Tokens: new input = input_tokens +
  cache_creation_input_tokens; cache read; output.
- Dates are the UTC date of the line's timestamp. A run belongs to the period
  of its Agent call. A session belongs to a period when it has an assistant
  line dated in it.

Exit status: 0 with a result; 2 when the root does not exist or a date
cannot be used. A line that is not a JSON object, or that has content of a
shape the script does not know, is skipped and counted.

Run: python3 -I evals/review_stats.py --from 2026-11-10 --to 2026-12-08 --job verifier
"""
import argparse
import datetime as dt
import fnmatch
import json
import os
import re
import itertools
import sys
from dataclasses import dataclass, field

KINDS = ("verifier", "adversary")
VERDICT_WORDS = {
    "verifier": ("pass", "fail", "unverified"),
    "adversary": ("broken", "held", "inconclusive"),
}
# Each kind's verdict spellings, longest first, as regex -> verdict.
VERDICT_SPELLINGS = {
    "verifier": [("pass", "pass"), ("fail", "fail"), ("unverified", "unverified")],
    "adversary": [
        (r"not[^\w\n]+held", "broken"),
        ("broken", "broken"),
        ("broke", "broken"),
        ("held", "held"),
        ("inconclusive", "inconclusive"),
    ],
}
PASS_WORDS = {"pass", "held"}
UNSURE_WORDS = {"unverified", "inconclusive"}

# No repeat in these patterns is without a bound next to another repeat of the
# same characters, and a line is cut at LINE_CAP, so that no text makes a
# search slow.
LINE_CAP = 2000
FENCE = re.compile(r"^[ \t]*(?:```|~~~)")
QUOTED = re.compile(r'"[^"\n]*"')
COUNT_IMPORTANT = re.compile(r"\bImportant\b[^\w\n]{0,20}(\d+)\b", re.I)
# The label "Count" at the start of a line, after markup or a list number
# (a bullet is prose), with a colon after it: "**Count (new findings):**".
COUNT_LABEL = re.compile(r"^[*_#`\s]*(?:\d+[.)][*_#`\s]*)?count\b[^:\n]{0,80}:", re.I)
# "Nit N" after a list separator; "closes Important 1 and Nit 1" is prose.
COUNT_NIT = re.compile(r"[·|,;][^\w\n]{0,20}\bNit\b[^\w\n]{0,20}\d+\b", re.I)
REVIEW_LINE = re.compile(r"^[^\w\n]*review\b\s*:", re.I)
REVIEW_IMPORTANT = re.compile(r"\bimportant\b\s*=\s*(\d+)\b", re.I)
# "tier N", but not "Tier: 0 | 1 | 2", "tier 1 or 2" or "tier 1/2": a template
# or a choice names more than one tier. A comma does not: "Tier: 2, 3 files".
TIER = re.compile(
    r"\btier\b([\s:=*_-]{0,12})([0-3])\b(?!(?:[*_\s]{0,6}(?:\||or\b)[*_\s]{0,6}|/)[0-3]\b)", re.I
)
TIER_COLON = re.compile(r"[*_\s]*:[*_\s]*")
REFUTE = re.compile(r"^[^\w\n]*(?:goal\b[^\w\n]*)?(?:refute\b|confirm or (?:refute|correct)\b)|\brefuter\b", re.I)
SENTENCE_END = re.compile(r"[.!?](?:\s|$)|\n")
READ_LINE_NO = re.compile(r"^[ \t]*\d+\t", re.M)
COORDINATOR = "The coordinator sent a message"
SAFE_ID = re.compile(r"[^A-Za-z0-9_.-]")

TIER_KEYS = ("0", "1", "assumed 1", "2", "all")
TIER_TITLES = [("0", "tier 0"), ("1", "tier 1"), ("assumed 1", "assumed 1"), ("2", "tier 2"), ("all", "all tiers")]
TIER_ROWS = [
    ("first_passes", "first passes"),
    ("pass", "pass (verifier) or held (adversary)"),
    ("with_important", "with Important"),
    ("important_0", "Important 0"),
    ("unverified_or_inconclusive", "unverified or inconclusive"),
    ("no_count", "no count"),
    ("no_report", "runs with no report"),
    ("rechecks", "re-checks"),
    ("rechecks_failed", "re-checks failed"),
    ("mean_rechecks_per_important_first_pass", "mean re-checks per first pass with Important"),
    ("tokens_new_input", "review tokens, new input"),
    ("tokens_cache_read", "review tokens, cache read"),
    ("tokens_output", "review tokens, output"),
]
PERIOD_ROWS = [("calls", "Agent calls"), ("refute_jobs", "refute jobs")]
ALL_DATES_ROWS = [
    ("calls_all_dates", "Agent calls"),
    ("calls_up_to_end", "Agent calls up to --to"),
    ("refute_all_dates", "refute jobs"),
    ("refute_up_to_end", "refute jobs up to --to"),
]
TOTAL_ROWS = [
    ("sessions", "sessions"),
    ("tokens_new_input", "tokens, new input"),
    ("tokens_cache_read", "tokens, cache read"),
    ("tokens_output", "tokens, output"),
]


# --------------------------------------------------------------- text rules


def _word(kind):
    return "(" + "|".join(rx for rx, _ in VERDICT_SPELLINGS[kind]) + r")\b"


def _verdict(kind, spelled):
    for rx, v in VERDICT_SPELLINGS[kind]:
        if re.fullmatch(rx, spelled, re.I):
            return v
    raise ValueError(spelled)


def cut_lines(text):
    """The lines of text, each cut at LINE_CAP."""
    return [ln[:LINE_CAP] for ln in text.splitlines()]


def plain_lines(lines):
    """The lines that can declare something: outside code fences, without text in double quotes.

    A fence line opens a block and the next one closes it. A last fence that
    nothing closes opens no block, so it cannot hide the rest of the text.
    """
    fences = [i for i, ln in enumerate(lines) if FENCE.match(ln)]
    hidden = set()
    for a, b in zip(fences[::2], fences[1::2]):  # zip leaves out a last fence with no pair
        hidden.update(range(a, b + 1))
    return [QUOTED.sub('""', ln) for i, ln in enumerate(lines) if i not in hidden]


def _line_counts(ln, start):
    """The Important counts of one Count line, read from start: the first
    "Important N", and each later one that "Nit N" follows before the next
    (two branches in one line)."""
    ms = list(COUNT_IMPORTANT.finditer(ln, start))
    out = [int(ms[0].group(1))]
    for a, m in enumerate(ms[1:], 1):
        stop = ms[a + 1].start() if a + 1 < len(ms) else len(ln)
        if COUNT_NIT.search(ln, m.end(), stop):
            out.append(int(m.group(1)))
    return out


def report_counts(lines):
    """The Important counts of a report; [] when it has none. lines: cut_lines of the report.

    The strongest form in the report wins:
    1. Declared Count lines: the label "Count" at the start (after markup or
       a list number), a colon, then "Important N".
    2. Lines with "Important N" and then "Nit N" behind a list separator
       (· | , ;), so that "closes Important 1 and Nit 1" stays prose.
    3. "important=N" on lines that start with "review:".
    Forms 1 and 2 are read outside code fences and double quotes (a report
    quotes such lines); form 3 is read on every line, because a review line is
    often inside a fence. "Pre-existing" is optional.
    """
    declared, loose = [], []
    for ln in plain_lines(lines):
        label = COUNT_LABEL.match(ln)
        if label:
            if COUNT_IMPORTANT.search(ln, label.end()):
                declared += _line_counts(ln, label.end())
            continue
        first = COUNT_IMPORTANT.search(ln)
        if first and COUNT_NIT.search(ln, first.end()):
            loose += _line_counts(ln, 0)
    if declared or loose:
        return declared or loose
    counts = []
    for ln in lines:
        if REVIEW_LINE.match(ln):
            m = REVIEW_IMPORTANT.search(ln)
            if m:
                counts.append(int(m.group(1)))
    return counts


def failed(report_, kind):
    """A report fails when an Important count is above 0; an adversary report
    with no count also fails when its verdict is broken."""
    verdict, counts = report_
    if counts:
        return any(c > 0 for c in counts)
    return kind == "adversary" and verdict == "broken"


def parse_report(text, kind):
    """Return (verdict, important counts) of one report.

    verdict: a word of VERDICT_WORDS[kind] in lower case (an adversary's
    "broke" and "not held" are broken); None when there is
    no verdict. A Verdict line starts with "Verdict" (after markup or a list
    number); its word is the first verdict word after it on the line, or the
    first word of the next non-empty line; else "other". With no Verdict
    line: a "review: <word>", "check: <word>" or "adversary: <word>" line,
    else the report's first word.
    important counts: see report_counts; [] when none.
    """
    words = _word(kind)
    in_line = re.compile(r"\b" + words, re.I)
    label = re.compile(r"^[^\w\n]*(?:\d+\b[^\w\n]*)?verdict\b", re.I)
    at_start = re.compile(r"^[^\w\n]*" + words, re.I)
    labelled = re.compile(r"^[^\w\n]{0,20}(?:review|check|adversary)\b[^\w\n]{0,20}" + words, re.I)
    lines = cut_lines(text)

    verdict = None
    for i, ln in enumerate(lines):
        m = label.match(ln)
        if not m:
            continue
        w = in_line.search(ln[m.end():])
        if w:
            verdict = _verdict(kind, w.group(1))
        else:
            nxt = next((x for x in lines[i + 1:] if x.strip()), "")
            w = at_start.match(nxt)
            verdict = _verdict(kind, w.group(1)) if w else "other"
        break
    if verdict is None:
        for ln in lines:
            w = labelled.match(ln)
            if w:
                verdict = _verdict(kind, w.group(1))
                break
    if verdict is None:
        first = next((x for x in lines if x.strip()), "")
        w = at_start.match(first)
        if w:
            verdict = _verdict(kind, w.group(1))

    return verdict, report_counts(lines)


def find_tier(text):
    """The tier a brief declares: the first "Tier: N", else the first "tier N"; None when none.

    Read outside code fences and double quotes. A statement that names more
    than one tier ("Tier: 0 | 1 | 2", "tier 1 or 2", "tier 1/2") is a
    template or a choice, and names no tier.
    """
    mention = None
    for ln in plain_lines(cut_lines(text)):
        for m in TIER.finditer(ln):
            if TIER_COLON.fullmatch(m.group(1)):
                return int(m.group(2))
            if mention is None:
                mention = int(m.group(2))
    return mention


def is_refute(text):
    """True when the brief opens by asking to refute or confirm a list.

    The first sentence starts with "Refute", "Confirm or refute", "Confirm or
    correct" (after an optional "Goal:"), or names the agent a refuter. A
    review brief that also asks to check one finding later in the sentence is
    a review, not a refute job.
    """
    s = text.lstrip()[:300]
    end = SENTENCE_END.search(s)
    first = s[: end.start()] if end else s
    return bool(REFUTE.search(first))


# ------------------------------------------------------------------- scan


@dataclass
class Run:
    call_id: str
    kind: str
    date: str
    prompt: str
    agent_id: str = None
    agent_path: str = None
    job: str = ""
    tier: object = None  # 0, 1, 2, or None for assumed
    reports: list = field(default_factory=list)  # [(verdict, [important counts])]
    tokens: tuple = (0, 0, 0)
    first_read: str = ""  # the result of the agent's first Read of a file the brief names

    @property
    def tier_key(self):
        return "assumed 1" if self.tier is None else str(self.tier)


@dataclass
class Scan:
    runs: dict = field(default_factory=dict)  # call id -> Run
    skipped: int = 0
    # message key -> (date of its first line, new input, cache read, output)
    messages: dict = field(default_factory=dict)
    session_dates: dict = field(default_factory=dict)  # session path -> set of dates


def _date(ts):
    if isinstance(ts, str) and re.match(r"\d{4}-\d{2}-\d{2}", ts):
        return ts[:10]
    return None


def _usage(u):
    if not isinstance(u, dict):
        return (0, 0, 0)

    def n(k):
        v = u.get(k)
        return v if isinstance(v, int) and not isinstance(v, bool) and v > 0 else 0

    return (n("input_tokens") + n("cache_creation_input_tokens"), n("cache_read_input_tokens"), n("output_tokens"))


def _larger(a, b):
    """The larger value of each token kind: a message written over several
    lines repeats its input tokens and gives its output tokens so far."""
    return tuple(max(x, y) for x, y in zip(a, b))


def _json(raw):
    """The JSON object in raw, or None when raw is not one that can be read
    (not JSON, not an object, or nested too deep)."""
    try:
        obj = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    return obj if isinstance(obj, dict) else None


def _lines(path, scan):
    """Yield each JSON object of a .jsonl file; count lines that are not one."""
    try:
        f = open(path, "rb")
    except OSError:
        return
    with f:
        for raw in f:
            if not raw.strip():
                continue
            obj = _json(raw)
            if obj is None:
                scan.skipped += 1
            else:
                yield obj


def _key(msg, obj, unkeyed):
    """What makes an assistant message one message: its id, else the line's uuid, else nothing."""
    key = msg.get("id") or obj.get("uuid")
    return key if isinstance(key, str) else ("no id", next(unkeyed))


def _guarded(read, scan, *args):
    """Read one line. A line with content of a shape that the script does not
    know is skipped and counted: no transcript content ends the script."""
    try:
        read(*args)
    except Exception:
        scan.skipped += 1


def _blocks(obj):
    msg = obj.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    return content if isinstance(content, list) else []


def _text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(
            b["text"] for b in content if isinstance(b, dict) and b.get("type") == "text" and isinstance(b.get("text"), str)
        )
    return ""


def walk(root, projects):
    """The .jsonl files, the agent meta files and the session files under root, in the projects that match.

    A session file is a .jsonl file directly in a project folder.
    """
    jsonl, metas, sessions = [], [], set()
    for proj in sorted(os.listdir(root)):
        pdir = os.path.join(root, proj)
        if not os.path.isdir(pdir):
            continue
        if projects and not any(fnmatch.fnmatchcase(proj, g) for g in projects):
            continue
        for dirpath, dirnames, filenames in os.walk(pdir):
            dirnames.sort()
            for fn in sorted(filenames):
                p = os.path.join(dirpath, fn)
                if fn.endswith(".jsonl"):
                    jsonl.append(p)
                    if dirpath == pdir and not fn.startswith("agent-"):
                        sessions.add(p)
                elif fn.startswith("agent-") and fn.endswith(".meta.json"):
                    metas.append(p)
    return jsonl, metas, sessions


def scan(root, projects=()):
    s = Scan()
    jsonl, metas, sessions = walk(root, projects)
    agent_files = {}  # agent id -> path
    for p in jsonl:
        fn = os.path.basename(p)
        if fn.startswith("agent-"):
            agent_files.setdefault(fn[len("agent-"):-len(".jsonl")], p)
    by_meta = {}  # tool use id -> agent id
    for p in metas:
        try:
            with open(p, "rb") as f:
                meta = _json(f.read())
        except OSError:
            continue
        if meta is not None and isinstance(meta.get("toolUseId"), str):
            by_meta[meta["toolUseId"]] = os.path.basename(p)[len("agent-"):-len(".meta.json")]

    by_result = {}  # tool use id -> agent id
    unkeyed = itertools.count()

    def lead_line(p, obj):
        kind = obj.get("type")
        if kind == "assistant":
            msg = obj.get("message") if isinstance(obj.get("message"), dict) else {}
            day = _date(obj.get("timestamp"))
            key = _key(msg, obj, unkeyed)
            seen = s.messages.get(key)
            use = _usage(msg.get("usage"))
            s.messages[key] = (seen[0] or day,) + _larger(seen[1:], use) if seen else (day,) + use
            if p in sessions and day:
                s.session_dates.setdefault(p, set()).add(day)
            for b in _blocks(obj):
                if not isinstance(b, dict) or b.get("type") != "tool_use":
                    continue
                inp = b.get("input")
                if not isinstance(inp, dict) or inp.get("subagent_type") not in KINDS:
                    continue
                cid = b.get("id")
                if not isinstance(cid, str):
                    continue
                run = s.runs.get(cid)
                if run is None or (day and (run.date is None or day < run.date)):
                    prompt = inp.get("prompt") if isinstance(inp.get("prompt"), str) else ""
                    s.runs[cid] = Run(call_id=cid, kind=inp["subagent_type"], date=day, prompt=prompt)
        elif kind == "user":
            tur = obj.get("toolUseResult")
            if isinstance(tur, dict) and isinstance(tur.get("agentId"), str):
                for b in _blocks(obj):
                    if isinstance(b, dict) and b.get("type") == "tool_result" and isinstance(b.get("tool_use_id"), str):
                        by_result.setdefault(b["tool_use_id"], tur["agentId"])

    for p in jsonl:
        for obj in _lines(p, s):
            _guarded(lead_line, s, p, obj)

    for cid, run in s.runs.items():
        run.agent_id = by_meta.get(cid) or by_result.get(cid)
        run.agent_path = agent_files.get(run.agent_id) if run.agent_id else None
        read_agent(run, s)
        classify(run)
    return s


@dataclass
class Round:
    handbacks: list = field(default_factory=list)  # parsed reports
    texts: list = field(default_factory=list)  # assistant texts
    tools: int = 0  # tool calls other than SubagentHandback


def round_reports(rounds, kind):
    """The reports of a run, in order, from its rounds.

    Each hand-back is a report. A round with none can hold a report as plain
    text: its last text with a verdict or a count. Such a round, when it is
    not the first, ran no tool and follows a round with a report, sends that
    report again and adds none. A run with no report at all takes its last
    text (an older report with no verdict word).
    """
    reports = []
    before = False  # the round before this one gave a report
    for n, rnd in enumerate(rounds):
        if rnd.handbacks:
            reports += rnd.handbacks
            before = True
            continue
        said = [r for r in (parse_report(t, kind) for t in rnd.texts) if r[0] is not None or r[1]]
        again = n > 0 and rnd.tools == 0 and before
        if said and not again:
            reports.append(said[-1])
        before = bool(said)
    if not reports:
        texts = [t for rnd in rounds for t in rnd.texts]
        if texts:
            reports.append(parse_report(texts[-1], kind))
    return reports


def read_agent(run, s):
    """Fill run.reports and run.tokens from the agent's transcript, and keep
    the result of its first Read of a file that the brief names."""
    if not run.agent_path:
        return
    seen_tools, seen_texts = set(), set()
    usage = {}  # message key -> tokens
    rounds = [Round()]
    state = {"first_read_id": None, "started": False}
    unkeyed = itertools.count()

    def user_line(obj):
        content = obj["message"].get("content") if isinstance(obj.get("message"), dict) else None
        blocks = content if isinstance(content, list) else []
        if state["first_read_id"] and not run.first_read:
            for b in blocks:
                if isinstance(b, dict) and b.get("type") == "tool_result" and b.get("tool_use_id") == state["first_read_id"]:
                    run.first_read = _text_of(b.get("content")) or ""
        if any(isinstance(b, dict) and b.get("type") == "tool_result" for b in blocks):
            return
        # The brief starts the first round; a message of the lead starts
        # the next. A notice of the harness starts none.
        if _text_of(content).lstrip().startswith(COORDINATOR) and state["started"]:
            rounds.append(Round())
        state["started"] = True

    def assistant_line(obj):
        msg = obj.get("message") if isinstance(obj.get("message"), dict) else {}
        key = _key(msg, obj, unkeyed)
        usage[key] = _larger(usage.get(key, (0, 0, 0)), _usage(msg.get("usage")))
        for b in _blocks(obj):
            if not isinstance(b, dict):
                continue
            if b.get("type") == "tool_use":
                tid = b.get("id")
                if isinstance(tid, str):
                    if tid in seen_tools:
                        continue
                    seen_tools.add(tid)
                inp = b.get("input") if isinstance(b.get("input"), dict) else {}
                if b.get("name") == "SubagentHandback":
                    m = inp.get("message")
                    rounds[-1].handbacks.append(parse_report(m if isinstance(m, str) else "", run.kind))
                    continue
                rounds[-1].tools += 1
                path = inp.get("file_path")
                named = isinstance(path, str) and path and path in run.prompt
                if b.get("name") == "Read" and state["first_read_id"] is None and named and isinstance(tid, str):
                    state["first_read_id"] = tid
            elif b.get("type") == "text" and isinstance(b.get("text"), str) and b["text"].strip():
                if (key, b["text"]) not in seen_texts:
                    seen_texts.add((key, b["text"]))
                    rounds[-1].texts.append(b["text"])

    def agent_line(obj):
        kind = obj.get("type")
        if kind == "user":
            user_line(obj)
        elif kind == "assistant":
            assistant_line(obj)

    # Nothing reads a line's content outside the guard, the choice of the
    # reader included.
    for obj in _lines(run.agent_path, Scan()):
        _guarded(agent_line, s, obj)
    run.reports = round_reports(rounds, run.kind)
    run.tokens = tuple(sum(v[i] for v in usage.values()) for i in range(3))


def classify(run):
    brief = run.prompt
    tier = find_tier(brief)
    if tier is None and run.first_read:
        brief = READ_LINE_NO.sub("", run.first_read)
        tier = find_tier(brief)
    if tier is None and run.kind == "adversary":
        tier = 2  # the review rules send only tier 2 work to the adversary
    run.tier = tier
    if run.kind == "adversary":
        run.job = "adversary"
    else:
        run.job = "refute" if is_refute(run.prompt) or (brief is not run.prompt and is_refute(brief)) else "verify"


# ------------------------------------------------------------------ stats


def empty_tier():
    return {k: 0 for k, _ in TIER_ROWS}


def in_period(day, period):
    lo, hi = period
    return day is not None and (lo is None or day >= lo) and (hi is None or day <= hi)


def tier_stats(runs):
    t = empty_tier()
    imp_first = 0
    imp_first_rechecks = 0
    for r in runs:
        for i, v in enumerate(r.tokens):
            t[("tokens_new_input", "tokens_cache_read", "tokens_output")[i]] += v
        if not r.reports:
            t["no_report"] += 1
            continue
        verdict, counts = r.reports[0]
        t["first_passes"] += 1
        t["pass"] += verdict in PASS_WORDS
        t["unverified_or_inconclusive"] += verdict in UNSURE_WORDS
        if not counts:
            t["no_count"] += 1
        elif any(c > 0 for c in counts):
            t["with_important"] += 1
            imp_first += 1
            imp_first_rechecks += len(r.reports) - 1
        else:
            t["important_0"] += 1
        for rc in r.reports[1:]:
            t["rechecks"] += 1
            t["rechecks_failed"] += failed(rc, r.kind)
    t["mean_rechecks_per_important_first_pass"] = (
        round(imp_first_rechecks / imp_first, 2) if imp_first else None
    )
    return t


def stats(s, periods, jobs):
    out = {}
    end = periods[-1][1]
    for kind in jobs:
        runs = [r for r in s.runs.values() if r.kind == kind]
        j = {
            "calls_all_dates": len(runs),
            "calls_up_to_end": sum(1 for r in runs if end is None or (r.date is not None and r.date <= end)),
            "refute_all_dates": sum(1 for r in runs if r.job == "refute"),
            "refute_up_to_end": sum(
                1 for r in runs if r.job == "refute" and (end is None or (r.date is not None and r.date <= end))
            ),
            "periods": [],
        }
        for per in periods:
            pr = [r for r in runs if in_period(r.date, per)]
            first = [r for r in pr if r.job != "refute"]
            tiers = {k: tier_stats([r for r in first if r.tier_key == k]) for k in TIER_KEYS if k != "all"}
            tiers["all"] = tier_stats(first)
            j["periods"].append({"calls": len(pr), "refute_jobs": sum(1 for r in pr if r.job == "refute"), "tiers": tiers})
        out[kind] = j
    return out


def totals(s, periods):
    res = []
    for per in periods:
        tok = [0, 0, 0]
        for day, *u in s.messages.values():
            if in_period(day, per):
                for i in range(3):
                    tok[i] += u[i]
        sessions = sum(1 for days in s.session_dates.values() if any(in_period(d, per) for d in days))
        res.append({"sessions": sessions, "tokens_new_input": tok[0], "tokens_cache_read": tok[1], "tokens_output": tok[2]})
    return res


# ----------------------------------------------------------------- output


def period_name(lo, hi):
    return f"{lo or 'start'} to {hi or 'end'}"


def fmt(v):
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:.2f}"
    return str(v)


def render(data):
    width = 46
    col = max(26, max(len(p["name"]) for p in data["periods"]) + 2)

    def row(label, values):
        return label.ljust(width) + "".join(fmt(v).rjust(col) for v in values)

    out = [
        "review stats",
        f"root           {data['root']}",
        f"projects       {', '.join(data['projects']) or 'all'}",
        f"skipped lines  {data['skipped_lines']}",
        "",
    ]
    head = " " * width + "".join(p["name"].rjust(col) for p in data["periods"])
    for kind, j in data["jobs"].items():
        out.append(f"== {kind}")
        out.append("-- all dates")
        for key, label in ALL_DATES_ROWS:
            out.append(row(label, [j[key]]))
        out.append("")
        out.append(head)
        out.append("-- runs")
        for key, label in PERIOD_ROWS:
            out.append(row(label, [p[key] for p in j["periods"]]))
        for tk, title in TIER_TITLES:
            out.append(f"-- {title}")
            for key, label in TIER_ROWS:
                out.append(row(label, [p["tiers"][tk][key] for p in j["periods"]]))
        out.append("")
    out.append("== totals")
    out.append(head)
    out.append("-- all sessions and subagents")
    for key, label in TOTAL_ROWS:
        out.append(row(label, [t[key] for t in data["totals"]]))
    return "\n".join(out) + "\n"


def render_list(s, periods, jobs):
    rows = []
    for r in s.runs.values():
        if r.kind not in jobs or not any(in_period(r.date, p) for p in periods):
            continue
        verdict, counts = r.reports[0] if r.reports else (None, [])
        imp = sum(counts) if counts else "-"
        tier = "assumed1" if r.tier is None else str(r.tier)
        # An agent id is transcript content: print only the characters an id has.
        agent = SAFE_ID.sub("?", r.agent_id)[:80] if r.agent_id else "-"
        rows.append((r.date or "-", agent, r.job, f"tier={tier}", f"verdict={verdict or '-'}", f"important={imp}"))
    rows.sort()
    return "".join("  ".join(x) + "\n" for x in rows)


# ------------------------------------------------------------------- main


def _day(text):
    try:
        return dt.date.fromisoformat(text).isoformat() if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text) else None
    except ValueError:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser(description="Count verifier and adversary review outcomes from Claude Code transcripts.")
    ap.add_argument("--root", default=os.path.expanduser("~/.claude/projects"))
    ap.add_argument("--project", action="append", default=[], metavar="GLOB", help="project folder name glob (repeatable)")
    ap.add_argument("--from", dest="start", metavar="DATE", help="first UTC date, YYYY-MM-DD")
    ap.add_argument("--to", dest="end", metavar="DATE", help="last UTC date, YYYY-MM-DD")
    ap.add_argument("--split", metavar="DATE", help="two periods: before DATE, and from DATE")
    ap.add_argument("--job", choices=("verifier", "adversary", "all"), default="all")
    ap.add_argument("--json", action="store_true", help="the same numbers as one JSON object")
    ap.add_argument("--list", action="store_true", help="one line per run: date, agent id, job, tier, verdict, Important")
    a = ap.parse_args(argv)

    dates = {}
    for name in ("start", "end", "split"):
        v = getattr(a, name)
        if v is not None:
            dates[name] = _day(v)
            if dates[name] is None:
                print(f"review_stats: not a date (YYYY-MM-DD): {v}", file=sys.stderr)
                return 2
    lo, hi, split = dates.get("start"), dates.get("end"), dates.get("split")
    if lo and hi and lo > hi:
        print("review_stats: --from is after --to", file=sys.stderr)
        return 2
    if not os.path.isdir(a.root):
        print(f"review_stats: no such folder: {a.root}", file=sys.stderr)
        return 2
    if split:
        if (lo and split <= lo) or (hi and split > hi):
            print("review_stats: --split must be after --from and not after --to", file=sys.stderr)
            return 2
        try:
            before = (dt.date.fromisoformat(split) - dt.timedelta(days=1)).isoformat()
        except OverflowError:
            print(f"review_stats: no day before --split: {split}", file=sys.stderr)
            return 2
        periods = [(lo, before), (split, hi)]
    else:
        periods = [(lo, hi)]
    jobs = KINDS if a.job == "all" else (a.job,)

    s = scan(a.root, a.project)
    if a.list:
        sys.stdout.write(render_list(s, periods, jobs))
        return 0
    data = {
        "root": a.root,
        "projects": a.project,
        "skipped_lines": s.skipped,
        "periods": [{"name": period_name(*p), "from": p[0], "to": p[1]} for p in periods],
        "jobs": stats(s, periods, jobs),
        "totals": totals(s, periods),
    }
    if a.json:
        print(json.dumps(data, indent=2))
    else:
        sys.stdout.write(render(data))
    return 0


if __name__ == "__main__":
    sys.exit(main())
