#!/usr/bin/env bash
# GAP(BFS) パイプライン駆動: cachevec+BBV完了(func.done)を待って
# SimPoint(w0/w03) -> reps(SIFT+Sniper) -> full_run -> gap まで自動で回す。
# 既存 train_bridge パイプライン(train_cluster.sh/train_run.sh/train_bias_gap.py)を流用。
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
IMG=sniper-riscv
DR="docker run --rm -v $HOME:$HOME --user $(id -u):$(id -g) -w $ROOT $IMG"
b=gapbfs
tb="$ROOT/train_bridge/$b"

echo "[gap] wait func.done"
while [ ! -f "$tb/func.done" ]; do sleep 30; done
echo "[gap] func.done: cachevec=$(($(wc -l < "$tb/cachevec_train.csv")-1)) bbv=$(grep -c '^T' "$tb/bbv_train.0.bb")"

echo "[gap] SimPoint (w0/w03)"
$DR bash scripts/train_cluster.sh $b > "$tb/cluster.log" 2>&1
grep -E "cluster\]" "$tb/cluster.log"

echo "[gap] reps"
$DR bash scripts/train_run.sh $b reps > "$tb/reps.log" 2>&1
echo "  reps=$(ls $tb/reps/simpoint_*/sim.out 2>/dev/null|wc -l)/$(wc -l < $tb/reps_union.txt)"

echo "[gap] full_run"
$DR bash scripts/train_run.sh $b full > "$tb/fullrun.log" 2>&1
echo "  full=$(grep -aE '^  Cycles' $tb/fullrun/sim.out 2>/dev/null|tr -dc 0-9)"

echo "[gap] result"
python3 "$ROOT/scripts/train_bias_gap.py" $b
echo GAP_PIPELINE_DONE > "$tb/pipeline.done"
