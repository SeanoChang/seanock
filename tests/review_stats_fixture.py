"""Build small synthetic Claude Code transcript trees for tests/test_review_stats.py.

The layout copies the real one:

    <root>/<project>/<session>.jsonl                       the lead session
    <root>/<project>/<session>/subagents/agent-<id>.jsonl  a subagent
    <root>/<project>/<session>/subagents/agent-<id>.meta.json

All text here is made up. No real transcript text goes into the repo.
"""
import itertools
import json
from pathlib import Path

_ids = itertools.count(1)
# How a message of the lead starts in a subagent's transcript.
COORDINATOR = "The coordinator sent a message while you were working:"


def _next(prefix):
    return f"{prefix}{next(_ids):06d}"


def usage(inp=0, create=0, read=0, out=0):
    return {
        "input_tokens": inp,
        "cache_creation_input_tokens": create,
        "cache_read_input_tokens": read,
        "output_tokens": out,
    }


def assistant(ts, blocks, msg_id=None, use=None):
    return {
        "type": "assistant",
        "timestamp": ts,
        "message": {
            "id": msg_id or _next("msg_"),
            "role": "assistant",
            "content": blocks,
            "usage": use or usage(),
        },
    }


def user(ts, content, tool_use_result=None):
    line = {"type": "user", "timestamp": ts, "message": {"role": "user", "content": content}}
    if tool_use_result is not None:
        line["toolUseResult"] = tool_use_result
    return line


def text(t):
    return {"type": "text", "text": t}


def tool_use(name, inp, tid=None):
    return {"type": "tool_use", "id": tid or _next("toolu_"), "name": name, "input": inp}


def tool_result(tid, content):
    return {"type": "tool_result", "tool_use_id": tid, "content": content}


def report(verdict, important=None, nit=0, pre=0, extra=""):
    """A report in the agents' Return format. important=None leaves out the Count line."""
    lines = [f"1. **Verdict:** {verdict}. Synthetic report."]
    if important is not None:
        lines.append(f"2. **Count:** `Important {important} · Nit {nit} · Pre-existing {pre}`")
    if extra:
        lines.append(extra)
    return "\n".join(lines)


class Tree:
    """A transcript tree under root. Call write() before reading it."""

    def __init__(self, root: Path):
        self.root = Path(root)
        self.files = {}  # path -> list of lines (dicts or raw strings)

    def _add(self, path, line):
        self.files.setdefault(Path(path), []).append(line)

    def session_path(self, project, session):
        return self.root / project / f"{session}.jsonl"

    def line(self, project, session, line):
        """Append one line (a dict, or a raw string written as is) to a session file."""
        self._add(self.session_path(project, session), line)

    def review(
        self,
        project,
        session,
        date,
        kind="verifier",
        prompt="Goal: check a change. Tier: 1",
        reports=(),
        handback=True,
        tools=True,
        agent_id=None,
        read_text=None,
        use=None,
        link="meta",
        lead_use=None,
    ):
        """Add one Agent call in the lead session and the subagent's transcript.

        reports: the agent's reports in order; the first is the first pass.
        handback: True sends each report with SubagentHandback; False ends each
          round with plain assistant text (older runs). A list gives one value
          for each round.
        tools: True makes the agent run one command in each round, as a real
          review does; False gives a round with text only. A list gives one
          value for each round.
        read_text: when set, the agent's first step is a Read whose result is this text.
        use: usage of each of the agent's assistant messages.
        link: "meta" writes the meta.json with the toolUseId; "result" writes no
          meta and links through the tool_result's toolUseResult.agentId only.
        Returns (tool_use_id, agent_id).
        """
        ts = f"{date}T10:00:00.000Z"
        agent_id = agent_id or _next("a")
        call = tool_use("Agent", {"subagent_type": kind, "description": "synthetic", "prompt": prompt})
        sp = self.session_path(project, session)
        self._add(sp, assistant(ts, [call], use=lead_use))
        self._add(sp, user(ts, [tool_result(call["id"], "done")], {"agentId": agent_id, "status": "completed"}))

        sub = self.root / project / session / "subagents"
        ap = sub / f"agent-{agent_id}.jsonl"
        if link == "meta":
            meta = {"agentType": kind, "description": "synthetic", "toolUseId": call["id"]}
            self.files[sub / f"agent-{agent_id}.meta.json"] = meta
        self._add(ap, user(ts, prompt))
        if read_text is not None:
            rd = tool_use("Read", {"file_path": "/tmp/brief.md"})
            self._add(ap, assistant(ts, [rd], use=use))
            numbered = "\n".join(f"{i:6d}\t{t}" for i, t in enumerate(read_text.splitlines(), 1))
            self._add(ap, user(ts, [tool_result(rd["id"], numbered)]))
        for i, rep in enumerate(reports):
            if i > 0:
                self._add(ap, user(ts, COORDINATOR + "\nRe-check the fix."))
            blocks = [text("Working.")]
            if tools[i] if isinstance(tools, (list, tuple)) else tools:
                cmd = tool_use("Bash", {"command": "git diff"})
                blocks.append(cmd)
                self._add(ap, assistant(ts, blocks, use=use))
                self._add(ap, user(ts, [tool_result(cmd["id"], "ok")]))
            else:
                self._add(ap, assistant(ts, blocks, use=use))
            if handback[i] if isinstance(handback, (list, tuple)) else handback:
                hb = tool_use("SubagentHandback", {"message": rep})
                self._add(ap, assistant(ts, [hb], use=use))
            else:
                self._add(ap, assistant(ts, [text(rep)], use=use))
        return call["id"], agent_id

    def agent_line(self, project, session, agent_id, line):
        """Append one line to a subagent's transcript, after the lines review() wrote."""
        self._add(self.root / project / session / "subagents" / f"agent-{agent_id}.jsonl", line)

    def write(self):
        for path, content in self.files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.name.endswith(".meta.json"):
                path.write_text(json.dumps(content), encoding="utf-8")
                continue
            with open(path, "w", encoding="utf-8") as f:
                for line in content:
                    f.write(line if isinstance(line, str) else json.dumps(line, ensure_ascii=False))
                    f.write("\n")
        return self.root
