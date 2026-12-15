#!/usr/bin/env bash
# Run one arm of the Codex bench: one task, under one arm name, at one effort.
#
# usage: run.sh [--dry-run] <task> <arm> <effort> [-- extra codex args...]
#
# Makes a new git repo, with one commit, from tasks/<task>/repo alone, so a
# run never sees graders/. Only the files that git does not ignore go in, so
# the bench must be in a git checkout. Then starts Codex on it through the codex-run
# watchdog, in a new worktree, as the role that tasks/<task>/task.toml names.
# The role file sets the model, so no model is passed here.
# The watchdog is the installed one, or the file that CODEX_RUN names.
#
# Results go to $BENCH_OUT (default: a new temp folder), never into this repo:
#   <out>/src/<task>-<arm>      the repo the run starts from
#   <out>/wt/<task>-<arm>       the worktree the run worked in
#   <out>/<task>-<arm>.jsonl    the Codex event log
#   <out>/<task>-<arm>.md       the run's last message
#   <out>/<task>-<arm>.meta     task, arm, effort, exit code and seconds
# grade.py <out> reads them.
#
# --dry-run makes the repo and prints the codex-run command, and starts nothing.
# It uses up the arm name like a real run.
set -euo pipefail

usage() {
  echo "usage: run.sh [--dry-run] <task> <arm> <effort> [-- extra codex args...]" >&2
  exit 2
}
fail() { echo "run.sh: $1" >&2; exit 2; }

here=$(cd "$(dirname "$0")" && pwd)
dry=0
if [ "${1:-}" = "--dry-run" ]; then dry=1; shift; fi
[ $# -ge 3 ] || usage
task=$1 arm=$2 effort=$3
shift 3
extra=()
if [ $# -gt 0 ]; then
  [ "$1" = "--" ] || usage
  shift
  extra=("$@")
fi

# The names become paths, so they may hold no slash and no dot-dot.
case "$task$arm" in */*|*..*) fail "a task or arm name may not hold / or .." ;; esac
[[ "$arm" =~ ^[A-Za-z0-9._-]+$ ]] || fail "arm name: letters, digits, . _ - only"
[[ "$effort" =~ ^[a-z]+$ ]] || fail "effort: lower-case letters only, such as low, medium, high"
taskdir="$here/tasks/$task"
[ -d "$taskdir/repo" ] && [ -f "$taskdir/brief.txt" ] && [ -f "$taskdir/task.toml" ] || fail "no task $task"
# The files a run gets are those of the seed folder that git does not ignore.
# A cache folder that a test left there, or a .DS_Store, must not be in the
# start commit: what a run gets would depend on what ran before. Outside a
# git checkout nothing says which files are leftovers.
git -C "$taskdir/repo" rev-parse --is-inside-work-tree >/dev/null 2>&1 \
  || fail "the bench must be in a git checkout: a run gets the files of tasks/$task/repo that git does not ignore"
# CODEX_RUN names another copy of the watchdog, such as the one of a branch
# under test. CODEX_AGENTS_DIR, which codex-run reads, does the same for the
# role files. Checked before anything is made, except for a dry run.
runner="${CODEX_RUN:-$HOME/.claude/skills/codex-exec/scripts/codex-run}"
[ "$dry" -eq 1 ] || [ -x "$runner" ] || fail "codex-run not found at $runner; install the codex-exec skill first"

out="${BENCH_OUT:-}"
if [ -z "$out" ]; then
  out=$(mktemp -d "${TMPDIR:-/tmp}/codex-bench.XXXXXX")
fi
# Checked before anything is made: a refused BENCH_OUT leaves no folder behind.
out=$(python3 -c 'import os, sys; print(os.path.realpath(sys.argv[1]))' "$out")
repo_root=$(cd "$here" && pwd -P)
repo_root=$(git -C "$repo_root" rev-parse --show-toplevel 2>/dev/null || echo "$repo_root")
case "$out/" in "$repo_root"/*) fail "BENCH_OUT is inside the repo ($repo_root); results never go there" ;; esac
mkdir -p "$out"

python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || fail "needs python3 3.11 or newer on PATH (for tomllib)"
# role, seconds and allow patterns, one per line, from task.toml
settings=$(python3 - "$taskdir/task.toml" <<'PY'
import sys
import tomllib
with open(sys.argv[1], "rb") as fh:
    d = tomllib.load(fh)
print(d["role"])
print(int(d["max_seconds"]))
print(int(d["idle_seconds"]))
print(d.get("commit_message", "start"))
for pattern in d.get("allow", []):
    print(pattern)
PY
)
role="" max="" idle="" message="" allow=()
n=0
while IFS= read -r line; do
  case $n in
    0) role=$line ;;
    1) max=$line ;;
    2) idle=$line ;;
    3) message=$line ;;
    *) allow+=(--allow "$line") ;;
  esac
  n=$((n + 1))
done <<< "$settings"

id="$task-$arm"
src="$out/src/$id"
[ ! -e "$src" ] && [ ! -e "$out/wt/$id" ] || fail "$id was run before in $out; pick another arm name or BENCH_OUT"
mkdir -p "$src" "$out/wt"
git -C "$taskdir/repo" ls-files -z --cached --others --exclude-standard \
  | tar -C "$taskdir/repo" --null -T - -cf - | tar -C "$src" -xf -
# A fixed author, no hooks and no signing: the user's git setup must not
# change or block the start commit.
git -C "$src" init -q
git -C "$src" add -A
git -C "$src" -c user.name=bench -c user.email=bench@localhost -c core.hooksPath=/dev/null \
  -c commit.gpgsign=false commit -q -m "$message"

cmd=("$runner" --log "$out/$id.jsonl" --idle "$idle" --max "$max" --role "$role"
     --worktree "$out/wt/$id" --repo "$src" ${allow[@]+"${allow[@]}"} --
     -c "model_reasoning_effort=\"$effort\"" -s workspace-write --ephemeral
     -o "$out/$id.md" ${extra[@]+"${extra[@]}"} "$(cat "$taskdir/brief.txt")")

if [ "$dry" -eq 1 ]; then
  echo "repo: $src"
  printf '%q ' "${cmd[@]}"
  echo
  exit 0
fi

start=$(date +%s)
code=0
"${cmd[@]}" > "$out/$id.stdout" 2> "$out/$id.stderr" || code=$?
end=$(date +%s)
echo "task=$task arm=$arm effort=$effort exit=$code seconds=$((end - start))" > "$out/$id.meta"
cat "$out/$id.meta"
echo "results: $out"
