#!/usr/bin/env bash
# Drive the reps (SIFT+Sniper per representative interval) and/or the full detailed
# run for one train-bridge benchmark, pulling the guest command from train_manifest.txt.
# Args: <bench> <reps|full|both>
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
MAN="$ROOT/scripts/train_manifest.txt"
bench="$1"; what="${2:-both}"
tb="$ROOT/train_bridge/$bench"; rb="$tb/run_base_ref_gcc.0000"

line=$(grep "^${bench}|" "$MAN")
IFS='|' read -r b exe args stdin <<< "$line"
[ -n "$exe" ] || { echo "[run] $bench: no manifest line"; exit 1; }
guest="../run_base_ref_gcc.0000/$exe $args"
[ -n "$stdin" ] && guest="$guest < $stdin"   # train_sift/fullrun scripts take guest as $*; handle stdin below

# Guard: SIFT/full scripts run the guest with cwd=run_dir. stdin redirect must be
# passed through. Our train_sift_sniper.sh / train_fullrun.sh use "$guest" without
# stdin support, so for stdin benchmarks we append a shell redirect via a wrapper.
run_guest="../run_base_ref_gcc.0000/$exe $args"

if [ "$what" = "reps" ] || [ "$what" = "both" ]; then
  reps=$(cat "$tb/reps_union.txt")
  echo "[run] $bench reps: $(echo "$reps" | wc -l) intervals"
  for iv in $reps; do
    if [ -n "$stdin" ]; then
      STDIN_FILE="$stdin" bash "$ROOT/scripts/train_sift_sniper.sh" "$rb" "$iv" "$tb/reps" $run_guest
    else
      bash "$ROOT/scripts/train_sift_sniper.sh" "$rb" "$iv" "$tb/reps" $run_guest
    fi
  done
fi

if [ "$what" = "full" ] || [ "$what" = "both" ]; then
  echo "[run] $bench full_run start"
  if [ -n "$stdin" ]; then
    STDIN_FILE="$stdin" bash "$ROOT/scripts/train_fullrun.sh" "$rb" "$tb/fullrun" $run_guest
  else
    bash "$ROOT/scripts/train_fullrun.sh" "$rb" "$tb/fullrun" $run_guest
  fi
fi
echo "[run] $bench $what DONE"
