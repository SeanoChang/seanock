#!/usr/bin/env bash
#
# review_checks_ci.sh — run the floor guard and the comment check on a pull
# request, in CI. The workflow .github/workflows/ci.yml calls it.
#
# The three scripts come from the base branch, not from the pull request. A
# pull request that changes a check is then still read by the check as it was
# before, so it cannot hide its own hits. A script that the base branch does
# not have yet is taken from the pull request, with a notice in the log. That
# happens once, in the pull request that adds the script.
#
# Exit code: that of review-checks.py. 0 when both checks ran, with or without
# hits, and 2 when a check did not run. A hit never fails the job: a reviewer
# judges each hit against the goal of the change. The lines of the run go to
# the log and to the run summary, where the reviewer finds them.
#
# It reads three variables that GitHub sets for a job: GITHUB_BASE_REF (the
# base branch of the pull request), RUNNER_TEMP and GITHUB_STEP_SUMMARY. The
# base branch name is used only as a quoted shell value.
#
# Tests: python3 -m pytest tests/test_ci_review_checks.py -q -p no:cacheprovider

set -euo pipefail

: "${GITHUB_BASE_REF:?this script runs for a pull request only}"
: "${RUNNER_TEMP:?}"
: "${GITHUB_STEP_SUMMARY:?}"

base="origin/$GITHUB_BASE_REF"
hooks="$RUNNER_TEMP/base-hooks"
out="$RUNNER_TEMP/review-checks.txt"
mkdir -p "$hooks"

for name in review-checks.py floor-guard.py comment-check.py; do
  if git cat-file -e "$base:config/claude/hooks/$name" 2>/dev/null; then
    git cat-file blob "$base:config/claude/hooks/$name" > "$hooks/$name"
  else
    echo "::notice::$name is not on $base: the copy of this pull request runs"
    cp "config/claude/hooks/$name" "$hooks/$name"
  fi
done

code=0
python3 -I "$hooks/review-checks.py" --repo . --base "$base" > "$out" || code=$?

cat "$out"
{
  echo "### Review checks"
  echo
  # Four spaces make a code block that no line of the output can close.
  sed 's/^/    /' "$out"
} >> "$GITHUB_STEP_SUMMARY"

exit "$code"
