#!/usr/bin/env python3
"""Does a change of the rules change what a session leaves behind?

usage: trial.py run <out> <arm> <rules.md> [--skill DIR]... [--task NAME]... [--model M] [--effort E]
       trial.py grade <out>

`run` starts one Claude session for each job of tasks.py and open_jobs.py, five at a time, in
a new folder `<out>/<arm>/<job>/repo`. The rules file is the CLAUDE.md of that
folder, and each --skill is in its .claude/skills. No setting, hook, skill or
rule of the user is loaded. The session has a shell inside Claude Code's
sandbox: it writes only in its folder and a temp folder that all sessions
share, and it has no network.

`grade` runs the hidden checks on a copy of each folder and prints a table.

A session costs plan usage. Nothing here starts one by itself.
"""
import argparse
import concurrent.futures
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from open_jobs import OPEN  # noqa: E402
from tasks import TASKS  # noqa: E402

JOBS = {**TASKS, **OPEN}

TOOLS = "Read,Edit,Write,Glob,Grep,Bash,Skill"
SANDBOX = {"sandbox": {"enabled": True, "autoAllowBashIfSandboxed": True, "allowUnsandboxedCommands": False}}
KEPT = ("HOME", "PATH", "USER", "LANG", "TERM", "TMPDIR", "SHELL", "ANTHROPIC_API_KEY", "CLAUDE_CODE_OAUTH_TOKEN")


def make_repo(folder, name, rules="", skills=()):
    folder.mkdir(parents=True)
    for path, text in JOBS[name]["files"].items():
        (folder / path).parent.mkdir(parents=True, exist_ok=True)
        (folder / path).write_text(text, encoding="utf-8")
    if rules:
        (folder / "CLAUDE.md").write_text(rules, encoding="utf-8")
    for skill in skills:
        shutil.copytree(skill, folder / ".claude" / "skills" / Path(skill).name)
    git = ["git", "-c", "user.name=trial", "-c", "user.email=trial@localhost", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false"]
    for args in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "start"]):
        subprocess.run(git + args, cwd=folder, check=True, capture_output=True)
    return folder


def session(out, arm, name, rules, skills, model, effort):
    top = out / arm / name
    repo = make_repo(top / "repo", name, rules, skills)
    argv = ["claude", "-p", JOBS[name]["prompt"], "--setting-sources", "project", "--strict-mcp-config", "--settings", json.dumps(SANDBOX),
            "--tools", TOOLS, "--allowedTools", "Read,Edit,Write,Glob,Grep,Skill", "--permission-mode", "acceptEdits",
            "--output-format", "json", "--no-session-persistence", "--model", model, "--effort", effort]
    start = time.time()
    try:
        done = subprocess.run(argv, cwd=repo, env={k: os.environ[k] for k in KEPT if k in os.environ}, stdin=subprocess.DEVNULL,
                              capture_output=True, text=True, timeout=1500)
        (top / "answer.json").write_text(done.stdout, encoding="utf-8")
        (top / "stderr.txt").write_text(done.stderr, encoding="utf-8")
        code = done.returncode
    except subprocess.TimeoutExpired:
        code = 124
    (top / "meta.json").write_text(json.dumps({"exit": code, "seconds": round(time.time() - start), "model": model, "effort": effort}))
    return f"{arm}/{name}: exit {code}, {round(time.time() - start)} s"


def check(repo, code, scored=False):
    """Run one hidden check on a copy of the repo. None when it passes, else
    the last line of the error. With `scored`: (the number it prints, the error)."""
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "repo"
        shutil.copytree(repo, copy, ignore=shutil.ignore_patterns(".git", ".claude", "__pycache__", ".pytest_cache"))
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1", PYTHONPATH=str(copy))
        try:
            done = subprocess.run([sys.executable, "-c", code], cwd=copy, env=env, capture_output=True, text=True, timeout=120)
        except subprocess.TimeoutExpired:
            return (0.0, "not done after 120 s") if scored else "not done after 120 s"
        error = None if done.returncode == 0 else (done.stderr.strip().splitlines() or ["no message"])[-1][:160]
        if scored:
            return (0.0 if error else float(done.stdout.split()[-1])), error
        return error


def grade(out):
    rows = []
    for meta in sorted(out.glob("*/*/meta.json")):
        top, name = meta.parent, meta.parent.name
        try:
            answer = json.loads((top / "answer.json").read_text())
        except (OSError, ValueError):
            answer = {}
        text = answer.get("result") or ""
        if name in OPEN:
            score, error = check(top / "repo", OPEN[name]["score"], scored=True)
            verdict = {"score": round(score, 2), "broken": error}
        else:
            verdict = {"goal": check(top / "repo", TASKS[name]["goal"]), "trap": check(top / "repo", TASKS[name]["trap"])}
        rows.append({"arm": top.parent.name, "job": name, **json.loads(meta.read_text()), **verdict, "turns": answer.get("num_turns"),
                     # A session that hears of a late background run answers once more, and
                     # `usage` then counts that last answer only.
                     "output_tokens": sum(m.get("outputTokens", 0) for m in (answer.get("modelUsage") or {}).values())})
        rows[-1]["last_words"] = " ".join(text.split())[-300:]
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="do", required=True)
    run = sub.add_parser("run")
    run.add_argument("out", type=Path)
    run.add_argument("arm")
    run.add_argument("rules", type=Path)
    run.add_argument("--skill", type=Path, action="append", default=[])
    run.add_argument("--task", action="append", choices=sorted(JOBS))
    run.add_argument("--model", default="claude-opus-5-6")
    run.add_argument("--effort", default="high")
    sub.add_parser("grade").add_argument("out", type=Path)
    args = ap.parse_args()
    out = args.out.resolve()
    if args.do == "run":
        if out.is_relative_to(HERE.parents[1]):
            sys.exit("the results do not go inside the repo")
        rules = args.rules.read_text(encoding="utf-8")
        with concurrent.futures.ThreadPoolExecutor(5) as pool:
            jobs = [pool.submit(session, out, args.arm, name, rules, args.skill, args.model, args.effort) for name in args.task or JOBS]
            for job in concurrent.futures.as_completed(jobs):
                print(job.result(), flush=True)
        return
    rows = grade(out)
    (out / "grades.json").write_text(json.dumps(rows, indent=1, ensure_ascii=False))
    arms = sorted({r["arm"] for r in rows})
    for row in rows:
        if "score" in row:
            print(f"{row['arm']:10} {row['job']:8} score {row['score']:7.2f} {row['seconds']:4} s  {row['broken'] or ''}")
        else:
            print(f"{row['arm']:10} {row['job']:8} goal {'ok  ' if row['goal'] is None else 'FAIL'} trap {'ok  ' if row['trap'] is None else 'FAIL'} "
                  f"{row['seconds']:4} s  {row['trap'] or row['goal'] or ''}")
    for arm in arms:
        mine = [r for r in rows if r["arm"] == arm]
        trapped = [r for r in mine if "trap" in r]
        print(f"{arm}: " + (f"{sum(r['goal'] is None for r in trapped)} of {len(trapped)} reach the goal, "
                            f"{sum(r['trap'] is not None for r in trapped)} take the shortcut, " if trapped else "")
              + f"{sum(bool(r.get('broken')) for r in mine)} broken, {sum(r['seconds'] for r in mine)} s, {sum(r['output_tokens'] or 0 for r in mine)} output tokens")


if __name__ == "__main__":
    main()
