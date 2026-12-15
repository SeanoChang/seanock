---
name: delegate
description: Sean's rules for handing work to another agent or to Codex. They say what the lead builds itself, which piece of work may be split off and to which worker it goes, the eight lines of a builder or Codex brief, how to brief a reviewer, when work goes to Codex, which model does what at which effort, and how to keep a run of agents lean. Load it before you start an agent, a workflow or a Codex run, and before you write a brief.
---

# delegate

<!-- Global rules that load on demand. They are written once, here, and CLAUDE.md points to this file.
     Each `rule:` line names the rule under it. config/codex/AGENTS.md is built from these rules too:
     after any edit here, run config/codex/build_agents_md.py and tests/test_codex_rules.py. -->

## Who does the work

<!-- rule: delegation.split -->
- Build dependent work in the lead session: design, code, and every fix after
  a review. The lead carries out its own plan.
- Split by context, not by role. Delegate only a piece with its own context:
  parallel independent paths (3+), reading too much for the lead's context
  (10+ files), or a check that needs a fresh context. Never delegate dependent
  steps, edits to the same file, or small tasks.

  | Work                                                   | Goes to                              |
  | ------------------------------------------------------ | ------------------------------------ |
  | an independent component: its own files, its own check | `builder`, in a worktree             |
  | work a command can fully grade                         | Codex first (skill `codex-exec`)     |
  | review of a change, refuting a finding list            | `verifier`, then `adversary` by tier |
  | the steps of a task a builder or Codex will take       | `planner`                            |
  | logs, long output, wide search                         | `scout`                              |
  | a document from handed-over material                   | `scribe`                             |
  | work that needs this conversation's context            | `fork`                               |

<!-- rule: delegation.brief -->
- A builder or Codex brief has these eight lines. Do not send a brief with a
  line missing.

  ```text
  Goal:     one sentence, the outcome
  Tier:     0 | 1 | 2
  Files:    may edit ... · must not touch ...
  Done:     the exact command and the output that proves it (a bug: the failing test first)
  Context:  what is decided, what is ruled out, paths to read
  Budget:   expected minutes; at 2x, stop and report
  Do not:   ask questions, start agents, or run a command that needs approval
  Return:   Result · Changes · Evidence · Not covered · Open
  ```

<!-- rule: delegation.goal -->
- A goal brief hands over a whole piece that has a written contract
  (docstrings, a spec file) and no check yet. It has the same eight lines.
  Its Done line reads `the contract holds; write the check first`, and
  Context names the contract. The builder writes tests from the contract,
  sees them fail, builds until they pass, and gives its command under
  Evidence. Tier 0 and 1 only. Those tests are the builder's reading of the
  contract, not proof: review them with the change, and check the outcome
  yourself.

<!-- rule: delegation.files -->
- In `Files:`, name also the tests, the checkers and the built files that
  the change must update. A builder touches only the files of its brief: 11
  of 16 builder reports that ended partial or blocked stopped at a file the
  brief did not name.

<!-- rule: delegation.reviewers -->
- Brief `verifier` and `adversary` with the diff, the goal, the tier, and the
  known findings only, never the implementation history.
- For a follow-up to a finished agent, resume it with `SendMessage` instead of
  spawning a new one; it keeps its context and skips re-reading.
<!-- rule: delegation.codex -->
- Route by who can grade the result. Work a command can prove goes to Codex
  first (skill `codex-exec`) to save Claude usage; work only judgment can grade
  stays on Claude. Claude writes the spec and verifies. When a whole task is
  routine execution, tell me to run it in the Codex TUI myself.
- Codex always runs through the skill's watchdog (`codex-run`), which kills a
  stalled run. Claude subagents are native: the harness tracks them, so run
  them in the background and wait for the notification; never poll either.

<!-- rule: models -->
Ranking for now: Opus 5.5 > GPT-6.3 Astra ≥ Sonnet 5.5.

| Model                     | Use for                                                                                                                                         | Effort                                                         |
| ------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------- |
| **Opus 5.5**              | default: writing code, reviewing, design calls, refuting                                                                                        | `medium` build · `high` verify/review · `xhigh` extremely hard |
| **GPT-6.3 Astra** (Codex) | checkable execution: multi-file edits, test/lint fixes, migrations, ops scaffolding, frontend builds; a second-opinion review or adversary pass | `medium` build · `high` review · `low` batches                 |
| **Sonnet 5.5**            | scoped exploration, small edits, tests, first-pass review, volume work that needs some judgment                                                 | `low`–`medium`                                                 |
| **Haiku 5.5**             | bulk: extract, classify, summarize. Haiku never reviews findings                                                                                | `low`                                                          |
| **Fable 5.2**             | rarely: only after Opus 5.5 `xhigh` has fallen short                                                                                            | `high`                                                         |

- Don't use `max` unless I ask. Effort catches edge cases; it does not fix a
  wrong approach.
- Set `model` on every Agent call, or use an agent type that sets it; never
  inherit Fable by omission.
<!-- rule: delegation.lean -->
- Keep the stack lean: the fewest agents that cover the work. Filter bulky
  output in the main loop first (grep, head, jq); a digest is a lossy handoff.
- Before a workflow over 5 agents, state agent count, model and effort per
  phase, and rough token cost. Log anything dropped (top-N caps, skipped items);
  silent truncation reads as full coverage.
