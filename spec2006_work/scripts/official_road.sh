#!/usr/bin/env bash
# GAP 公式の road 入力(USA-road-d.USA.gr, 全米道路網 23.9M 頂点 / 58.3M 辺)を
# .sg / .wsg / _u.sg に変換し、6 カーネルの 1trial あたり命令数を較正する。
# これまで使っていた FLA(フロリダ, 2.69M 辺)は公式 road の 1/22 の部分グラフだった。
# コンテナ(sniper-riscv)内で実行すること。
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
O="$ROOT/gap_work/official"
QEMU="$ROOT/../qemu-9.2.4/build/qemu-riscv64"; SYS="$ROOT/riscv_sysroot"
CONV="$ROOT/../gapbs/converter"
export LD_LIBRARY_PATH="$ROOT/snipersim/python_kit/intel64/lib:$ROOT/snipersim/xed_kit/lib"
export QEMU_CPU="rv64,zba=true,zbb=true,v=true,vlen=1024,vext_spec=v1.0,rvv_ta_all_1s=true,rvv_ma_all_1s=true"
cd "$O"

src=USA-road-d.USA.gr
[ -f road_usa.sg   ] || "$QEMU" -L "$SYS" "$CONV" -f $src -b road_usa.sg      2>&1 | grep -a "Graph has\|Time"
[ -f road_usa.wsg  ] || "$QEMU" -L "$SYS" "$CONV" -f $src -w -b road_usa.wsg  2>&1 | grep -a "Graph has\|Time"
[ -f road_usa_u.sg ] || "$QEMU" -L "$SYS" "$CONV" -f $src -s -b road_usa_u.sg 2>&1 | grep -a "Graph has\|Time"
ls -la road_usa*
echo ROAD_USA_CONV_DONE

bash "$ROOT/scripts/gap_calib_input.sh" official road_usa
