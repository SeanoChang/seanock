# Changelog

One entry per version of the harness. Each pull request into `dev` is one
version, with the date of the pull request. A version that reached `main` has
the tag `vX.Y.Z`. The number is in `VERSION`, and
[docs/architecture.md](docs/architecture.md) says how it moves. The newest
entry is first.

## 0.37.0 (2026-12-25)

Added:

- The bench task `t9-schedule`: plan jobs on machines, the last one done
  early. It has an open score in place of full marks. `g9.py --limit` prints
  the score that no plan can pass.
- `grade.py` shows the score of a run.
- The results of nine runs, three each at `medium`, `high` and `persistent`.

Changed:

- `codex-exec` names the effort `persistent` and says that it has no use
  here. The builder stays at `medium`.

Why: GPT-6.3 came with `persistent`, and the older tasks could not say
whether it helps, because every effort got full marks on them. The rule was
set before the runs: a use of its own only when its worst run beats the best
run of `high`. It does not (103.48 against 103.56), for 13% more credits and
24% more time.

## 0.36.0 (2026-12-25)

Added:

- The skill `finish-line`: five lines before a piece of work starts. Goal,
  Kind (`fixed`, `contract` or `judgment`), Score, Keep and Trap, the result
  that would look done but be wrong. The line may get stricter at any time;
  to loosen it, the report shows the old line, the new one and the reason.
- `bench/finish-line/`: the jobs, the graders and the results of the trial
  that decided about the rule. They work for another rule text too.

Changed:

- The rule `working.expectation`: before a build, show the finish line in
  five lines and go on. It said "restate the outcome I expect and the check
  that will prove it". Codex has the same rule with the meaning of the five
  lines. Its model table lost its padding to make room.
- A test holds the third try of the page-test store, and the note that a time
  limit such as `5m` turns itself off is gone: 0.34.0 refuses it.

Fixed:

- A test of the floor guard failed at random in CI. After a commit, git
  starts a clean-up of its own, which holds a lock file in `.git` for a
  moment. The test compared the whole folder and took that file for one the
  guard had touched. Four test files had this gap: floor guard, handoff, repo
  doctor and coach. The clean-up is now off in their repos.
- A page test of the sidebar failed at random in CI. It waited a fixed time
  after a scroll and read the page before the first frame was drawn. The 48
  waits in `test_kit.py` now also wait for two frames.

Why: the check that an agent names for itself can be too weak, and nothing
said what would look done but be wrong. In the trial the new rule gave a
better result in 9 of 12 pairs, which is just the bar set before it, for 18%
more output tokens. Three of the six jobs gained clearly. In the other three
the difference is too small to matter.

## 0.35.0 (2026-12-25)

Changed:

- CI runs its tests in two jobs side by side: `checks` (the review checks and
  `tests/`) and `hooks and skills` (the hooks and the three skill suites).
  Every step is the same as before. Only the second job installs the browser,
  because only its tests open pages.
- A test holds that each test file is run by exactly one step, and that every
  job, step and command line has one of a few plain forms. So a condition, a
  `|| true` or an option that leaves tests out fails it.

Why: the one job took 21 minutes on a normal machine and has a limit of 25.
On 2026-12-25 a slow machine passed the limit with every step green so far.

## 0.34.0 (2026-12-25)

Changed:

- `codex-run` gives Codex the effort of a role as `--effort`, a flag of the
  Codex CLI, in place of a `-c` value, a form Codex calls deprecated. A caller
  can pass `--effort` too, on a first run and in a fix round. The old form
  still works.
- `codex-exec`: the time limit of a run follows its brief. `--max` is twice
  the Budget plus five minutes. Codex is told to stop itself at twice the
  budget, so the watchdog acts only when that fails.
- `bench/codex/run.sh` passes the effort as `--effort`.

Fixed:

- `codex-run` refuses an `--idle` or a `--max` that is not a whole number of
  seconds. With `--max 30m` the run had no total limit.
- `codex-run` refuses a role file whose model or effort is empty or starts
  with a dash. An empty model left `-m` bare, and Codex ended with an error
  that did not name the role file.

Why: with one limit of 30 minutes, a task with a budget of an hour was
stopped inside its budget. And the effort of a role must keep working on the
day Codex drops the old form.

## 0.33.0 (2026-12-25)

Changed:

- The settings template no longer sets `CLAUDE_AUTOCOMPACT_PCT_OVERRIDE`. On
  the 1M models the override made the window 1M, so a session compacted near
  500K tokens. Claude Code's own point is near 400K.
- `autoMode.environment` is `"$defaults"` in place of a list that was made
  once and kept. That list had older text for some entries, and its "Trusted
  repo" line was written for a folder with no repo: "treat no local checkout
  as trusted by default". The default names the repo that the session started
  in and its remotes. The rules that block or allow an action do not change.

Why: both held back defaults that Claude Code has improved since.

## 0.32.0 (2026-12-25)

Changed:

- The model table (`delegate`) names Opus 5.6 and Sonnet 5.6. The lead runs
  Opus 5.6 at `high`; the `builder` worker stays at `medium`.
- The settings template saves `high` for Opus 5.6. Claude Code saves a level
  for each model version, so the entry for 5.5 did nothing for 5.6. The entry
  for 5.5 goes from `medium` to `high`, the level that the live file had.

Fixed:

- The price of a cold prompt cache in the status line, in the terminal and in
  the desktop mod: Opus 5.6 at $8 per million tokens (it showed $10), Fable
  5.2 at $16 ($20), and Haiku 5.5 at $0.20, or $1 above 100,000 tokens ($2).
- The page tests of `visual-artifacts` fetch each outside file (a font, a
  library) once for a run, with three tries, and then serve it from memory.
  Each browser test fetched them again, and one slow answer failed the whole
  CI run (twice on 2026-12-25).

Why: sessions moved to Opus 5.6, and the rules, the settings and the prices
still named the models before it.

## 0.31.0 (2026-12-23)

Added:

- Codex rules: one line points Codex to `~/.poseidon/docs.md` when it writes a
  document. Poseidon keeps that file: it says how to write Markdown and HTML
  that look right in Poseidon. The line needs Poseidon PR 73, and does nothing
  while the file is not there.

## 0.30.0 (2026-12-15)

Added:

- `bench/codex/`: the Codex bench is in the repo. Nine tasks, each a seed
  repo, a brief and a hidden grader; `run.sh` runs one arm through
  `codex-run`, `grade.py` grades a results folder. Two new hard tasks: a SQL
  engine graded against `sqlite3` and an evaluator of Python expressions
  graded against `eval`, each on more than 3,000 generated cases.
- A goal brief (`delegate`, rule `delegation.goal`): for a whole piece with
  a written contract and no check yet, the Done line reads "the contract
  holds; write the check first". The `builder` role, for Claude and for
  Codex, says what that means: write tests from the contract, see them
  fail, build until they pass, give the command under Evidence. Tier 0 and
  1 only.

Changed:

- `codex-exec`: a task with a contract and no check is no longer "not ready
  for Codex"; it goes as a goal brief. The evidence section has the runs of
  the goal brief at three efforts and of the two hard tasks.

Why: the tasks and graders of the bench were in a session's scratch folder,
so no later session could repeat a run. GPT-6.3 Astra built a three-module
package from its docstrings at every effort, tests first, so a brief need
not wait for the lead to write the check.

## 0.29.0 (2026-12-15)

Added:

- `codex-run --resume <thread id> --worktree <dir>`: a fix round. It sends
  one more instruction to the thread of an earlier run, in the worktree of
  that run, with the file check and `--allow` for the round. It starts only
  when Codex's own record shows the thread in that worktree with a sandbox.
- `codex-run --reply builder|review`: Codex answers in a JSON schema.
  `reply.schema.json` holds the five parts of a builder's report,
  `findings.schema.json` a verdict and a list of findings.
- After a run `codex-run` prints the id of the thread that the log names
  (`codex-run: thread <id>`). The codex args of a fix round are held to
  three options and the instruction.
- When a run with a role ends before its thread starts, `codex-run` says
  where to look: the role's settings go to Codex in a form it calls
  deprecated.
- A live test of the real Codex, run with `CODEX_LIVE=1`.

Fixed:

- `codex-run` hung when a run put a pipe in the place of its log: the watch
  loop opened the log to read its size. It reads the size with no open now.
- `codex-run` emptied the file behind a link that was at the path of its
  log, and waited for ever on a pipe there. It makes its log itself now: a
  link, a pipe or a folder at the path of `--log` ends with 2, and a plain
  file is removed and made again.
- A `codex-run` file that changes during a run (an edit, a branch switch) no
  longer breaks that run: the script is one function, read in full first.

Changed:

- `codex-exec`: the builder example asks for the JSON reply and no longer
  passes `--ephemeral`. A failed check is followed by one fix round on the
  same thread, then the task goes back to Claude.
- `codex-run --log` no longer takes a path that holds a link. Before, the
  events went to the file that the link led to.

Why: a second run after a failed check started from nothing and read the
code again. A resumed round kept the context and took 30 seconds in the run
of 2026-12-15, but `codex-run` could not check its files.

## 0.28.0 (2026-12-15)

Added:

- `visual-artifacts`: `Kit.mindmap(el, { nodes, links, look, layout, labels,
  depth, legend, walk, onFocus })`, a mind map whose lines say why. The
  root holds the one fact, each group has a hue and a letter badge, each
  leaf has a number, and every link is a labelled line: the word of the
  relation, the reason, and the condition. A click on a node or a label
  lights its path, dims the rest and fills a detail card; Prev, Next and
  the arrow keys walk the chain. Three looks (doodle, hand, clean), two
  layouts (to the right, two-sided), full or one-word labels, and all
  nodes or the groups only. The layout is a pure function from measured
  sizes to boxes, and `check()` reports any overlap, any box outside the
  map and the smallest font.
- `SKILL.md`: a row in "Pick the representation" and the kit reference.

## 0.27.0 (2026-12-15)

Changed:

- Every Codex role runs on `gpt-6.3-astra`: the `builder` at `medium`, the
  `verifier` and the `adversary` at `high`. The builder ran on `gpt-6.2-sol`
  at `high`, and the reviewers on the Astra of before.
- The rule table of the `delegate` skill has one Codex row, GPT-6.3 Astra,
  for checkable execution and for a second review. The Codex rule file and
  the `codex-exec` skill name that model and no other Codex model. A batch
  of mechanical items runs on it at `low`.
- `codex-exec`: the step "after two failures on Sol, run Astra once" is
  gone. The builder runs at `high` for tier 2 work and for the one retry
  after a failed check.
- `tests/test_codex_agents.py` fails when a rule, a role file or the
  instructions of `codex-exec` name a Sol model.

Added:

- `codex-exec`: a section "Evidence (2026-12-15, GPT-6.3 Astra)". Four
  build tasks and one review task, each graded by tests the model never saw,
  on GPT-6.3 Astra at three efforts, GPT-6.2 Sol, GPT-6.1 Sol and GPT-6
  Astra. It also records three facts about `codex exec`: a brief with no Done
  line is returned, `--output-schema` works, and `codex exec resume` keeps
  the context.

Why: GPT-6.3 Astra came out on 2026-12-11, and the user's words of
2026-12-15 are "for any sol use cases use gpt 6.3 astra". On the build tasks
it passed every hidden test at `medium`, in 0.28 of the time of GPT-6.2 Sol
at `high`, for about 1.2 times the plan credits. On the review task it found
seven of seven seeded defects with no false finding.

## 0.26.0 (2026-12-15)

Added:

- `visual-artifacts`: `Kit.strip(el, { rows, cached, label, each, hues })`,
  a walk as a strip of blocks. Under the name of each stop sit the blocks
  that the walk touches there, read left to right. A block costs one read
  the first time and none when it is in the cache; the kit counts, so the
  page gives no numbers. At rest the whole walk and its count show. Play
  replays it one block at a time, and pointing at a block, or focusing it,
  says why it is there. The kind of a block is written in it, and a block
  in the cache is dashed and says "cached", so no state depends on colour.
  It returns `{ play(), stop(), show(i), reads, cells }`.
- `SKILL.md`: the rule that a mechanism that is not code is a strip or a
  board, never pseudocode; a row in "Pick the representation"; the kit
  reference; one more form under "Do not repeat".

Fixed:

- `SKILL.md` said that `Kit.quiz` is for Learn only. It is for Learn and
  Study.

## 0.25.0 (2026-12-15)

Added:

- `visual-artifacts`: the Study format (`va:format` `study`), a review page
  for an exam or a course. `templates/study.src.html` is the starting page
  and `references/study.md` says how to write one: a section for each
  lecture that opens with its words and then ruled rows, a table to compare,
  a gap list by risk, and a quiz at the end. Every section sets `data-kind`
  and `data-hue` for the contents bar.
- Two parts in `claude.css`. `dl.halves` in a `.note` puts the terms two by
  two when the note is 900 px or wider ("Words first"). `dl.rows.gaps` is
  the gap list: the name and its evidence on the left, what to study on the
  right, under a `p.group-head` with a meter of three cells and the level in
  words.
- `render_check.py`: `study` is a format. A study page with no quiz is an
  error (`study-no-question`). It keeps the math rules of a Learn page, may
  open with a note or rows, and needs no check in each section. On a quick,
  guide, learn or study page, three or more text cards in one row get a
  warning (`card-row`), in the browser pass.
- `SKILL.md`: Study in both format tables and in the lint list.

## 0.24.0 (2026-12-15)

Added:

- A workflow, `.github/workflows/pr-text.yml`, reads the title, the
  description and the message of each commit of a pull request. It fails
  when a line is an agent's footer or trailer: a co-author or session
  trailer, a "generated by" line, the marker comment and the "requested by"
  line that a project thread adds, or a link to a session. It runs again when
  the title or the description changes.
- `.github/scripts/pr_text_check.py`, the script of that workflow. It ends
  with 2, not with 0, when a text could not be read.
- `.claude/settings.json` in the repo, with the `attribution` key of the
  settings template. A session in the cloud reads this file and not the
  user's own settings.

Changed:

- The forms of attribution are written once, in the script.
  `tests/test_attribution.py` reads them from there. Three forms are new: the
  marker comment, the "requested by" line and the "generated by" line.

Why: the settings key stops these lines on the user's machine only. On
2026-12-15 three open pull requests that cloud sessions had made carried
them.

## 0.23.0 (2026-12-15)

Changed:

- `visual-artifacts`: a docs page (`Kit.docs`) is one column. Every block in
  a section has the same width: 780 px centred in narrow mode, the whole room
  beside the sidebar in wide mode. The reader switches with Narrow / Wide at
  the foot of the sidebar, and the choice is kept (`va-width`). A block has
  no width of its own, because `.doc-page` sets `--measure`, `--wide` and
  `--measure-math` to `none`.
- The contents bar. The outline of the section on screen (its `h2`, `h3`,
  figure and "Go deeper" titles and any `[data-toc]` label) opens under its
  sidebar link, indented, two depths at most, and the heading on screen is
  marked. The right "In this section" rail is removed; `aside.docs-rail` in
  an older page is emptied and hidden. On a `.doc-page`, `data-kind` sets
  the icon of its link (`questions`, `table`, `plan`, `words`, `gaps`,
  `lecture`, `steps`, `map`) and `data-hue` its colour; the current link
  takes the fill of that hue. `docs()` also returns `refresh()`.
- The guide, learn and plan templates no longer hold `aside.docs-rail`.
- A section that holds a `.trace` no longer has a width of its own; it
  follows the column like every other section.
- The sidebar is a scroll view inside the window in both of its forms. The
  phone drawer now has the height of the window and scrolls (it took the
  height of its content, which the outline can make longer than the
  window), and it opens with the marked line on screen.
- `SKILL.md`, `references/learn.md` and `references/guide.md`: the outline
  as the one exception to "No staircases", the current link in the hue of
  its section, and the rule "One column, two widths".

Fixed:

- `Kit.quiz`: a root with no id gets one, so two quizzes on a page do not
  share ids; a `mark` that is not a string no longer throws; focus moves to
  the verdict after Check; each card has a `data-toc` label, so the outline
  of a docs page lists the questions. In wide mode short options sit two by
  two.

## 0.22.0 (2026-12-15)

Added:

- `visual-artifacts`: `Kit.quiz(root, { questions })`, review questions that
  are hard to guess. Each question is a bordered card in the hue of its
  topic, with one box for each option. The reader picks an option and says
  how sure they are on a scale of four cells, then checks. After the check
  each option says what it is, with an icon and words: the true option, and
  under every wrong option the belief that leads to it. A verdict gives the
  rule. A miss, and a right answer below "fairly sure", go to a redo list
  under the questions; the miss the reader was most sure of comes first.
  `redo()` and `state()` give the page the same data, and each check fires
  `va:quiz`.
- `render_check.py` reads the questions of a quiz from the rendered page. A
  wrong option with no belief or no reason is an error (`option-no-belief`),
  and so is a question without exactly one true option, or whose true option
  has no reason (`quiz-answer`). The warnings `options-uneven` and
  `answer-position` now cover a quiz too. A guide or quick page that holds a
  quiz gets `format-question`.
- `SKILL.md`: the rules for writing the options of a question, a row in
  "Pick the representation", the kit reference, and two more forms under
  "Do not repeat".
- The source is the sample page that Sean judged on 2026-12-14 and
  2026-12-15: "MCs are a bit too easy to guess", "i still want borders
  wrapped sometimes", and the confidence choice "can be like scale".

## 0.21.0 (2026-12-15)

Added:

- `visual-artifacts`: six topic hues (blue, orange, teal, yellow, slate,
  violet). `data-hue` on a section, a block or a `tbody` gives everything
  inside a fill, a line and an ink. A block with no hue is neutral. Text in
  the ink of a hue passes 4.5:1 on its fill and on the page, in light and
  dark; a test holds that.
- `visual-artifacts`: the marker. `mark` is a highlighter band under bold
  text, for the few words that carry the point.
- `visual-artifacts`: `.note`, a tinted block with a full outline, for
  traps, the words to know and an answer.
- `visual-artifacts`: the method of an API route in inline code takes its
  own colour (GET blue, POST teal, PUT yellow, PATCH violet, DELETE
  orange). `Kit.init` wraps it; code in a block is not touched.
- `visual-artifacts`: `.rows` and `.rows.terms`, ruled rows with a label
  column, for an opener (problem, parts, cost), a list of terms and a list
  of gaps. `.cells` and `.group-head` draw a level meter over a group.

Changed:

- `visual-artifacts`: a table sits in one bordered box with one rule, under
  its heads. Every second row has a band, and so has the row under the
  pointer. The text is 17 px, up from 14 px. `tr.grp` heads a group,
  `td.quiet` is a quiet column, `.dense` keeps the small size for many
  columns of data, and `.fold` turns each row into a labelled block on a
  phone. The label of a cell is the head of its real column, also where a
  cell spans columns or rows or the head has two rows; a test compares the
  labels of 120 random tables with the browser's own table layout.
- `visual-artifacts`: the chosen option of a decision record has the tint
  of a key idea and a bar. Its grey fill was the fill of a band and of a
  hovered row.
- `visual-artifacts`: the toned callouts (`.key`, `.info`, `.warn`) have a
  fill and a full outline, as a note has.
- `SKILL.md` names the two colour sets (data series and topic hues), has a
  "Blocks" section with the markup of each block, and lists five more forms
  under "Do not repeat".
- The source is a sample page that Sean judged part by part on 2026-12-14
  and 2026-12-15. He found the old pages hard to study from: too little
  colour, prose in small table cells, three text cards in a row, and a trap
  list that read as a footnote.

## 0.20.0 (2026-12-09)

Changed:

- `verifier.md` and `adversary.md`: for each Important finding, the report
  names the bug class and says where else that cause can occur, the places
  checked and the places not checked. The Codex forms of both carry the
  same text.
- `review-merge`: a fix is a change of its own. It gets the test that fails
  first, a search for the cause in other places, and its own check, before
  the reviewer is resumed.
- `delegate`: the `Files:` line of a brief names also the tests, the
  checkers and the built files that the change must update.
- The source is one month of transcripts: about half of the Important
  findings of failed re-checks were defects that a fix brought in, and 11 of
  16 builder reports that ended partial or blocked stopped at a file the
  brief did not name. Both new rules are lines that only Claude loads.

## 0.19.0 (2026-12-09)

Changed:

- The rules for review rounds, pull requests and merges, and the rules for
  delegation, load on demand. They moved, word for word, from `CLAUDE.md`
  to two skills: `review-merge` and `delegate`. `CLAUDE.md` keeps the tier
  table and one line for each skill that says when to load it. A session
  now loads 10,138 characters of global rules, where it loaded 16,428.
- Run `./install.sh` after this version is checked out. It links the two new
  skills into `~/.claude/skills/`. Without the links, `CLAUDE.md` names two
  skills that a session cannot load, and only the merge gate checks a merge.
- Six rules that stayed got a short reason: why the outcome is restated, why
  work goes on between checkpoints, why the design gate comes first, why a
  stub is not allowed, why only outer boundaries are mocked, and why a
  refuter reads each finding. Five of them are lines that only Claude loads
  (`<rule>.why`), so the Codex file did not grow.
- The Codex file `AGENTS.md` still holds every rule, each word for word as
  before. The build reads the rules from three files now, and stops when a
  name is in two of them.
- Decision 0009 records the move and replaces decision 0001.

Fixed:

- The build reads a skill's frontmatter as Claude Code does: the block ends
  at the first `---` after line 1. A skill file where that is not a line of
  its own stops the build, and a test holds the same for every skill.

Added:

- Three live tests (`RULES_ON_DEMAND_LIVE=1`, off by default): a session
  that is asked to merge loads `review-merge` before it writes the steps,
  a session that is asked to hand work over loads `delegate` before it
  writes the brief, and a control with no skills writes neither.

## 0.18.0 (2026-12-09)

Added:

- `review-checks.py`, one command that runs the floor guard and the comment
  check and ends with one line: `review-checks: floor=<status>
  comments=<status> sha=<commit>`. A status is `clean`, `hits`, `not-run`, or
  for the comment check `no-base`. A result needs the exit code of a check
  and the check's own last line. The command exits 2 when a check did not
  run, and 0 otherwise: a hit is for a reviewer to judge.
- CI runs the command on each pull request, through
  `.github/scripts/review_checks_ci.sh`, with the three scripts of the base
  branch, so a pull request cannot change the check that reads it. The job
  fails when a check did not run. Hits show in the log and in the run
  summary. The checkout now fetches the whole history, for the base branch.

Changed:

- `verifier.md`: steps 8 and 9 (40 lines on how to run two scripts and read
  an exit code and a last line for each) are one step 8 of 29 lines. The
  verifier runs `review-checks.py` and reads its last line. What each status
  means for the verdict did not change: no floor guard result is unverified,
  a comment hit is advice, and only the goal explains a floor hit.
- Run `./install.sh` after this version is checked out. It links the new
  `review-checks.py` into `~/.claude/hooks/`. Without the link the verifier
  finds no such file, and every verdict is unverified.

## 0.17.0 (2026-12-09)

Fixed:

- The settings template saves an effort level for Fable 5.2 (`high`, as the
  model table in `CLAUDE.md` says). It had an entry for Fable 5.1 only, and an
  entry for another version does not apply. The top-level `effortLevel` is no
  fallback either: in the user settings file Claude Code ignores it for the
  5.5 models and Fable 5.2. So a fresh install ran a Fable 5.2 session at the
  model's own default, `medium`.

Added:

- `tests/test_settings_models.py`: each model that can lead a session has
  the effort level of the model table in the template, the default model for
  subagents is Sonnet, and the template does not force that default over the
  `model` of a worker file.

## 0.16.0 (2026-11-20)

Added:

- Two hooks for the `unattended` skill, as one command of its script:
  `contract.py hook --event stop|permission`. The settings template starts
  them for each stop and each permission prompt. They act only for a
  session with an open run.
- **Stop.** A stop is refused with the next task while tasks are left and
  the time is not up. With no task left, or at the time limit, one stop is
  refused so that the session closes the run. A stop passes when a wake-up
  is scheduled. After three refusals with no log line of the session
  between them, the hook writes `released` and lets the session stop.
- **Permission prompt.** While the run is open, a permission prompt is
  denied, for every tool, with a message that tells the session to log the
  step as skipped. So a command of a task that `preflight` wrongly called
  `allowed` is denied at its prompt, and does not hold the session all
  night. One kind of prompt is left as it is: one for a shell command that
  starts this script (`python3 [-I] <the script> ...`), or a session could
  not close its run. Such a prompt still waits for the user.
- The report of `close` names each prompt that was denied and says when
  the session was let go.

Changed:

- `preflight` judges what a session types of the script when the user may
  be gone (`start`, `status`, `log`, `close`) with the commands of the
  plan, because a prompt for it is not denied by the hook and would stop a
  run. It reads from the plan how the session starts the script. For
  `start`, `log` and `close` it judges no list of lines: the line is
  `allowed` only when one allow rule covers every command that starts so,
  and no deny or ask rule can cover one of them by the fixed text that the
  rule begins with. A deny or ask rule that holds for a line only by the
  words of its text is not seen. The skill text names the rule to add.
  These lines are a best effort, as every line of `preflight`.

A hook does not fail: on a fault it prints nothing and ends with exit 0,
and Claude Code does what it does with no hook.

Three more live tests (`UNATTENDED_LIVE=1`, not in CI): a real prompt that
the hook denies, a session that stops after the first task with no hooks,
and the same session with the hooks, which is sent back and finishes.

## 0.15.0 (2026-11-17)

Added:

- The `unattended` skill, for a plan that runs while the user is away.
  Before the user leaves, the session asks every approval in one dialog and
  writes a contract: the tasks with their checks, the approvals as the user
  gave them, and a time limit (8 hours when none is named). During the run
  it logs each task that is done, each step that is blocked with what it
  needs from the user, and each decision. It does not wait for the user. At
  the end, `close` builds the report (Blocked on me, Changed, Found) from
  the log.
- `contract.py`, the script of the skill: `preflight`, `start`, `log`,
  `status`, `close` and `prune`. A run belongs to a session, and its two
  files are in `~/.claude/unattended/<session>/<start time>/`. Nothing is
  written into a project. The contract is written one time and the log only
  grows; the state of a task is read from the log.
- `preflight` names each shell command of the plan that an allow rule of
  the settings does not cover, by the wildcard rules of the Claude Code
  permissions page. Only `allowed` is a pass. A rule that allows is read
  narrowly and a rule that stops (deny, ask) widely, and a command that is
  not plain words (one with a quote, an operator, a wildcard or a variable)
  is `unsure`, so that a doubt does not end as `allowed`. It is advice,
  and a best effort: Claude Code has checks that no rule overrides, and it
  reads some rules more widely than this script. So it can still ask for a
  command that `preflight` calls `allowed`, or refuse it.
- `start` removes runs that ended more than 14 days ago, and `prune` does
  the same on request. A run is taken out of its session in one step, so a
  command that reads at the same time sees the whole run or no run.

A live test (`UNATTENDED_LIVE=1`, not in CI) gives a session three tasks, of
which the second needs a command that is not allowed. It passes when the
log holds the first and the third as done and the second as skipped with
what it needs, the run is closed, and the report names the blocked step.

Not in this version: a Stop hook that keeps a run going while tasks are
left. It is the next pull request.

## 0.14.0 (2026-11-17)

Changed:

- The Codex roles run on the GPT-6.2 models: `builder` on `gpt-6.2-sol`,
  `verifier` and `adversary` on `gpt-6.2-astra`, each at `high` as before.
  The model table of `CLAUDE.md`, the Codex model table and the
  `codex-exec` skill name the new models.
- `codex-exec`: a new evidence section with four runs of 2026-11-17. On one
  builder brief `gpt-6.2-sol` and `gpt-6.1-sol` gave the same result (68 of
  68 hidden tests, one file changed, the blocker reported). On one
  adversary brief with known faults `gpt-6.2-astra` reported 13 findings,
  all real by an Opus refuter, against 6 for `gpt-6-astra`.

Not changed: which work goes to which model, and the ranking. One run per
model on two tasks does not move either.

## 0.13.0 (2026-11-17)

Changed:

- `visual-artifacts`: a name in capitals right before `(` is a function and
  shows blue, as other function names do: `BFS(G, s)`, `COUNT(*)`, a C
  macro. In pseudocode the name may have hyphens, so each part of
  `MERGE-SORT(A, p, r)` is blue. Capitals with no `(` stay orange (`NIL`,
  `INFINITY`, `LW`). In 0.12.0 a procedure in capitals showed orange, as a
  constant, and `READ(x)` was the example of that; it is blue now.

Fixed:

- Pseudocode: a line of prose got keyword colour on its small words (`add v
  to the set of visited nodes` had `to`, `set` and `of` in purple). `each`,
  `in`, `of`, `to`, `downto`, `by`, `from`, `step`, `and`, `or`, `not` and
  `is` are now keywords only after another keyword on the line, and `let`,
  `set`, `end`, `begin`, `loop`, `repeat`, `do` and `then` only as the
  first word of a line (`do` and `then` also after a keyword).
- Go: a short name in capitals (`ID`, `URL`, `DB`) showed orange as a
  constant. Go writes fields and types this way, so there a name in
  capitals is a constant only with four letters or more, or an underscore
  (`SIGTERM`, `O_RDONLY`).

## 0.12.0 (2026-11-17)

Changed:

- `visual-artifacts`: code colours more of what a reader looks for. A name
  right before `(` is a function and shows blue, where it is defined and
  where it is called. An all-caps name of two or more letters (`MAX_N`,
  `READ`, `LW`) is a constant and shows orange, as numbers do. Strings move
  from blue to teal; their quotes still mark them.
- `visual-artifacts`: pseudocode has a language, `pseudo` (also
  `pseudocode`, `algo`). Its control words (`if`, `for each`, `return`,
  `while`, ...) match in any case, `//`, `#` and `▷` start a comment, and an
  apostrophe in prose (`don't`) opens no string. `Kit.trace` with no `lang`
  colours its code as pseudocode; `lang: 'text'` keeps it plain.

Fixed:

- `Kit.trace` with no `lang` showed its code with no colour at all, so the
  pseudocode of a step-through read as one gray block.

## 0.11.0 (2026-11-17)

Changed:

- `handoff`: the note has a folder of its own. `frame` writes
  `.claude/handoff/note.md` and keeps the last note as
  `.claude/handoff/prev.md`. It makes the folder with a `.gitignore` of one
  line, `*`, so the folder ignores itself, and it no longer writes into the
  exclude file of the repo. The script reads, writes and renames every file
  through the folder that it opened one time, with no link followed.
  Both commands end with exit 2 when git tracks a file in the folder (under
  any letter case), when git finds another repo from inside `.claude` or
  the folder than from the top of the work tree (another git folder, or
  another top), and when the folder holds files of the user and is not one
  that `frame` made.

Fixed:

- `handoff` of 0.8.0 wrote three names into `.git/info/exclude`, which all
  work trees of a repo share. A file of the user with one of those names in
  another work tree (`.claude/handoff.md`, or `HANDOFF.md` on a Mac) was
  gone from `git status`, and `git worktree remove` then deleted it with no
  warning. A test holds the case for six names; four of them fail on the
  script of 0.8.0.

A note that 0.8.0 wrote at `.claude/handoff.md` is not read and not moved,
and the lines of 0.8.0 in an exclude file stay. 0.8.0 was in no release.

## 0.10.0 (2026-11-17)

Added:

- Two live tests of the reference rule on a reviewer, behind
  `REFERENCE_RULE_LIVE=1`, which now starts five sessions. A session with
  the verifier's instructions gets a page that was built with two parts of
  the prototype dropped. Without the rule it does not fail the page; with
  the rule its verdict is "fail" and it names both parts. The page is one a
  real session built before the rule, kept in `tests/reference_fixture.py`.
  In 15 runs before the first review, 0 of 9 reviewers failed the page
  without the rule and 6 of 6 failed it with the rule.

Changed:

- `docs/known-limits.md`, on reference builds: the counts of the reviewer
  runs, and why the instructions of the builder and the verifier stay as
  they are. One sentence from the review of 0.9.0 is corrected: a list of
  parts that misses a view "can pass" the check, not "passes" it.

## 0.9.0 (2026-11-17)

Added:

- A rule for reference builds, in `config/claude/CLAUDE.md` and in both
  modes of the Codex file. When Sean points at a prototype, a design or a
  screenshot, or says "exactly as", that reference is the spec. The agent
  lists its parts first. Each part ends built, as an empty state when its
  data does not exist yet, or cut with his yes. No other rule gives leave to
  cut a part, and an agent with a brief builds the rest and reports the part.
  An approved design goes into the plan as a build task, a part that needs
  tier 2 review gets its own task, a brief hands over the reference itself,
  and the report starts with what is missing. The source is a measured
  session: twice in it, an agent built its own summary of an approved
  prototype and left out the parts the app had no data for, with no word of
  the cuts in its report. `tests/test_reference_rule.py` pins the sentences
  and has three live sessions behind `REFERENCE_RULE_LIVE=1`.

Changed:

- Unattended mode: after a blocked step the agent takes the next task in the
  plan. When the plan has none, it ends the run and does not pick work of
  its own. In the same session, an agent with its task blocked started a
  refactor that nobody had asked for.
- The size caps of the two rules files are raised for the new rule: the
  Claude file from 15,650 to 16,450 characters and from 230 to 241 lines,
  the Codex file from 16,000 to 16,384 bytes.

## 0.8.0 (2026-11-15)

Added:

- `handoff`, a skill that writes a resume note for the work in a work tree,
  and that starts a session from such a note. Its script `handoff.py frame`
  writes `.claude/handoff.md` with what git knows (the branch, the commit,
  each file that is not committed) and the empty parts of the hand-off
  outline of `writing-markdown-docs`. The agent writes the parts.
  `handoff.py check` lists what the note lacks (a part with no text, no open
  next action, a first action with no command, a path of the tree that is
  gone) and where the tree is no longer as the note says (another commit,
  another branch, other changes). It exits 0 with `handoff: ok`, 1 with a
  summary, and 2 when it could not finish. Git does not see the note: the
  script adds its name to the repo's exclude file. The fact block ends with
  a check value, so a block that was changed by hand is an error and the
  way from a stale note to `ok` is a new `frame`. One `frame` at a time
  works in `.claude/`. `frame` moves and replaces only a note that `frame`
  wrote, and both commands refuse a note that git tracks (in any letter
  case), a note behind a link, and a `.claude` that is a repo of its own.
  The list of changes is the one of `git status`, and the settings of the
  repo for new files, renames and submodules do not change it. The commands of the skill text start Python in
  isolated mode, so no file of the work tree is loaded as a module. A note
  carries no approval, and the skill commits and pushes nothing.

## 0.7.0 (2026-11-15)

Changed:

- `docs/known-limits.md`, on `maintain-verify-skill`: the point on a lookup
  path of the caller that leads into the project is corrected after the
  last review round of 0.6.0. It names two more files that load through an
  empty or relative entry of `PYTHONPATH` (`__future__.py` and
  `sitecustomize.py`). It no longer says that every Python script in that
  folder loads them. It says that only a start that is isolated from
  outside (`python3 -I`) covers that way, and what the fix for `PATH` has
  to test. No code changed.

## 0.6.0 (2026-11-15)

Added:

- `maintain-verify-skill`, a skill that keeps a project's verify skill true
  to the project. Its script `drift.py check` lists where the skill no
  longer fits: a path of the feature map that matches no tracked file,
  tracked files that no feature covers, a map that the current runner
  refuses, a gap that the runner's doctor finds, a step or a build that
  fails in a real run of the runner, and a runner copy that is not the
  current runner. The runner itself is asked at each stage, and the copy is
  started only when it is the current runner, byte for byte, and in
  Python's isolated mode, so no module beside it is loaded.
  `drift.py bump` replaces the runner copy, and refuses when the map is for
  another runner number. The skill text says what to do with each finding.
  A failed step is first a finding about the app: a step changes only when
  the step is shown to be wrong, and it is never weakened to get a pass.

Changed:

- `docs/known-limits.md` also gets the points that the last review rounds
  of `merge-follow-up` and `setup-repo` left open. They are in the lists
  "Minor" of those two sections.

## 0.5.0 (2026-11-15)

Added:

- `comment-check.py`, a command beside the floor guard. It reads the
  committed diff against a base and lists each comment block whose code
  changed while no line of the comment did: `stale-comment <path>:<line>
  <text>`. It reads line comments (`#` and `//`) in the common languages,
  runs no program that a repo's settings name, and exits 0 when clean, 1
  with hits, and 2 when it could not finish. The verifier runs it on each
  change (step 9 of its text). A hit is advice: a comment that still holds
  is no finding, a comment that is now false is a Nit, and it is Important
  only when a reader who trusts it would use the code wrongly. A check that
  did not run goes under "Not covered" and changes no verdict.

## 0.4.0 (2026-11-15)

Changed:

- Every pull request into `dev` is a version of its own. It raises the middle
  number of `VERSION` by one, adds its entry here with its date, and has a
  title that starts with the number, such as `0.4.0: One version per pull
  request`. Before, the number changed once per release, and the pull
  requests of a release shared one entry; 0.3.0 below is the last entry of
  that kind. A release to `main` changes no number: `main` gets the number
  that `dev` holds, and that number gets the tag. Two tests hold the
  changelog to the rule: each entry has a date, and each entry is the next
  number after the one below it.

## 0.3.0 (2026-11-15)

Added:

- `create-verify-skill`, a skill that only you start. It writes a verify
  skill into a project: a feature map (`features.json`), a runner (`verify`)
  that builds the app and runs the steps of each feature in a fresh temp
  folder, and a short skill file that tells an agent how to run it and how to
  read the result. The runner keeps the output of every step in
  `.verify/runs/` and names the commit that it ran on. It exits 0 on a pass,
  1 when a step failed or could not start, and 2 when the run could not
  finish, and a result counts only with the runner's own last line. This
  version runs command-line steps only. What it does not do is in
  `docs/known-limits.md`.
- `merge-follow-up`, a skill for the steps after a merge. Its script
  `pr-state.py` reads your pull requests with `gh` and reports what changed
  since the session last looked: a merge, a close, a failed check, and the
  open pull requests that are now behind their base. It only reads, and it
  refuses any other `gh` call. Each session gets each event once. The skill
  then rebases the session's own task branches, reinstalls once for all
  sessions, and takes the next task. It never merges, and it never rebases
  or pushes a branch that takes pull requests: the script marks those
  (`shared_head`). A branch name that is not a plain name is held back, so
  it cannot reach a command. For a release that was merged as one commit
  with one parent, it prepares the commit that joins the two histories
  again and hands you the push.
- `setup-repo`, a skill that prepares a repo for the rules in `CLAUDE.md`.
  Its script `repo-doctor.py` only reads. It lists eight things as `ok`,
  `gap` or `unknown`: an integration branch, a workflow that runs the tests,
  a workflow that runs a lint or type check, a root map that names the
  build, test, lint and install commands, `REVIEW.md`, the comment rule in
  the root map, the rule table, and a verify skill. The skill then fills the
  gaps that are the agent's to fill: the workflow in a pull request of its
  own at tier 2, and the four text gaps in one pull request. The first
  workflow of a repo is merged by you, and so is the choice of the paths in
  `REVIEW.md`. The script prints no text from the repo, only fixed words and
  counts.
- `correct`, a skill that only you start. It turns a correction that you
  gave more than once into a rule that code holds up. Its script `rules.py`
  lists candidates from the repo (reverts, files that were fixed again and
  again) and from your prompt history for the project. A line in which
  anything looks like a secret is held back whole, and the pasted content of
  a prompt is never read. The rules of a project are one table,
  `.claude/rules.json`: each row names the rule, the layer that holds it,
  and the file that fails when the rule is broken. `rules.py check` lists
  each rule that nothing holds up, and `rules.py table` writes the table
  that you read, `.claude/rules.md`.

Removed:

- `scaffold-docs`. It wrote a `CLAUDE.md` into each folder and a changelog
  of the tree, and those files went out of date with each change.
  `setup-repo` writes one root map in its place. `orient` stays and reads
  that map. A copy that is already linked into `~/.claude/skills` is not
  removed by the installer.

Fixed:

- `floor-guard.py` no longer follows a `core.worktree` setting to another
  folder. When that folder was another repo, the guard read it and printed
  `floor-guard: clean` for a tree that had lost a test. Now the top of the
  work tree that git names must be the folder that holds the `.git` of the
  tree you named; anything else ends the run with exit 2. A submodule
  checkout and a linked work tree are read as before.

## 0.2.0 (2026-11-14)

Added:

- `floor-guard.py`, a command that flags a change that lowers the quality
  bar. It compares the working tree with the merge base of the base branch
  and reports six kinds of change: a deleted test, a test moved to where no
  runner collects it, a new skip marker, a new lint or type suppression,
  fewer assertion lines in a test file, and a workflow step that may now fail
  silently. It exits 0 when clean, 1 with findings, and 2 when it could not
  finish, so a run that failed never reads as clean. The verifier runs it on
  each change it checks: a hit that the stated goal does not ask for fails the
  change. What it does not see is in `docs/known-limits.md`.

Changed:

- Claude Code adds no attribution to commits and pull request descriptions.
  The settings template sets `attribution` with an empty `commit` and `pr`
  and no session link. Before, only the rule "No AI attribution" in
  `CLAUDE.md` stood against the trailer that Claude Code adds by default, and
  a session could miss it. The rule stays, for Codex and other agents. A
  machine gets the key when `install.sh` renders the template again.
- The skills `tui-design` and `ccdash-analysis` are removed. The harness
  keeps the skills of the development cycle, and these two were for one kind
  of product and one tool. The installer does not remove a link whose source
  is gone, so on a machine that installed them, delete
  `~/.claude/skills/tui-design` and `~/.claude/skills/ccdash-analysis` by
  hand.
- Two working rules in `CLAUDE.md`. Checkpoints: you say where you review, and
  between those points the agent does not stop to ask about reversible work;
  it decides, reports the decision and goes on. The standing checkpoints are
  the design gate, a release PR and everything under Safety. The design gate:
  before the code of something new, the agent shows one page with the data
  shapes, the interfaces as signatures with empty bodies, and what the
  concurrent actors share, and waits. A fix that failed three times now ends
  in a question; two failures still mean "question the diagnosis". A question
  or a thought said out loud still gets an assessment, not a build. The size
  cap of the rules file went from 15,100 to 15,650 characters for this.

Fixed:

- `codex-run --worktree` refuses a folder argument in the codex args in every
  spelling. Before, only `-C <dir>`, `--cd <dir>` and `--cd=<dir>` were seen,
  and `-C<dir>` went on to Codex. The rule is wide on purpose: a word that
  starts with one dash and holds a capital `C` is refused.
- `codex-run --role` leaves the role's model out when the caller's model is
  written as `-m<model>` or `-m=<model>`. Before, both models were sent and
  Codex refused the run.
- A run that the watchdog killed has its files compared with `--allow`, like
  any other run. Before, `codex-run` ended with 124 and printed no list. The
  code is still 124.

## 0.1.0 (2026-11-13)

The first release of the harness as its own repo. Before this it was part of
the terminal setup repo `ghostty-tmux-nvim`; this repo keeps that history, and
the tree starts from its commit `ba0b418`.

Carried over, with no change in behaviour:

- Global rules in `CLAUDE.md`, with review tiers, a merge rule and delegation
  rules, and the Codex rules built from them.
- Six workers: builder, verifier, adversary, planner, scout and scribe.
- Twelve skills, three wired hooks, two commands and two mods.
- The merge-gate hook, and a CI workflow that runs the tests on each pull
  request.

Added:

- A version for the harness: `VERSION`, this changelog, and a test that keeps
  the two in step.
- `docs/architecture.md`: the parts of the harness, where each lives, and what
  checks it.
- `docs/decisions/`: seven short records of the choices that are hard to
  reverse.
- The status line shows the harness version, and marks a working tree that is
  ahead of the tag, changed, or on another branch than `main`.

- Tests that run the real `install.sh` against a home folder in a temp dir,
  and a test that fails when a part under `config/` has no manifest row.

Changed:

- `install.sh` and `manifest.txt` install only the `claude` and `codex` groups.
  The terminal, editor and shell groups stayed in `ghostty-tmux-nvim`.

Fixed:

- `install.sh` now installs the six workers into `~/.claude/agents`. The
  manifest had no row for them, so a new machine got none.
- The status line no longer runs a program that a repo's own git config
  names: a file monitor, a clean or process filter, the same in a submodule,
  or the transport of a partial clone. It ran `git status` in the session's
  working folder, which can be any repo. A config with more filters than the
  script can switch off is not read, and the tree is marked `?`. The cost is
  in `docs/known-limits.md`.
