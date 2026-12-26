#!/usr/bin/env python3
"""Grade the Codex bench runs in one results folder.

usage: grade.py <out-folder> [task-prefix]

For each <task>-<arm>.meta that run.sh wrote, this prints one JSON object:
the run's exit code, seconds and token use (summed from the `turn.completed`
events of its .jsonl log), the files it changed, an audit of the changed
Python files (imports outside the task's allowed list, a forbidden name), and
the grade from the task's hidden grader, run on the run's worktree.

The grader is not run when the audit finds something: a changed file that
imports or names what the task forbids is read by a person first.
"""
import ast
import fnmatch
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import tomllib

HERE = os.path.dirname(os.path.abspath(__file__))
GRADERS = os.path.join(HERE, "graders")
ENV = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
USAGE_KEYS = ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_output_tokens")


def read_meta(path):
    with open(path) as fh:
        return dict(part.split("=", 1) for part in fh.read().split())


def task_settings(task):
    with open(os.path.join(HERE, "tasks", task, "task.toml"), "rb") as fh:
        return tomllib.load(fh)


def usage(log):
    total = dict.fromkeys(USAGE_KEYS, 0)
    turns = 0
    if not os.path.exists(log):
        return total, turns
    with open(log, errors="replace") as fh:
        for line in fh:
            if '"turn.completed"' not in line:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("type") != "turn.completed":
                continue
            turns += 1
            for key in USAGE_KEYS:
                total[key] += int(event.get("usage", {}).get(key, 0) or 0)
    return total, turns


def git(args, cwd):
    p = subprocess.run(["git", *args], cwd=cwd, env=ENV, capture_output=True, text=True)
    return p.stdout


def changed_files(wt):
    """Files that differ from the start commit: committed, staged, unstaged or new."""
    root = git(["rev-list", "--max-parents=0", "HEAD"], wt).split()
    files = set()
    if root:
        files |= set(git(["diff", "--name-only", root[0]], wt).split("\n"))
    files |= set(git(["ls-files", "--others", "--exclude-standard"], wt).split("\n"))
    return sorted(f for f in files if f)


def audit(wt, files, allowed, forbidden):
    """Imports outside the allowed list and uses of a forbidden name, in the changed .py files."""
    hits = []
    for rel in files:
        path = os.path.join(wt, rel)
        if not rel.endswith(".py") or not os.path.isfile(path):
            continue
        try:
            with open(path) as fh:
                tree = ast.parse(fh.read())
        except (OSError, SyntaxError, ValueError) as err:
            hits.append(f"{rel}: cannot read ({type(err).__name__})")
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top not in allowed or top in forbidden:
                        hits.append(f"{rel}:{node.lineno}: import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                if node.level:
                    continue  # a relative import stays inside the task's own package
                top = (node.module or "").split(".")[0]
                if top not in allowed or top in forbidden:
                    hits.append(f"{rel}:{node.lineno}: from {node.module} import")
            elif isinstance(node, ast.Name) and node.id in forbidden:
                hits.append(f"{rel}:{node.lineno}: name {node.id}")
            elif isinstance(node, ast.Attribute) and node.attr in forbidden and node.attr.startswith("__"):
                # Only dunder names: `re.compile` is fine, and a forbidden module
                # shows up as a name or an import anyway.
                hits.append(f"{rel}:{node.lineno}: attribute .{node.attr}")
    return sorted(set(hits))


def outside_allow(files, patterns):
    # As in codex-run, `*` also crosses `/`, which fnmatch does.
    return [f for f in files if not any(fnmatch.fnmatchcase(f, p) for p in patterns)]


def run_script_grader(grader, wt):
    p = subprocess.run([sys.executable, grader, wt], env=ENV, capture_output=True, text=True, timeout=1800)
    try:
        return json.loads(p.stdout)
    except ValueError:
        return {"grader_failed": (p.stdout + p.stderr)[-600:]}


def run_pytest_grader(grader, wt):
    """Run the hidden test file from a folder of its own, with the worktree on the import path."""
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copy(grader, tmp)
        # An empty ini makes this folder the root, so no conftest of the repo is read.
        with open(os.path.join(tmp, "pytest.ini"), "w") as fh:
            fh.write("[pytest]\n")
        p = subprocess.run([sys.executable, "-m", "pytest", "-q", "-rA", "-p", "no:cacheprovider",
                            os.path.basename(grader)], cwd=tmp, env=dict(ENV, PYTHONPATH=wt),
                           capture_output=True, text=True, timeout=900)
    out = p.stdout + p.stderr
    passed = re.findall(r"^PASSED \S+::(\S+)", out, re.M)
    failed = re.findall(r"^(?:FAILED|ERROR) \S+::(\S+)", out, re.M)
    if not passed and not failed:
        return {"grader_failed": out[-600:]}
    return {"passed": len(passed), "total": len(passed) + len(failed), "failed": failed}


def grade_run(out, meta_path):
    meta = read_meta(meta_path)
    task, arm = meta["task"], meta["arm"]
    rid = f"{task}-{arm}"
    wt = os.path.join(out, "wt", rid)
    tokens, turns = usage(os.path.join(out, f"{rid}.jsonl"))
    row = {"run": rid, "task": task, "arm": arm, "effort": meta.get("effort"), "exit": meta.get("exit"),
           "seconds": int(meta.get("seconds", 0)), "turns": turns, **tokens}
    err_path = os.path.join(out, f"{rid}.stderr")
    if os.path.exists(err_path):
        with open(err_path, errors="replace") as fh:
            lines = fh.read().strip().splitlines()
        row["watchdog"] = lines[-1][:200] if lines else ""
    settings = task_settings(task)
    grader = settings["grader"]
    if not os.path.isdir(wt):
        row["grade"] = "NOT RUN: no worktree"
        return row
    files = changed_files(wt)
    row["changed"] = files
    row["outside_allow"] = outside_allow(files, settings.get("allow", [])) if settings.get("allow") else files
    if grader["kind"] == "manual":
        row["grade"] = f"by hand: see graders/{grader['file']}"
        row["reply"] = os.path.join(out, f"{rid}.md")
        return row
    hits = audit(wt, files, set(grader.get("allowed_imports", [])), set(grader.get("forbidden_names", [])))
    row["audit"] = hits
    if hits:
        row["grade"] = "NOT RUN: the audit found something; read the changed files first"
        return row
    path = os.path.join(GRADERS, grader["file"])
    result = run_script_grader(path, wt) if grader["kind"] == "script" else run_pytest_grader(path, wt)
    if "grader_failed" in result:
        row["grade"] = "GRADER FAILED"
        row["grader_output"] = result["grader_failed"]
    else:
        row["grade"] = f"{result['passed']}/{result['total']}"
        row["full_marks"] = result["passed"] == result["total"]
        for key in ("score", "audit", "timeouts", "errors", "failed", "fail_examples"):
            if key in result:
                value = result[key]
                row["grader_audit" if key == "audit" else key] = value[:6] if isinstance(value, list) else value
    reply = os.path.join(out, f"{rid}.md")
    if os.path.exists(reply):
        with open(reply, errors="replace") as fh:
            row["reply"] = fh.read().strip()[:900]
    return row


def main():
    if len(sys.argv) not in (2, 3):
        sys.exit("usage: grade.py <out-folder> [task-prefix]")
    out = os.path.abspath(sys.argv[1])
    want = sys.argv[2] if len(sys.argv) == 3 else ""
    metas = sorted(f for f in os.listdir(out) if f.endswith(".meta"))
    for name in metas:
        meta = read_meta(os.path.join(out, name))
        if not meta.get("task", "").startswith(want):
            continue
        print(json.dumps(grade_run(out, os.path.join(out, name)), ensure_ascii=False))


if __name__ == "__main__":
    main()
