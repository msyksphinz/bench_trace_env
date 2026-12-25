#!/usr/bin/env bash
# Batch-run train_func.sh over the manifest (inside the sniper-riscv container).
# Runs benchmarks with limited parallelism; each writes its own train_bridge/<bench>/.
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
MAN="$ROOT/scripts/train_manifest.txt"
JOBS="${JOBS:-4}"

run_line() {
  local line="$1"
  IFS='|' read -r bench exe args stdin <<< "$line"
  [ -n "$bench" ] || return 0
  echo ">>> $bench start"
  bash "$ROOT/scripts/train_func.sh" "$bench" "$exe" "$args" "$stdin" \
    > "$ROOT/train_bridge/${bench}.func.log" 2>&1
  echo ">>> $bench done"
}
export -f run_line
export ROOT

grep -vE '^\s*#|^\s*$' "$MAN" | xargs -d '\n' -P "$JOBS" -I{} bash -c 'run_line "$@"' _ {}
echo "ALL_TRAIN_FUNC_DONE"
