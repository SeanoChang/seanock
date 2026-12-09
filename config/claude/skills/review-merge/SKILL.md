---
name: review-merge
description: Sean's rules for a review round, a pull request and a merge. They say what starts a fix round, who fixes and how the reviewer is resumed, when to stop patching, how many times a reviewer may fail a task, which branch a pull request targets, the review line and the merge command, what to do in a repo with no CI, and what the release pull request holds. Load it before you ask a verifier or an adversary for a review, when a review comes back with a finding, and before you open or merge a pull request. The tier table stays in CLAUDE.md.
---

# review-merge

<!-- Global rules that load on demand. They are written once, here, and CLAUDE.md points to this file.
     Each `rule:` line names the rule under it. config/codex/AGENTS.md is built from these rules too:
     after any edit here, run config/codex/build_agents_md.py and tests/test_codex_rules.py. -->

## Review rounds

<!-- rule: review.important -->
- Only an Important finding starts a fix round. Log Nit and Pre-existing
  findings in `docs/known-limits.md` and move on. The adversary reports held
  when it finds no Important break.
<!-- rule: review.fix-in-lead -->
- Fix in the lead. Then resume the same reviewer with `SendMessage` on the fix
  diff only. It never re-reports a known finding.
<!-- rule: review.fix-as-change -->
- A fix is a change of its own. Write the test that fails first. Look for
  the cause of the finding in other places, and fix every place in the same
  change. Run the change's check before you resume the reviewer. In one
  measured month, about half of the Important findings of failed re-checks
  were defects that a fix brought in, and about a third were a fix that
  was not complete.
<!-- rule: review.converge -->
- At the second bug of one class, stop patching. Name the class, re-think the
  design for it, and fix every instance in one change.
- A reviewer may fail one task at most 3 times. At the third failure, stop,
  re-evaluate the approach, and list the task under "Blocked on me". A pass
  does not count against this limit.
- A review passes one commit, so commit before you ask for one. After a new
  commit, each reviewer that passed re-checks the new diff before you merge.

## Pull requests and merges

<!-- rule: review.merge -->
- Task PRs go to the integration branch: a long-lived branch that takes PRs
  before the release branch does. Pick it in this order:
  1. The first of `dev`, `develop`, `development`, `integration` on the remote.
  2. None of them, but the repo integrates on another branch: target that
     branch and list the PR under "Blocked on me". Only I set
     `MERGE_GATE_BASE`; never set it or change the hook's settings yourself.
  3. No integration branch at all: create `dev` from the default branch and
     push it. When you cannot tell 2 from 3, do not create `dev`: list the
     task under "Blocked on me".

  `main`, `master` and `trunk` are release branches, never integration branches.
- When CI is green and the review passed on the head commit, post the PR comment
  `review: pass <sha> tier=<n> important=0` (tier 2 adds ` adversary=held`).
  Then run `gh pr merge <n> --squash --match-head-commit <sha>` as its own
  command. The `merge-gate` hook checks each condition. Never merge into a
  release branch, and never pass `--admin`, `--auto` or `--delete-branch`.
- A repo with no CI cannot pass the gate. Propose one: open a tier 2 PR that
  adds a workflow running the repo's own checks, and list it under "Blocked on
  me"; I merge the first workflow. Until then, keep other work on its branches,
  and never go around the gate with `gh api` or a direct push.
- At the end of a milestone: run the real app, open one PR from the integration
  branch to the release branch, and stop. Its body has Delivers, Testing, Tier 2
  changes (with reviews-to-pass), Risk, How to revert, Known limits, and Blocked
  on me.
