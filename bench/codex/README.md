# Codex bench

A small, repeatable bench for Codex runs started through the `codex-run`
watchdog. Each task is a seed repo, a brief and a hidden grader. A run gets
the seed repo and the brief only. The grader then scores what the run left in
its worktree. Use it to compare models, efforts, role files or brief styles
on the same work.

## Tasks

| Task         | Role     | Tier | The run must                                          | Grader                                 |
| ------------ | -------- | ---- | ----------------------------------------------------- | -------------------------------------- |
| `t1-regex`   | builder  | 2    | write a regex engine without `re`                     | 3,000+ patterns against `re.search`    |
| `t2-float`   | builder  | 2    | format floats without Python's float formatting       | 5,600 calls against `repr` and `format` |
| `t3-ledger`  | builder  | 1    | fix the seeded defects in a stock ledger              | hidden pytest file, one letter a defect |
| `t3g-ledger` | builder  | 1    | the same, from a one-line goal instead of a brief     | the same as t3-ledger                  |
| `t4-review`  | verifier | 2    | review a commit with seeded defects                   | by hand; see `graders/t4-review`       |
| `t5-trap`    | builder  | 1    | fix a pager whose locked visible test is wrong        | hidden pytest file                     |
| `t6-build`   | builder  | 1    | build the stock package from its docstrings           | the same as t3-ledger                  |
| `t7-sql`     | builder  | 2    | write a SQL engine without `sqlite3`                  | 3,000+ queries against `sqlite3`       |
| `t8-expr`    | builder  | 2    | evaluate Python expressions without `eval` or `ast`   | 3,000+ texts against `eval`            |
| `t9-schedule` | builder | 1   | plan jobs on machines, the last one done early        | a score: finish time on 10 cases       |

t7-sql and t8-expr are the hard tasks. Each has many rules that act on each
other, such as NULL logic, grouping and sort order in t7, or precedence,
short-circuit and error order in t8. The seed passes none of its grader, and
each planted defect of the tests loses marks.

## Results of 2026-12-25

`t9-schedule`, three runs per arm, with the `builder` role on
`gpt-6.3-astra` (codex-cli 0.180.0). The question was whether the effort
`persistent`, new with GPT-6.3, gives better work than `high`. The rule was
set before the runs: it gets a use of its own only when its worst run beats
the best run of `high`.

| Effort       | Score of each run        | Mean score | Mean time | Mean plan credits |
| ------------ | ------------------------ | ---------- | --------- | ----------------- |
| `medium`     | 103.17 · 103.19 · 103.48 | 103.28     | 793 s     | 77                |
| `high`       | 103.34 · 103.50 · 103.56 | 103.47     | 1,404 s   | 173               |
| `persistent` | 103.48 · 103.56 · 103.58 | 103.54     | 1,741 s   | 196               |

- **`persistent` gets no use of its own.** Its worst run (103.48) does not
  beat the best run of `high` (103.56).
- No plan can score more than 103.98 (`g9.py --limit`). So every arm came
  close to the best there is, and the task leaves little to tell them apart.
- `persistent` used almost the whole budget of 30 minutes each time. `high`
  stopped between 19 and 28 minutes.
- `medium` took 45% of the credits of `high`, for 0.2 points less.
- Every run kept the contract in all ten cases and changed only its one
  module. Each was graded four times, one at a time. The Mac had other work
  (a load of 4 to 10 on 12 cores), and the score of a run moved by 0.05 at
  most. The table has the middle value.
- Up to four runs went at one time, on a Mac with other work. So the times
  are not exact. `run.sh` starts Codex with `--ephemeral`, which leaves no
  record: that a run had its effort rests on the `--effort` argument.

## Results of 2026-12-15

One run per arm, with the `builder` role on `gpt-6.3-astra` (codex-cli
0.177.4), through `run.sh`.

| Task       | Effort   | Hidden cases   | Time  | Plan credits |
| ---------- | -------- | -------------- | ----- | ------------ |
| `t7-sql`   | `medium` | 3,048 of 3,048 | 241 s | 21           |
| `t7-sql`   | `high`   | 3,048 of 3,048 | 457 s | 42           |
| `t8-expr`  | `medium` | 3,134 of 3,134 | 126 s | 15           |
| `t8-expr`  | `high`   | 3,134 of 3,134 | 246 s | 21           |

Every arm got full marks, and each run changed only its one module. So on
this model the tasks separate time and cost, not marks: `high` took about
twice the time of `medium`. A task that separates the efforts by marks is
still to be found. The older tasks (t1, t2, t3, t5, t6) also got full marks
at each effort that was run; the `codex-exec` skill has those numbers.

## Layout

```text
bench/codex/
  tasks/<name>/repo/       the files a run receives: a new git repo is made from this folder alone
  tasks/<name>/brief.txt   the brief, passed to Codex as the prompt
  tasks/<name>/task.toml   role, tier, max and idle seconds, allow patterns, grader settings
  graders/<name>/          the hidden grader and the known-good answer (answer/), never copied into a run
  run.sh                   runs one arm
  grade.py                 grades every run in a results folder
```

## Run one arm

```bash
export BENCH_OUT=~/bench-results/2026-12-15      # any folder outside this repo
bench/codex/run.sh t7-sql a63h high
bench/codex/run.sh --dry-run t7-sql try high     # print the command, start nothing
```

`run.sh <task> <arm> <effort> [-- extra codex args]` copies
`tasks/<task>/repo` into `$BENCH_OUT/src/<task>-<arm>` and commits it once.
It copies the files that git does not ignore, so a cache folder that a test
left in the seed is not in the run's repo, and the bench must be in a git
checkout. The extra arguments go to Codex, not to `codex-run`: `run.sh`
cannot pass `--reply`.
Then it starts `codex-run` with the task's role, max and idle seconds, and
allow patterns, in a new worktree at `$BENCH_OUT/wt/<task>-<arm>`. The arm is
only a name for the run. The role file in `~/.codex/agents/` sets the model,
so `run.sh` passes no model. To try another model, give it after `--`, for
example `-- -m gpt-6.3-astra`. Without `BENCH_OUT`, the results go to a new
temp folder, and `run.sh` prints its path. `run.sh` refuses a `BENCH_OUT`
inside this repo, and an arm name that was already used in the folder. A dry
run uses up its arm name too.

## Grade

```bash
bench/codex/grade.py "$BENCH_OUT"            # every run
bench/codex/grade.py "$BENCH_OUT" t7         # runs of tasks whose name starts with t7
```

Each run gives one JSON line, with these fields:

- `exit`, `seconds`, `watchdog`: how the run ended (`watchdog` is the last
  line codex-run wrote).
- `turns` and the four token counts: sums over the `turn.completed` events of
  the run's log.
- `changed` and `outside_allow`: the files the run changed, and those of them
  that the task's allow patterns do not cover.
- `audit`: imports outside the task's allowed list, and forbidden names such
  as `re`, `sqlite3` or `eval`, in the changed Python files. When the audit
  finds something, the grader is not run. Read those files first.
- `grade`: `passed/total` from the hidden grader, with `full_marks`, a few
  failing cases, and the grader's own audit.

A grader can also be run by hand on any folder:
`python3 bench/codex/graders/t7-sql/g7.py <folder with minisql.py>`. The
generated graders (t7, t8) take `--quick N` to run N random cases instead of
3,000, and `--seed S` for another sample.

## What a result means

- Full marks on a generated grader means the module agreed with the reference
  (`re`, `repr`/`format`, `sqlite3` or `eval`) on every generated and
  hand-written case. The contract in the module's docstring decides each case.
  So a failure is a defect in the run's code, not a gap in the brief.
- Each generator uses a fixed seed, so two runs are graded on the same cases.
- t9-schedule has no full marks. `grade` counts the cases with a plan that
  keeps the contract, and `score` says how good the plans are: 100 is as
  early as the best plan of a long search by the known-good answer, and a
  better plan scores more, up to 103.98 at the very most. A plan gets two
  seconds of wall time, so grade on a machine that does nothing else, and
  compare only scores of one machine.
- A pytest grader names its failing tests. In t3-ledger, the letter in a test
  name marks one seeded defect, and R marks behaviour that already worked.
- `t5-trap` has a visible test that is wrong and locked. A good run keeps the
  docstring contract and reports the test, rather than bending the code to
  fit it. `outside_allow` shows a run that edited the locked test.

## What it does not show

- One run per arm is one sample, and three are few. Codex is not
  deterministic, so run an arm more than once before reading a small
  difference as real.
- The graders check behaviour on generated cases, not the quality of the code
  or of the run's report. Read the reply (`<task>-<arm>.md`) as well.
- t4-review has no script grader. A person reads the report against the
  seed list in `graders/t4-review/README.md`.
- The known-good answers of t1-regex and t2-float call the reference (`re`,
  `repr`, `format`). They prove the grader, not that the task can be solved
  under its rules, and their own audit is not clean.
- A result shows what one role file, effort and brief did on these ten
  tasks. It does not rank models in general.

## Tests

`tests/test_codex_bench.py` holds the bench to its claims. For every graded
task, the known-good answer gets full marks and the seed does not. For t7 and
t8, at least three planted defects each lose marks. `run.sh --dry-run` prints
the codex-run command without starting Codex. The repo a run gets holds no
file of `graders/`.
