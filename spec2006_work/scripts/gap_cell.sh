#!/usr/bin/env bash
# 6 カーネル x 5 入力の 1 セルを最後まで通す汎用ドライバ。
#   func(cachevec+BBV, コンテナ内) -> cluster -> reps -> full -> gap
# gap_func.sh は失敗しても func.done を書くので、成否は cachevec 区間数で判定する。
# Args: <name> <exe> <graph-path-relative-to-gap_work> <trials>
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
IMG=sniper-riscv
DR="docker run --rm -v $HOME:$HOME --user $(id -u):$(id -g) -w $ROOT $IMG"
name="$1"; exe="$2"; graph="$3"; n="$4"
base=$(basename "$graph")

$DR bash scripts/gap_func.sh "$name" "$exe" "$graph" -f "$base" -n "$n" \
  > "$ROOT/gap_work/func_${name}.log" 2>&1
iv=$(($(wc -l < "$ROOT/train_bridge/$name/cachevec_train.csv" 2>/dev/null || echo 1)-1))
if [ "$iv" -le 0 ]; then
  echo "[cell] $name func FAILED (0 intervals)"; tail -3 "$ROOT/train_bridge/$name/cv.out" 2>/dev/null; exit 1
fi
echo "[cell] $name func ok: $iv intervals"
bash "$ROOT/scripts/gap_pipe.sh" "$name"
echo "[cell] $name done"
