"""link_check.py: relative Markdown links that point at nothing.

The claude-review workflow runs the script after each push to main. Each test
writes a few Markdown files in a temp folder with no git repo, so the script
falls back to reading every .md file under the folder, and then runs it as a
program and reads what the workflow reads: the exit code and the lines.

Run: python3 -m pytest tests/test_link_check.py -q -p no:cacheprovider
"""
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / ".github" / "scripts" / "link_check.py"


def run(root):
    done = subprocess.run(
        [sys.executable, "-I", str(SCRIPT), str(root)],
        capture_output=True, text=True, cwd=root,
    )
    return done.returncode, done.stdout.splitlines()


def write(root, files):
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def test_links_that_resolve_pass(tmp_path):
    write(tmp_path, {
        "README.md": "See [the plan](docs/plan.md), [its goal](docs/plan.md#the-goal), "
                     "[a part](#parts-and-pieces) and [a page](https://example.com/x).\n\n"
                     "## Parts and pieces\n",
        "docs/plan.md": "# Plan\n\n## The goal\n\nBack to [the readme](../README.md).\n",
    })
    code, lines = run(tmp_path)
    assert code == 0, lines
    assert lines[-1] == "Every relative link resolves."


def test_a_missing_file_and_a_missing_heading_are_reported(tmp_path):
    write(tmp_path, {
        "README.md": "One [gone](docs/gone.md).\n\nTwo [no heading](docs/plan.md#nowhere).\n",
        "docs/plan.md": "# Plan\n",
    })
    code, lines = run(tmp_path)
    assert code == 1
    assert "README.md:1: docs/gone.md (no such file)" in lines
    assert "README.md:3: docs/plan.md#nowhere (no such heading)" in lines
    assert lines[-1] == "2 broken link(s)"


def test_links_in_code_are_examples_and_are_skipped(tmp_path):
    write(tmp_path, {
        "README.md": "Write `[x](missing.md)` like this.\n\n"
                     "````markdown\n```go\n[y](missing.md)\n```\n````\n\n"
                     "```` ```dataview ```` is a code span, not a fence.\n\n"
                     "## After the code\n\nSee [it](#after-the-code).\n",
    })
    code, lines = run(tmp_path)
    assert code == 0, lines


def test_repeated_headings_get_numbered_anchors(tmp_path):
    write(tmp_path, {
        "README.md": "[first](#notes) [second](#notes-1) [third](#notes-2)\n\n"
                     "## Notes\n\n## Notes\n",
    })
    code, lines = run(tmp_path)
    assert code == 1
    assert lines[:-1] == ["README.md:1: #notes-2 (no such heading)"]


def test_headings_with_code_and_punctuation_slug_like_github(tmp_path):
    write(tmp_path, {
        "README.md": "[a](#the-hook-merge-gatepy) [b](#00041-step-one-two)\n\n"
                     "## The hook `merge-gate.py`\n\n## 0004.1 Step: one, two!\n",
    })
    code, lines = run(tmp_path)
    assert code == 0, lines


def test_template_folders_are_skipped(tmp_path):
    write(tmp_path, {"skills/x/templates/page.md": "[later](only-after-copy.md)\n"})
    code, lines = run(tmp_path)
    assert code == 0, lines
