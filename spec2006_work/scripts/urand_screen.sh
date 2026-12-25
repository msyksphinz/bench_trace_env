#!/usr/bin/env bash
# urand(一様ランダム, GAP 公式5入力の1つ)で 6カーネルの bias_cv だけを安価にスクリーニングする。
# reps/full_run(各2-10時間)は回さず、cachevec+BBV+SimPoint だけで bias_cv を見る。
# bias が 1 から外れた入力だけを、後で本番(reps->full)に回す方針。
# コンテナ(sniper-riscv)内で実行すること。
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
GW="$ROOT/gap_work"
QEMU="$ROOT/../qemu-9.2.4/build/qemu-riscv64"; SYS="$ROOT/riscv_sysroot"
export LD_LIBRARY_PATH="$ROOT/snipersim/python_kit/intel64/lib:$ROOT/snipersim/xed_kit/lib"
export QEMU_CPU="rv64,zba=true,zbb=true,v=true,vlen=1024,vext_spec=v1.0,rvv_ta_all_1s=true,rvv_ma_all_1s=true"
CONV="$ROOT/../gapbs/converter"
cd "$GW"

# 一様ランダムグラフ生成(kron g20 と同規模: 2^20 頂点)。tc 用は scale18(kron 側と同条件)。
[ -f u20.sg  ] || "$QEMU" -L "$SYS" "$CONV" -u 20 -b u20.sg      2>&1 | tail -2
[ -f u20w.wsg ] || "$QEMU" -L "$SYS" "$CONV" -u 20 -w -b u20w.wsg 2>&1 | tail -2
[ -f u18.sg  ] || "$QEMU" -L "$SYS" "$CONV" -u 18 -b u18.sg      2>&1 | tail -2
ls -la u20.sg u20w.wsg u18.sg

# trial 数は kron g20 と同じ(頂点数・平均次数がほぼ同じなので命令数も同程度になる想定)
screen() {  # <name> <exe> <graph> <trials>
  n="$1"; e="$2"; g="$3"; t="$4"
  bash "$ROOT/scripts/gap_func.sh" "$n" "$e" "$g" -f "$g" -n "$t" > "$GW/screen_${e}.log" 2>&1
  iv=$(($(wc -l < "$ROOT/train_bridge/$n/cachevec_train.csv" 2>/dev/null || echo 1)-1))
  if [ "$iv" -le 0 ]; then echo "[screen] $n FAILED"; tail -2 "$ROOT/train_bridge/$n/cv.out"; return; fi
  bash "$ROOT/scripts/train_cluster.sh" "$n" > "$ROOT/train_bridge/$n/cluster.log" 2>&1
  echo "[screen] $n: intervals=$iv"
  python3 "$ROOT/scripts/train_bias_gap.py" "$n"
}

screen gapurbfs  bfs  u20.sg   100
screen gapurcc   cc   u20.sg    30
screen gapurbc   bc   u20.sg     4
screen gapursssp sssp u20w.wsg   8
screen gapurpr   pr   u20.sg     2
screen gapurtc   tc   u18.sg     1
echo URAND_SCREEN_DONE
