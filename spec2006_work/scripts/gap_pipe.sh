#!/usr/bin/env bash
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
name="$1"; tb="$ROOT/train_bridge/$name"
DR="docker run --rm -v $HOME:$HOME --user $(id -u):$(id -g) -w $ROOT sniper-riscv"
$DR bash scripts/train_cluster.sh $name > "$tb/cluster.log" 2>&1
$DR bash scripts/train_run.sh $name reps > "$tb/reps.log" 2>&1
$DR bash scripts/train_run.sh $name full > "$tb/fullrun.log" 2>&1
python3 "$ROOT/scripts/train_bias_gap.py" $name > "$tb/gap.txt" 2>&1
echo GAP_PIPE_DONE > "$tb/pipeline.done"
