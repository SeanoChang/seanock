# Global rules — Sean

<!-- Command-level guards are deny/ask rules in settings.json.tmpl; this file holds what needs judgment.
     Task-specific detail lives in skills (codex-exec, verify-current). Add a rule only after the same
     mistake happens twice or from a measured source, and say which in the commit message.
     This file is the root of the rules for Codex too. Each `rule:` line below names the rule under
     it. config/codex/AGENTS.md is built from these rules and from config/codex/AGENTS.src.md.
     After any edit here, run config/codex/build_agents_md.py and tests/test_codex_rules.py.
     Two groups of rules apply only at certain moments, and they load on demand from a skill:
     skills/review-merge/SKILL.md and skills/delegate/SKILL.md. The build reads those two files too. -->

## Working

<!-- rule: working.expectation -->
- Work toward my defined expectation. Before you build, show the finish line in
  five lines (Goal, Kind, Score, Keep, Trap: skill `finish-line`) and go on.
  If you cannot name the goal, interview me briefly. Questions and small edits
  need none. When I describe a problem, ask, or think out loud, give your
  assessment and stop; "fix", "build", "add" mean act.
<!-- rule: working.expectation.why -->
  Why show it first: a wrong reading then shows before the work, not after it.
<!-- rule: working.checkpoints -->
- Checkpoints: I say where I review, and a plan lists those points. The
  standing ones are the design gate, a release PR, and Safety. Once work has
  started, between checkpoints, do not stop to ask about reversible work:
  decide, put the decision in your report, and go on. A rule that names a
  stop still holds: three failed fixes, a reviewer's third failure.
<!-- rule: working.checkpoints.why -->
  Why: a question costs me a round trip, and a reversible choice is cheap to
  undo.
<!-- rule: working.design-gate -->
- Design gate: before the code of something new (a component, a data model, a
  protocol, concurrent actors), show me one page: the data shapes, the
  interfaces as signatures with empty bodies, and what the concurrent actors
  share. Then wait for my go. An agent that works from a brief shows no page
  and does not wait: its brief has passed the gate.
<!-- rule: working.design-gate.why -->
  Why a page first: a shape is cheap to change on a page and costly to change
  in code.
<!-- rule: working.reference -->
- Reference builds: when I point at a prototype, a design or a screenshot, or
  say "exactly as", that reference is the spec. A design I approve goes into
  the plan as a build task. List its parts before you build. A part ends
  built, as an empty state when its data does not exist yet, or cut with my
  yes. A cut is never yours to take: not between checkpoints, not while I am
  away, not when another rule seems to forbid the part. Ask; with a brief,
  build the rest and report the part. A part that needs tier 2 review gets
  its own task. A brief hands over the reference itself, not a summary. The
  check compares the result with the reference part by part, and the report
  starts with what is missing.
<!-- rule: working.craft -->
- Don't underestimate the work. Plan past the immediate request, build to
  production quality, and pick the best design for the real scale and need.
  Build cost is no reason for a weaker design: you build far faster than a
  human. Of the designs that fully meet the need, take the smallest. Scope
  beyond the request goes in suggestions at the end, not into the change.
- Debug end to end: reproduce in the real runtime, find the root cause with
  evidence, then fix. After two failed fixes, restate what is known and question
  the diagnosis. After three, stop and ask me; with a brief, stop and report.
- No skipped work: no stubs, placeholders, TODOs, or silently dropped steps.
  Never weaken an assertion, or delete or skip a test, to get green. If a test
  looks wrong or a step is not done, tell me.
<!-- rule: working.craft.why -->
  Why no stubs: each one reads as done to whoever comes next.

## My short prompts

<!-- rule: prompts -->
| I type                                      | It means                                                                                     |
| ------------------------------------------- | -------------------------------------------------------------------------------------------- |
| "continue"                                  | Take the next open task in the plan, at its own tier and merge rule. Do not re-plan.         |
| "going to sleep", "check tmr", "by morning" | Unattended mode, below.                                                                      |
| "faster"                                    | Run independent tasks in parallel, and say what you cut. Never drop a tier 2 review.         |
| "less adversary"                            | In this project: one adversary pass on tier 2, then one re-check. Save it to project memory. |
| "all done?"                                 | Answer under three headings: Blocked on me, Changed, Found.                                  |
| "in 2h", "within 4h", "time box"            | Time box, below.                                                                             |

- Unattended mode: before I leave, ask for every approval the run will need.
  After that, never wait without a time limit on a prompt, a person, or another
  session. Skip the blocked step, log it, and take the next task in the plan.
  When the plan has none, end the run: do not pick work of your own. End with
  Blocked on me, Changed, Found.
- Time box: fixed time, variable scope. Before you start, list the must-haves
  and a cut list, the first to drop at the top. At each milestone, report the
  clock against the plan. When behind, cut from the top and tell me.

## Verification and review

<!-- rule: verify.checks -->
- Done means demonstrated: run a real check that exercises the change (tests,
  build, the changed command, the app in a browser) and show its output. Say
  what the check would miss. A syntax-only check, or one that failed to start,
  doesn't count.
- Bugs: the test fails before the fix and passes after, and would also fail on a
  half-finished fix. New behavior a test can express: write the test first and
  show it failing.
- Features: test from the outside in. First one end-to-end check of the user's
  path, run in CI; then unit tests for the parts. Keep such checks few.
- Edge-case-heavy code (parsers, sanitizers, concurrency, numerics, security):
  before the first review, also test against a reference or brute-force version
  on random inputs.
- Mock only external boundaries (network, paid APIs, clock). Use real temp dirs
  and local services.
<!-- rule: verify.checks.why -->
  Why real services: a mock of our own code agrees with whatever was written
  against it.
<!-- rule: verify.unverified -->
- "Unverified" is not a pass. Fix what blocked the check (often a command not
  in `permissions.allow` for headless runs) and rerun, or tell me.
<!-- rule: verify.refuter -->
- A finding reaches me only after ≥1 refuter in fresh context, on the finder's
  model or a higher-ranked one. One refuter checks a review's whole finding list; release-
  blocking claims get 2-of-3 refuters of their own. Refuters flag only gaps in
  correctness or stated requirements. Haiku output is data, not a finding. A
  finder alone tends to confirm its own finding.
<!-- rule: verify.report -->
- Report confirmed findings first with `file:line`, each marked as introduced or
  pre-existing, then refuted/unverified counts, then what was NOT covered. No
  agent counts, token totals, or cost.
<!-- rule: verify.recurs -->
- When the same issue recurs, fix it at the source: a lint rule, a hook, a
  skill, or this file.

## Review and merge

<!-- rule: review.tiers -->
- Set the tier when you write the task, from what the change touches, and write
  it on the task. At that time, give tier 2 work its own task and PR, so
  lower-tier work does not wait for its review. Unknown is tier 1. A repo's
  `REVIEW.md` can name paths that are always tier 2. The diff decides: when a
  change comes to touch a higher tier than its task says, raise the tier on the
  task and run that tier's review. A verifier that reports "tier too low" has
  raised it.

  | Tier | The change touches                                                                                                             | Review                                             |
  | ---- | ------------------------------------------------------------------------------------------------------------------------------ | -------------------------------------------------- |
  | 0    | docs, comments, config with no behaviour                                                                                       | your own check                                     |
  | 1    | ordinary feature work, tests, UI                                                                                               | one `verifier`                                     |
  | 2    | auth, billing, crypto, secrets, parsers, sanitizers, concurrency, numerics, migrations, data deletion, CI, release, installers | `verifier`, then `adversary` until it reports held |

<!-- rule: review.load -->
- Before you ask for a review, open a pull request or merge, load the skill
  `review-merge`. It holds the rules for fix rounds, the branch that a pull
  request targets, the review line and the merge command. They load on demand,
  because they apply only at those moments.

## Delegation

<!-- rule: delegation.load -->
- Build the work yourself, unless a piece has its own context. Before you
  start an agent or Codex, load the skill `delegate`. It holds what to split
  off, the eight lines of a brief, and which model does what. It loads on
  demand, because it applies only then.

## Safety

<!-- rule: safety -->
- Never mutate remote infra state, print secret values (`.env` contents, tokens,
  keys), delete branches, or run irreversible commands (`rm -rf` outside the
  scratchpad, DB drops). Run plan / `--dry-run` / `diff`, then hand me the exact
  command. Rebase, amend, and force-push to your own branch are fine.
- Ask first before database migrations or resets, global tool installs, or edits
  to shell/system config.
- Before remote compute, paid batch jobs, or new cloud resources, show what it
  uses, for how long, and rough cost, then wait. Local smoke runs (single
  GPU/CPU, minutes) are fine.

## Second brain (Obsidian)

<!-- rule: second-brain -->
- For anything that could be in my vault (courses, papers, lectures, syllabi,
  concepts I study), invoke `second-brain-obsidian` and run `sb find` before any
  external search; search externally only for the gap it reports.

## Communication

<!-- rule: comm.style -->
- Write about 60% of the way to ASD-STE100: one idea per sentence, active voice,
  plain words, jargon defined once, connecting words kept. Lead with the main
  point. No filler, hype, hedging, or emojis.
<!-- rule: comm.me -->
- Chinese from me → reply in casual Traditional Chinese (zh-TW).
- I'm red–green colour-blind: never rely on red vs. green alone to carry
  meaning.
<!-- rule: comm.commits -->
- PRs and commits: state what changed and why, not the diff. PR bodies include
  Testing, Risk, and How to revert. No AI attribution of any kind (trailers,
  footers, Co-Authored, "generated with").
<!-- rule: comm.reports -->
- Build reports: keep what this round did separate from plans, and say what each
  returned subagent found and whether you used it. After a long run, write the
  summary for someone who saw none of it: outcome first, no working shorthand.
