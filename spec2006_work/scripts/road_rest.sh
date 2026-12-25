#!/usr/bin/env bash
# road(FLA) の残り3カーネル cc/pr/tc を func(cachevec+BBV) -> pipe(cluster/reps/full/gap) まで通す。
# trial 数は road_calib2.sh の実測(1trial あたり cc 101.8M / pr 917.6M / tc 15.7M 命令)から
# いずれも約4B命令になるよう決めた。
# Args: <name> <exe> <trials>
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
IMG=sniper-riscv
DR="docker run --rm -v $HOME:$HOME --user $(id -u):$(id -g) -w $ROOT $IMG"
name="$1"; exe="$2"; n="$3"

$DR bash scripts/gap_func.sh "$name" "$exe" road/road_fla.sg -f road_fla.sg -n "$n" \
  > "$ROOT/gap_work/road/func_${exe}.log" 2>&1
[ -f "$ROOT/train_bridge/$name/func.done" ] || { echo "[road_rest] $name func FAILED"; exit 1; }
bash "$ROOT/scripts/gap_pipe.sh" "$name"
