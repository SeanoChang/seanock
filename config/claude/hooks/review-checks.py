#!/usr/bin/env python3
"""review-checks: run the floor guard and the comment check, and say in one line what ran.

Two readers need the same answer: the verifier, on a commit before it has a
pull request, and CI, on each pull request. Before this command each reader
had to run two scripts and read an exit code and a last line for each, and
the rules for that were prose in verifier.md. A pipe that hid an exit code, a
broken python that exits 1 like a run with hits, and a cut-off run were each
read as a result once. Here those rules are code, and the answer is one line.

Usage: review-checks.py [--repo <dir>] [--base <ref>] [--timeout <seconds>]

It runs floor-guard.py and comment-check.py, which sit beside this file, each
as its own process. It changes nothing.

Output: the lines that each check printed, then a line for each check that
did not run, then the result line. The result line is always the last line:

  review-checks: floor=<status> comments=<status> sha=<commit|unknown>

  clean    the check ran and found nothing: exit 0, and its output is its own
           `clean` line and nothing else
  hits     the check ran and listed hits: exit 1, at least one line, and its
           own `summary` line last
  not-run  everything else: another exit code, another last line, no output,
           a check that did not end in --timeout seconds, a check that could
           not start, or a HEAD that moved during the run
  no-base  comments only: no --base was given, and the comment check needs
           one. The floor guard then picks its own base.

Exit 0 when no status is not-run. Exit 2 when one is, and for a wrong
argument. A hit does not change the exit code: a reviewer judges each hit
against the goal of the change, and this command does not know the goal.

`sha` is the commit that HEAD named before and after the checks. The floor
guard also reads files that are not committed, so a result holds for that
commit only when the tree has no other changes.

Safety: the two checks read a repo that they do not trust, and they call git
in a way that runs no program from the repo's config. This command adds one
git call of its own, `rev-parse`, with the same settings. Each line a check
printed is passed on with its control characters replaced, so no output can
draw over the result line. A reader takes the last line only.

Tests: PYTHONDONTWRITEBYTECODE=1 python3 -m pytest config/claude/hooks/tests/test_review_checks.py -q -p no:cacheprovider
"""
import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUN_TIMEOUT = 600  # seconds for one check; --timeout sets it
GIT_TIMEOUT = 60
TEXT_MAX = 300

# name -> (script, its `clean` line, the start of its `summary` line)
CHECKS = {
    "floor": ("floor-guard.py", "floor-guard: clean", "floor-guard: summary "),
    "comments": ("comment-check.py", "comment-check: clean", "comment-check: summary "),
}

CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f  ]")
COMMIT = re.compile(r"[0-9a-f]{40}(?:[0-9a-f]{24})?")


def one_line(text):
    """`text` with no character that ends or redraws a line."""
    return CONTROL.sub("?", text)


def status(code, out, clean, summary):
    """What a check's exit code and output say: clean, hits or not-run.

    `out` is the bytes the check wrote to stdout. A result needs both signs,
    the exit code and the check's own last line, because each one alone has
    lied before: python exits 1 for a crash, and a line can be printed by a
    run that then fails."""
    try:
        text = out.decode("utf-8")
    except UnicodeDecodeError:
        return "not-run"
    if not text.endswith("\n"):
        return "not-run"
    lines = text[:-1].split("\n")
    if code == 0 and lines == [clean]:
        return "clean"
    if code == 1 and len(lines) >= 2 and lines[-1].startswith(summary) and lines[-1] != summary:
        return "hits"
    return "not-run"


def run_check(name, repo, base, timeout):
    """Run one check. Return its status and the lines to print for it."""
    script, clean, summary = CHECKS[name]
    argv = [sys.executable, "-I", str(HERE / script), "--repo", repo]
    if base is not None:
        argv += ["--base", base]
    try:
        proc = subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return "not-run", [f"review-checks: {name} not-run: no result in {timeout} s"]
    except OSError as e:
        return "not-run", [f"review-checks: {name} not-run: cannot start: {one_line(str(e))[:TEXT_MAX]}"]
    result = status(proc.returncode, proc.stdout, clean, summary)
    lines = [one_line(line) for line in proc.stdout.decode("utf-8", "replace").split("\n") if line]
    if result == "not-run":
        said = proc.stderr.decode("utf-8", "replace").strip().split("\n")[-1]
        why = f"exit {proc.returncode}" + (f": {one_line(said)[:TEXT_MAX]}" if said else "")
        lines.append(f"review-checks: {name} not-run: {why}")
    return result, lines


def head(repo):
    """The commit that HEAD names in `repo`, or None."""
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1", LC_ALL="C")
    cmd = ["git", "-c", "core.fsmonitor=", "-C", repo, "rev-parse", "--verify", "--quiet", "HEAD^{commit}"]
    try:
        proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, env=env, timeout=GIT_TIMEOUT)
    except (subprocess.TimeoutExpired, OSError):
        return None
    name = proc.stdout.decode("ascii", "replace").strip()
    if proc.returncode != 0 or proc.stderr.strip() or not COMMIT.fullmatch(name):
        return None
    return name


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the floor guard and the comment check.")
    parser.add_argument("--repo", default=".", help="repo directory (default: .)")
    parser.add_argument("--base", help="ref to compare against (default: the floor guard picks "
                        "one, and the comment check does not run)")
    parser.add_argument("--timeout", type=int, default=RUN_TIMEOUT, metavar="SECONDS",
                        help=f"give up on one check after this long (default: {RUN_TIMEOUT})")
    args = parser.parse_args(argv)
    if args.timeout <= 0:
        parser.error("--timeout must be above 0")

    lines = []
    before = head(args.repo)
    floor, said = run_check("floor", args.repo, args.base, args.timeout)
    lines += said
    if args.base is None:
        comments = "no-base"
    else:
        comments, said = run_check("comments", args.repo, args.base, args.timeout)
        lines += said
    after = head(args.repo)
    if before is None or after != before:
        # Without one commit to name, no result can be tied to a commit.
        why = "HEAD names no commit" if before is None or after is None else "HEAD moved during the run"
        lines.append(f"review-checks: floor not-run: {why}")
        floor = "not-run"
        if comments != "no-base":
            lines.append(f"review-checks: comments not-run: {why}")
            comments = "not-run"
    sha = before if before is not None and after == before else "unknown"
    lines.append(f"review-checks: floor={floor} comments={comments} sha={sha}")
    try:
        if sys.stdout is None:  # started with stdout closed (`>&-`)
            raise OSError("stdout is closed")
        sys.stdout.buffer.write(("\n".join(lines) + "\n").encode("utf-8"))
        sys.stdout.flush()
    except (OSError, ValueError) as e:  # a closed pipe: the result was not delivered
        print(f"review-checks: error: cannot write the result: {e}", file=sys.stderr)
        os._exit(2)  # skip the flush at exit, which would fail again and change the code
    return 2 if "not-run" in (floor, comments) else 0


if __name__ == "__main__":
    sys.exit(main())
