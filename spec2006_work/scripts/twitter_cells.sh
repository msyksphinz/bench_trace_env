#!/usr/bin/env bash
# twitter(公式 61.6M 頂点 / 1.468B 辺, .sg が 12.7GB)の bfs / cc を順に回す。
# 1 セルあたり guest メモリ約 13GB、rep ごとにグラフを 2 部複製するのでディスクも約 38GB 使う。
# 本機(RAM 31GB / 空き 67GB)では並列に回せないため、必ず逐次で実行する。
# sssp/bc/pr/tc は full run が 1〜数週間になるため対象外(表では空欄)。
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
for cell in "gaptwbfs bfs" "gaptwcc cc"; do
  set -- $cell
  name="$1"; exe="$2"
  echo "[twitter] === $name start $(date +%H:%M:%S)"
  bash "$ROOT/scripts/gap_cell.sh" "$name" "$exe" official/twitter.sg 1
  if [ -f "$ROOT/train_bridge/$name/pipeline.done" ]; then
    echo "[twitter] $name DONE $(date +%H:%M:%S)"
    python3 "$ROOT/scripts/train_bias_gap.py" "$name"
  else
    echo "[twitter] $name FAILED $(date +%H:%M:%S)"
  fi
  df -h /home | tail -1
done
echo TWITTER_CELLS_DONE
