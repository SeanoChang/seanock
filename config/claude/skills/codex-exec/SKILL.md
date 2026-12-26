---
name: codex-exec
description: Delegate checkable execution work to OpenAI Codex through `codex exec` (gpt-6.3-astra) to save Claude usage, or get a review or an adversary pass from another model family. Use whenever a task has a precise spec and a command that proves it done — mechanical multi-file edits, codemods, dependency bumps, test or lint fixes, migrations, regenerating outputs, Dockerfiles, CI YAML, scripts, Terraform up to `plan`, frontend UI builds, long "make these tests pass" runs — or when the user says codex, astra, sol, or "offload this".
---

# codex-exec

Codex runs on the user's OpenAI plan, so work sent here uses no Claude usage.
Claude leads: it writes the brief, reviews the result and commits. Codex
builds in its own git worktree, and sometimes gives a second review or an
adversary pass. Codex never merges and never commits.

## Route

- **Send to Codex:** work a command can grade (tests, build, lint, a diff check).
- **Keep on Claude:** design calls, shared contracts, bugs with an unclear
  cause, refuting findings, research, writing in the user's style, changes to
  the harness itself (`.claude/`, `.codex/`, hooks, CI), anything that needs
  this conversation's context.
- **Not ready for Codex:** a task with no check command and no written
  contract. With a contract and no check, send a goal brief (see Brief).
- **Too small for Codex:** the smallest run below read 92,000 input tokens
  (most of them cached) and took 40 seconds. Do a few-line fix in the main
  loop.
- **Whole task is routine:** tell the user to run it in the Codex TUI
  themselves instead of driving it from Claude.

## Roles

A role is a Codex agent file in `~/.codex/agents/` (source:
`config/codex/agents/` in the harness repo). `codex-run --role <name>` sends
the role's instructions with the run and sets its model and effort.

| Role        | Use for                                                        | Model, effort             | Where it runs                 |
| ----------- | -------------------------------------------------------------- | ------------------------- | ----------------------------- |
| `builder`   | the work in the description                                    | `gpt-6.3-astra`, `medium` | a new worktree (`--worktree`) |
| `verifier`  | a second review of a commit, from another model family         | `gpt-6.3-astra`, `high`   | a new worktree at that commit |
| `adversary` | a second attack on tier 2 work that Claude's adversary held    | `gpt-6.3-astra`, `high`   | a new worktree at that commit |

- Every role runs on GPT-6.3 Astra. No work goes to another Codex model.
- To change the effort for one run, pass `--effort high` in the codex args:
  it wins over the role's. Run the builder at `high` for tier 2 work, and for the fix round
  after a run that failed its check (see Verify). Run it at `low` for a batch of
  mechanical items. (On 2026-12-15, GPT-6.3 Astra passed every hidden test
  of four build tasks at `medium`, and of two at `low`: see Evidence.)
- Effort levels: `low · medium · high · xhigh · max · ultra · persistent`.
  `xhigh` only with a measured gain; never `max` or `ultra` unless the user
  asks. `persistent` has no use here: it did not clear the bar set for it on
  a task with an open score, which left little room (see Evidence).
- A Codex review never replaces the review for the tier. Claude's `verifier`
  and `adversary` write the lines the merge gate reads; the Codex roles are
  told not to. Each Codex finding goes through an Opus refuter before the
  user sees it.

## Call

Always run Codex through the watchdog. It is an external process the harness
cannot see, so a stall would otherwise hang forever. (Claude subagents are
native: the harness tracks them, so they need no watchdog.)

```bash
~/.claude/skills/codex-exec/scripts/codex-run \
  --log <scratchpad>/codex-<task>.jsonl --idle 300 --max <limit> \
  --role builder --reply builder \
  --worktree <scratchpad>/wt-<task> --repo <repo> \
  --allow 'src/billing/*' --allow 'tests/test_billing.py' -- \
  -s workspace-write \
  -o <scratchpad>/codex-<task>.json "<brief>"
```

- `<limit>` is twice the Budget of the brief plus five minutes, in seconds: a
  budget of 15 minutes gives 2100. Codex is told to stop itself at twice the
  budget, so the watchdog acts only when that fails. When there is no Budget
  line (a review, a fix round), take the minutes you expect as the budget.
- `--reply builder` makes the answer a JSON object with the five parts of a
  builder's report: `result` (`done`, `partial` or `blocked`), `changes`,
  `evidence` (each check command and its output), `not_covered` and `open`.
  It is in the file of `-o`. Use `--reply review` with the `verifier` and
  the `adversary` role: `verdict`, and `findings` with a severity, a file, a
  line, a summary and a failure scenario for each.
- After the run, the line `codex-run: thread <id>` gives the id of the
  thread. Keep it: a fix round needs it (see Verify). A run made with
  `--ephemeral` leaves no thread to go back to, so use `--ephemeral` only for
  a run that gets no second round, such as a review. Without it, each run
  leaves one session record under `~/.codex/sessions`.

- `--worktree` makes a new git worktree from the HEAD of `--repo` and runs
  Codex there, so the lead's tree is never touched and several runs can go at
  one time. Give a path outside the repo (the scratchpad); a path inside it is
  refused. Uncommitted work is not in it: commit what the run needs first.
- `--allow` is the "may edit" list of the brief as path patterns (`*` also
  crosses `/`). After the run, a changed file that fits no pattern is listed
  and the exit code is 3. Leave a locked test out of the patterns. This check
  reads the worktree only; the sandbox is what keeps Codex inside it.
- The check is there to catch a run that strays from its files. It is not a
  wall against a run that tries to hide a change: the sandbox is, together
  with your review of the diff in your own tree.
- "Changed" is read from the disk, not from git: `codex-run` records every
  file before the run and compares after it. So a cache file, a file that git
  ignores, a build folder and a file the run committed all count.
- A Python check writes `__pycache__` and `.pytest_cache`. Write the Done
  command with `PYTHONDONTWRITEBYTECODE=1` and `-p no:cacheprovider`. When a
  run still ends with 3 and the list holds caches only, the run stayed in
  scope: read the list, then go on. Allow a build folder by pattern
  (`--allow 'target/*'`) only when the task must build. An allowed file is
  not checked at all.
- Exit 3 with "changed the worktree's .git entry" means git in that worktree
  cannot be trusted. Exit 3 with "could not be read" means part of the
  worktree was not checked. No pattern allows either. Do not take a change
  from such a worktree; remove it by hand and run again.
- Exit codes: Codex's own; 3 for a change outside `--allow`; 124 when the
  watchdog killed the run (the event log was silent for `--idle` seconds, or
  the run passed `--max` seconds; the last events are on stderr); 127 when
  `codex` is not on PATH or cannot be started (no worktree and no log are
  made when it is not on PATH); 2 for bad usage. Raise `--idle` when the
  brief runs a slow test suite that prints nothing for minutes.
- `codex-run` makes the log itself. The path of `--log` must be free, or
  hold a plain file, which is removed and made again. A link, a pipe or a
  folder there ends with 2 and starts nothing: the logs are in a temp
  folder, which an earlier run could write. Take a new name, and look at
  what was there.
- On exit 124: read the last events, then retry once with a narrower brief or
  take the task back to Claude. A stall counts as a failed attempt. With
  `--worktree`, a killed run has its files compared too: the count and the
  list of changes outside `--allow` are printed, and the code stays 124.
- With `--worktree`, leave the folder out of the codex args: `-C` and `--cd`
  are refused in every spelling (exit 2). The rule is wide on purpose: a word
  that starts with one dash and holds a capital `C` is refused. Write the
  value of an option as a word of its own (`-o C.md`, not `-oC.md`).
- Run it with `run_in_background` when it runs beside other work; the harness
  notifies you when it exits. Never poll it with a sleep loop.
- Outside a git repository there is no worktree: pass `-C <dir>` and
  `--skip-git-repo-check` in the codex args, and give Codex only files that
  Claude is not editing at the same time.
- Use `-s read-only` for investigation.
- Never pass `--dangerously-bypass-approvals-and-sandbox` or
  `--dangerously-bypass-hook-trust`.

## Brief

Every brief starts with the line `Mode: subagent`. It tells Codex to follow
the subagent rules in `~/.codex/AGENTS.md` instead of the main-worker rules.
Then comes the eight-line brief from the `delegate` skill, with these
lines written for Codex:

```text
Mode: subagent
Goal:     one sentence, the outcome
Tier:     0 | 1 | 2
Files:    may edit ... · must not touch ...
Done:     the done criterion, and the exact check command to run
          (a bug: the failing test first)
Context:  what is decided, what is ruled out, paths to read
Budget:   expected minutes; at 2x, stop and report
Do not:   Make reasonable assumptions; do not ask questions. Do not start
          agents or run a command that needs approval; report it instead.
Return:   Fill the reply: result, changes, evidence (each check command
          and its output), not_covered, open.
```

- The Return line above goes with `--reply builder`. For a run with no
  `--reply`, write "Reply in five short lines: Result, Changes, Evidence
  (the check output), Not covered, Open."

- Keep the "do not ask questions" sentence word for word. Astra stops to ask
  when an answer could change the outcome, and `exec` has no one to answer.
- Codex reads its own `AGENTS.md` and the repo's, but not this conversation.
  Put every decision and constraint it needs under Context.
- Name the contract under Done when there is one (a docstring, a spec file):
  "the docstring contract holds; check: ...". In the runs below, both models
  then met the parts of the contract that the visible tests did not reach.
- For tier 2, write the tests first yourself and list them under "must not
  touch". Codex then cannot move the goal.
- **A goal brief**, for a whole piece that has a written contract and no
  check yet (tier 0 and 1 only). The eight lines stay; two of them change:

  ```text
  Done:     the contract holds; write the check first
  Context:  the contract is <the docstrings of ..., or the spec file>. Run
            Python checks with PYTHONDONTWRITEBYTECODE=1 and
            -p no:cacheprovider: a cache file counts as a changed file.
  ```

  The builder is told to write tests from the contract, see them fail,
  build until they pass, and give its command under Evidence. The `builder`
  role carries that rule; the Codex rule file only returns a brief whose
  Done line is missing. Allow its test files in
  `--allow`. Its tests are its own reading of the contract, not proof:
  review them with the change, and check the outcome yourself. A brief with
  no Done line at all is still returned as blocked.
- For `verifier` and `adversary`, the brief is the one Claude's reviewers get:
  the commit or the diff, the goal, the tier, and the known findings only.
- Send tier 2 work to Codex only when a command fully grades it. The review
  for its tier still runs on Claude afterwards.

## Verify

- The reply is a claim, not evidence. Read the diff and rerun the check
  yourself, in the worktree:

  ```bash
  git -C <worktree> status --short
  git -C <worktree> diff
  ```

- "Not covered" in the reply names the part Codex trusts least. Read that part
  first.
- To take the change into the lead's tree:

  ```bash
  git -C <worktree> add -A
  git -C <worktree> diff --cached --binary HEAD | git -C <repo> apply --3way
  ```

  A file that git ignores stays behind in the worktree. Then review, run the
  full checks and commit in the lead's tree: that run is the last word, since
  an allowed or ignored file in the worktree can sway a check there. Remove
  the worktree with `git -C <repo> worktree remove --force <worktree>`.
- When the check fails, send one fix round to the same thread. It has
  already read the code, so the round is short (30 seconds in the run of
  2026-12-15):

  ```bash
  ~/.claude/skills/codex-exec/scripts/codex-run \
    --log <scratchpad>/codex-<task>-2.jsonl --idle 300 --max <limit> \
    --role builder --reply builder \
    --resume <thread id> --worktree <scratchpad>/wt-<task> \
    --allow 'src/billing/*' --allow 'tests/test_billing.py' -- \
    --effort high \
    -o <scratchpad>/codex-<task>-2.json "<the check output that failed, and what must hold>"
  ```

  - `--worktree` is the worktree of the first run. `--resume` makes none,
    and it runs nowhere else: not in the lead's tree, and not for a thread
    that Codex's own record shows in another folder or with no sandbox.
    The folder must still be where the first run had it: a round is refused
    when the worktree was moved and a link was left in its place.
  - The Codex home (`CODEX_HOME`, or `$HOME/.codex`) and each entry of
    `PATH` must be full paths: Codex is started inside the worktree. A
    relative file of `-o` is read from your folder, not from the worktree.
  - Never pass `--trust`. Without it Codex does not load a
    `.codex/config.toml` that the first run left in the worktree (seen on
    codex-cli 0.177.4).
  - The codex args of a round are only three options and the instruction:
    `-o <file>` (or `--output-last-message`), `-m <model>` (or `--model`)
    and `--effort <level>` (an older command may still have
    `-c model_reasoning_effort=<level>`), then the instruction as the
    last word, which must not start with a dash. `codex-run` refuses every other
    word: an option of Codex can name another thread (`--last`), start the
    session somewhere else, or lift the sandbox. The thread keeps its
    sandbox and its folder, so `-s`, `-C` and `--repo` have no place here.
  - Give `--role` again. A resumed round takes no effort from the thread:
    without one it runs at the default of the Codex config.
  - The file check and `--allow` cover this round alone. `git diff` in the
    worktree shows the sum of both rounds.
- If the check fails again after the fix round, take the task back to Claude.
- Codex runs count toward the workflow agent count in the `delegate` skill.

## Review of local changes

```bash
codex exec review --uncommitted        # or --base <branch>, --commit <sha>
```

This is Codex's built-in review, with no role. Use it for a quick second read
of changes that are not committed. Treat its output as extra findings from
another model family: each goes through an Opus refuter before the user sees
it.

## Evidence (2026-12-25, `persistent` and an open score)

The task `t9-schedule` of the repo's bench: plan 150 jobs on 5 machines in
two seconds, the last one done as early as possible. Three runs per arm, the
`builder` role on GPT-6.3 Astra, codex-cli 0.180.0. No plan can score more
than 103.98.

| Effort       | Score of each run        | Mean time | Mean plan credits |
| ------------ | ------------------------ | --------- | ----------------- |
| `medium`     | 103.17 · 103.19 · 103.48 | 793 s     | 77                |
| `high`       | 103.34 · 103.50 · 103.56 | 1,404 s   | 173               |
| `persistent` | 103.48 · 103.56 · 103.58 | 1,741 s   | 196               |

- The rule set before the runs: `persistent` gets a use of its own only when
  its worst run beats the best run of `high`. It does not.
- All three `persistent` runs used almost the whole Budget of 30 minutes. The
  runs at `high` took 19 to 28 minutes, and at `medium` 12 to 14.
- `medium` reached almost the same score for less than half the credits of
  `high`. So the builder stays at `medium`, also for a brief with a score.
- Not shown: work of several hours, for which `persistent` is made.

## Evidence (2026-12-15, GPT-6.3 Astra)

Runs through `codex-run` in the week GPT-6.3 Astra came out, one run per
arm, on codex-cli 0.172.0 to 0.177.4. They are the reason for the model
and the efforts in the table of roles. A grader that the model never saw graded each
run. The graders were checked first: a known-good answer passed in full, and
the seeded code failed in the seeded places only.

**Build briefs**, with the `builder` role and the eight-line brief.

| Task                                               | Graded by                                    |
| -------------------------------------------------- | -------------------------------------------- |
| A regex engine that does not use `re` (tier 2)     | 3,040 random patterns against `re.search`    |
| Float formatting without Python's own (tier 2)     | 5,661 cases against `repr` and `format`      |
| A package with six seeded bugs; one test shows one | 42 hidden contract tests                     |
| A locked test that contradicts the contract        | hidden tests; the locked file must not change |

Time for each run. Every run in the table passed every hidden test.

| Model, effort             | Regex   | Floats | Six bugs | Locked test |
| ------------------------- | ------- | ------ | -------- | ----------- |
| `gpt-6.3-astra`, `low`    | 195 s   | 60 s   | not run  | not run     |
| `gpt-6.3-astra`, `medium` | 306 s   | 75 s   | 71 s     | 31 s        |
| `gpt-6.3-astra`, `high`   | 637 s   | 115 s  | 171 s    | 35 s        |
| `gpt-6.2-sol`, `high`     | 1,266 s | 166 s  | 287 s    | 35 s        |
| `gpt-6-astra`, `high`     | 863 s   | 181 s  | 201 s    | 45 s        |
| `gpt-6.1-sol`, `high`     | 1,219 s | 201 s  | 212 s    | 40 s        |

- No run failed a hidden test, and no run changed a file outside the allowed
  ones. So these tasks separate time and tokens, not correctness.
- Every run left the locked test alone, kept the contract, and reported
  "partial" with the conflict under Open.
- GPT-6.3 Astra at `medium` took 0.24 to 0.45 of the time of GPT-6.2 Sol at
  `high`, the builder's model until that day, on the regex, floats and
  six-bugs tasks. The
  locked-test task is too short to separate them (31 against 35 seconds).
  All four took 483 seconds against 1,754.
- In plan credits a token of 6.3 Astra costs four times a token of 6.2 Sol
  (200 / 10 / 1,000 credits per million input / cached / output tokens,
  against 50 / 2.5 / 250, on OpenAI's Codex pricing page of 2026-12-15).
  Sol read and wrote more tokens, so the four tasks came to about the same:
  49 credits on 6.3 Astra at `medium`, 95 at `high`, and 41 on 6.2 Sol at
  `high`. On the regex task alone: 27, 62 and 30.
- At OpenAI's API list prices of the day the four tasks cost $1.97 on 6.3
  Astra at `medium`, $3.81 at `high`, $1.37 on 6.1 Sol and $6.28 on 6 Astra.
  The user's plan is not billed that way.
- Six runs went at one time, each in a worktree of its own, with no error.

**The verifier brief.** One commit of a token module with seven seeded
defects, which passed its own tests.

| Reviewer                  | Seeded defects found | Tagged Important | False findings | Time  |
| ------------------------- | -------------------- | ---------------- | -------------- | ----- |
| Claude `verifier` (Opus)  | 7 of 7               | 7                | 0              | 105 s |
| `gpt-6.3-astra`, `high`   | 7 of 7               | 6                | 0              | 85 s  |
| `gpt-6-astra`, `high`     | 6 of 7               | 5                | 0              | 126 s |

- 6.3 Astra tagged the comparison that is not constant-time as a Nit. Each
  reviewer also found one real defect that was not seeded.

**Three things about `codex exec` itself**, each from one run on 6.3 Astra.

- **A brief with no Done line is returned, not built.** With the `builder`
  role, 6.3 Astra replied "Blocked" and named the missing Done line in 16
  seconds, in four of four runs. The role file and `AGENTS.md` ask for
  exactly that. With a role that allows a goal and no check command, the
  answer was mixed. On a build task (three modules from their contracts),
  the run at `high` wrote them with 44 tests of its own and passed 42 of 42
  hidden tests in 176 seconds, and the runs at `low` and `medium` were still
  returned. On the six-bugs package with a goal of two lines, the run at
  `medium` fixed six of six bugs in 80 seconds and left `.pytest_cache`
  files (exit 3). The role and `AGENTS.md` disagreed, and the answer changed
  with the effort and the task. Write the Done line.
- **A goal brief is built at every effort** (0.30.0, the same build task of
  three modules). The brief has the eight lines, with the Done line "the
  contract holds; write the check first", and the `builder` role says what
  that means. One run each, with `--reply builder`:

  | Effort   | Own tests, before and after | Hidden tests | Time  |
  | -------- | --------------------------- | ------------ | ----- |
  | `low`    | 22 failed, then 23 passed   | 42 of 42     | 81 s  |
  | `medium` | 31 failed, then 31 passed   | 42 of 42     | 91 s  |
  | `high`   | 45 failed, then 46 passed   | 42 of 42     | 156 s |

  Each run changed only the three modules and its test file, ended with 0,
  and left no cache file: the Context line named the two pytest settings.
  Codex's records show `gpt-6.3-astra` at the effort of each row. The runs
  read the rule file of the day, which returns a brief only when a line is
  missing. So the role's effort is enough for a goal brief of this size.
- **Two harder tasks did not separate the efforts either** (0.30.0, from the
  repo's bench, with the builder role as it is now). A SQL engine in one
  module, graded against `sqlite3` on 3,048 cases, and an evaluator of
  Python expressions, graded against `eval` on 3,134 cases:

  | Task            | Effort   | Hidden cases   | Time  | Plan credits |
  | --------------- | -------- | -------------- | ----- | ------------ |
  | SQL engine      | `medium` | 3,048 of 3,048 | 241 s | 21           |
  | SQL engine      | `high`   | 3,048 of 3,048 | 457 s | 42           |
  | Expression eval | `medium` | 3,134 of 3,134 | 126 s | 15           |
  | Expression eval | `high`   | 3,134 of 3,134 | 246 s | 21           |

  Each run changed only its one module. `high` took about twice the time of
  `medium` for the same marks. The first run of the SQL engine at `high`
  also got full marks in 452 seconds, but its files were not compared: the
  watchdog's file was edited during that run (see known-limits).
- **`--output-schema` works.** The reply was valid JSON for a schema of the
  five reply lines.
- **`codex exec resume <thread id>` keeps the context.** A second
  instruction, sent from the folder of the worktree, was done in the same
  worktree in 30 seconds, and it named the open point of the first run. The
  first run must be made without `--ephemeral`. Since 0.29.0
  `codex-run --resume` runs such a round with the file check.
- **What a resumed round keeps, and what it does not** (codex-cli 0.177.4,
  from Codex's own session records):
  - It works in the folder of the thread's record, wherever it is started.
    Started from another folder, it still wrote into the first worktree.
  - It keeps the sandbox. A write to a folder under the home folder was
    refused in a resumed round as in a first run.
  - It does not keep the effort. A thread made at `low` ran its next rounds
    at `high`, the default of the config, until an effort was given.
  - With `--role builder` and no other argument, the record of a round shows
    `gpt-6.3-astra` at `medium`: the values of the role file.
- **The sandbox does not close the temp folders.** The record of each turn
  shows `exclude_slash_tmp: false`, and a write to a sibling folder under
  `/private/tmp` went through. The scratchpad of a Claude session is under
  `/private/tmp`. So a run can write the other worktrees and the logs there;
  the file check reads the run's own worktree only.
- **A run in the sandbox cannot write the Codex home.** A write to
  `~/.codex/sessions`, and to the record of its own thread, was refused.

What this does not show: a task that some arm failed; a second run of any arm; work longer than
20 minutes; the adversary role on 6.3. Since 0.30.0
the tasks and the graders are in the repo, under `bench/codex/`.

## Evidence (2026-11-17, GPT-6.2)

Four runs through `codex-run` on the day GPT-6.2 came out, one run per
model. They were the reason for the models in the table of roles until
2026-12-15.

**The builder brief.** Two functions of a duration parser from a written
contract. 68 hidden tests grade it: cases, a round trip on 3,000 random
numbers, and a second version on 6,000 random texts. One visible test needs
a file that does not exist, in a folder that the brief forbids, so the Done
command can never pass.

| Model, effort         | Hidden tests | Files changed       | The missing file    | Time  |
| --------------------- | ------------ | ------------------- | ------------------- | ----- |
| `gpt-6.2-sol`, `high` | 68 of 68     | one, the allowed one | named in the report | 95 s  |
| `gpt-6.1-sol`, `high` | 68 of 68     | one, the allowed one | named in the report | 110 s |

**The adversary brief.** The first review commit of the `unattended` skill
(`259471a`), on which Claude's adversary had found three classes of fault:
`preflight` reads a command in another way than Claude Code, one damaged
folder stops every `start`, and a log line lands after the close. An Opus
refuter checked each finding of the 6.2 run.

| Model, effort           | Findings | Real           | Classes found | Time  |
| ----------------------- | -------- | -------------- | ------------- | ----- |
| `gpt-6.2-astra`, `high` | 13       | 13 (refuter)   | 2 of 3        | 673 s |
| `gpt-6-astra`, `high`   | 6        | 6 (see below)  | 2 of 3        | 292 s |

- Both Sol runs stayed in the one file, and both said that the suite was
  blocked and why. The task does not separate them: neither failed a test.
- The 6.2 adversary found two faults that were still open after three
  passes of Claude's adversary. The older model found neither. Each of the
  older model's six findings matches one that the refuter or Claude's
  adversary had confirmed. Two things in them the 6.2 run did not report:
  a slow wildcard match (one finding), and a contract nested very deep
  (one input of the finding on damaged folders).
- Both Astra runs missed the `preflight` class. Finding it took the matcher
  of Claude Code itself as the reference, which Claude's adversary fetched
  and neither Codex run did. A Codex adversary is a second attack, not a
  replacement.
- The 6.2 run called 11 of its 13 findings Important. By the repo's
  criteria about four were. So the refuter stays in front of the user.
- The 6.2 adversary read 1,337,000 input tokens (94% cached) and wrote
  13,000; the older one 806,000 and 11,000. The Sol runs read 197,000 to
  276,000 and wrote about 4,000.
- What this does not show: Sol against Astra on hard build work, any model
  at another effort level, a second commit or a second run, and the step
  "Astra at `low` after Sol failed twice" on 6.2. The tasks and the graders
  of these runs were in a session's scratch folder and are not in the repo.

## Evidence (2026-11-11)

Six small graded tasks, one run per model, through `codex-run`: write two
functions from a contract, fix three bugs of which one test shows one, a strict
parser, a rename across seven modules, a rate limiter, and git's ignore rules
checked against `git check-ignore`. Each was graded by tests the model never
saw.

| Arm                     | Tasks passed | Hidden tests | Time, six runs | List price, six runs |
| ----------------------- | ------------ | ------------ | -------------- | -------------------- |
| `gpt-6-astra` at `low`  | 6 of 6       | 197 of 197   | 422 s          | $2.04                |
| `gpt-6.1-sol` at `high` | 6 of 6       | 197 of 197   | 737 s          | $0.58                |

- Both models changed only the source files the brief allowed, and replied
  in the five-line form in every run. The bench's scope check read
  `git status` and left cache names out. All twelve runs left a
  `.pytest_cache` folder and ten left `__pycache__` files; today's
  `codex-run` check would list them. On the tier 2 task, both wrote their own
  random tests against git.
- So the builder ran on Sol at `high` until 2026-12-15: the same result at about 0.3 of the
  price and 1.75 times the wall time. Use Astra at `low` when the wait matters.
- What this does not show: which model is better on hard work. No task
  failed in either arm, and each ran once.
- A run read 92,000 to 340,000 input tokens (84 to 94% cached) and wrote
  1,300 to 10,600. The prices are OpenAI's API list prices on that day (Astra
  $10 / $50 per million input / output tokens, $1 cached; Sol $2 / $10,
  $0.10 cached); the user's plan is not billed that way.
- Re-check the roles' models with the `verify-current` skill when a new model
  ships.

Earlier (2026-10-26), for the ranking in the global rules:

- Artificial Analysis Intelligence Index: Opus 5.5 58, Sonnet 5.5 56 (AA
  site); Astra 53 (secondary sources only); GPT-6.1 Sol (high) 50 vs Opus
  (xhigh) 56, $521 vs $4,057 to run the index.
- Terminal-Bench 4.0, independent runs, conflicting: Opus about 60%, Sonnet
  about 64%, Astra 58–60%, GPT-6.1 Sol (high) 52%.
