"""Find relative links in the repo's Markdown that point at nothing.

A link is broken when its file does not exist, or when it names a heading
(`file.md#part`, `#part`) that the target file does not have. Web links
(`http:`, `https:`, `mailto:`) are not fetched: the check runs offline and
costs nothing. Links inside code spans and fenced code blocks are skipped,
because they are examples, not links.

Run: python3 .github/scripts/link_check.py [ROOT]
Exit 0 when every link resolves, 1 when one or more do not.
"""
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote

# Folders whose Markdown is a template or an example, with links that only
# resolve once a skill copies them somewhere else.
SKIP_PARTS = {"templates", "node_modules", ".git"}

LINK = re.compile(r"(?<!!)\[(?:[^\[\]]|\[[^\]]*\])*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
IMAGE = re.compile(r"!\[[^\]]*\]\(\s*<?([^)\s>]+)>?(?:\s+\"[^\"]*\")?\s*\)")
FENCE = re.compile(r"^\s{0,3}(`{3,}|~{3,})(.*)$")
CODE_SPAN = re.compile(r"(`+)(?:(?!\1).)+?\1")
HEADING = re.compile(r"^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$")
HTML_ANCHOR = re.compile(r"""<a\s+[^>]*(?:id|name)\s*=\s*["']([^"']+)["']""", re.I)


def markdown_files(root):
    """The tracked Markdown files, or every one under root when git is absent."""
    try:
        out = subprocess.run(
            ["git", "-C", str(root), "ls-files", "-z", "*.md"],
            capture_output=True, check=True, text=True,
        ).stdout
        files = [root / p for p in out.split("\0") if p]
    except (OSError, subprocess.CalledProcessError):
        files = sorted(root.rglob("*.md"))
    return [f for f in files if not SKIP_PARTS & set(f.relative_to(root).parts)]


def prose_lines(text):
    """Yield (line number, line, line with code spans blanked) outside fences."""
    fence = None
    for n, line in enumerate(text.splitlines(), 1):
        m = FENCE.match(line)
        if m:
            run, rest = m.group(1), m.group(2)
            if fence is None:
                # An info string cannot hold a backtick, so ```` `x` ```` that
                # starts a line is a code span, not a fence.
                if not (run[0] == "`" and "`" in rest):
                    fence = run
                    continue
            elif run[0] == fence[0] and len(run) >= len(fence) and not rest.strip():
                # A fence closes on a run of the same character, at least as
                # long, with nothing after it.
                fence = None
                continue
        if fence is None:
            yield n, line, CODE_SPAN.sub(lambda s: " " * len(s.group(0)), line)


def slug(heading):
    """The anchor GitHub gives a heading."""
    text = heading.replace("`", "")
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)  # link -> its text
    text = re.sub(r"<[^>]+>", "", text).strip().lower()
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def anchors(path, cache):
    if path not in cache:
        found, seen = set(), {}
        text = path.read_text(encoding="utf-8", errors="replace")
        for _, line, _ in prose_lines(text):
            m = HEADING.match(line)
            if m:
                base = slug(m.group(1))
                count = seen.get(base, 0)
                seen[base] = count + 1
                found.add(base if count == 0 else f"{base}-{count}")
            found.update(a.lower() for a in HTML_ANCHOR.findall(line))
        cache[path] = found
    return cache[path]


def check(root):
    """Return a list of (file, line, target, reason) for each broken link."""
    root = root.resolve()
    broken, cache = [], {}
    for md in markdown_files(root):
        text = md.read_text(encoding="utf-8", errors="replace")
        for n, _, line in prose_lines(text):
            for target in LINK.findall(line) + IMAGE.findall(line):
                if re.match(r"^[a-z][a-z0-9+.-]*:", target, re.I) or target.startswith("//"):
                    continue  # a web link, mailto: and the like
                path_part, _, frag = target.partition("#")
                path_part = unquote(path_part)
                if path_part.startswith("/"):
                    dest = root / path_part.lstrip("/")
                elif path_part:
                    dest = md.parent / path_part
                else:
                    dest = md
                rel = md.relative_to(root)
                if not dest.exists():
                    broken.append((rel, n, target, "no such file"))
                    continue
                if frag and dest.is_file() and dest.suffix == ".md":
                    if unquote(frag).lower() not in anchors(dest.resolve(), cache):
                        broken.append((rel, n, target, "no such heading"))
    return broken


def main(argv):
    root = Path(argv[1]) if len(argv) > 1 else Path.cwd()
    broken = check(root)
    for rel, n, target, reason in broken:
        print(f"{rel}:{n}: {target} ({reason})")
    print(f"{len(broken)} broken link(s)" if broken else "Every relative link resolves.")
    return 1 if broken else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
