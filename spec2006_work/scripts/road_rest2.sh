#!/usr/bin/env bash
# road_rest.sh のグラフ指定可能版(tc は無向グラフ road_fla_u.sg が必要なため)。
# Args: <name> <exe> <graph-basename> <trials>
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
IMG=sniper-riscv
DR="docker run --rm -v $HOME:$HOME --user $(id -u):$(id -g) -w $ROOT $IMG"
name="$1"; exe="$2"; graph="$3"; n="$4"

$DR bash scripts/gap_func.sh "$name" "$exe" "road/$graph" -f "$graph" -n "$n" \
  > "$ROOT/gap_work/road/func_${exe}.log" 2>&1
iv=$(($(wc -l < "$ROOT/train_bridge/$name/cachevec_train.csv" 2>/dev/null || echo 1)-1))
[ "$iv" -gt 0 ] || { echo "[road_rest2] $name func FAILED (0 intervals)"; exit 1; }
bash "$ROOT/scripts/gap_pipe.sh" "$name"
