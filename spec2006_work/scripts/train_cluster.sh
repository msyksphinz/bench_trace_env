#!/usr/bin/env bash
# Cluster one train-bridge benchmark: build w0/w03 combined .bb, run SimPoint
# (no-seed, deterministic, maxK 30) for each, and emit reps_union.txt.
# Must run inside the sniper-riscv container (SimPoint needs GLIBC 2.38).
# Args: <bench>
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
SIMPOINT="$ROOT/../SimPoint/bin/simpoint"
bench="$1"
tb="$ROOT/train_bridge/$bench"; wb="$tb/wb"
bbf="$tb/bbv_train.0.bb"; cvf="$tb/cachevec_train.csv"
[ -f "$bbf" ] && [ -f "$cvf" ] || { echo "[cluster] $bench: missing bbv/cachevec"; exit 1; }
mkdir -p "$wb"

python3 "$ROOT/scripts/train_build_bb.py" "$bbf" "$cvf" "$wb" 0 0.3

for tag in w0 w03; do
  [ -f "$wb/$tag.sp" ] && { echo "[cluster] $bench $tag exists"; continue; }
  "$SIMPOINT" -loadFVFile "$wb/$tag.bb" -saveSimpoints "$wb/$tag.sp" \
    -saveSimpointWeights "$wb/$tag.we" -saveLabels "$wb/$tag.lb" -maxK 30 \
    > "$wb/$tag.log" 2>&1
  k=$(wc -l < "$wb/$tag.sp" 2>/dev/null || echo 0)
  echo "[cluster] $bench $tag: K=$k"
done

# reps_union = sorted unique representative interval indices across w0 + w03
cat "$wb/w0.sp" "$wb/w03.sp" 2>/dev/null | awk '{print $1}' | sort -n | uniq > "$tb/reps_union.txt"
echo "[cluster] $bench reps_union: $(wc -l < "$tb/reps_union.txt") intervals"
