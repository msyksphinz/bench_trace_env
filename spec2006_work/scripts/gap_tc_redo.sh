#!/usr/bin/env bash
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
QEMU="$ROOT/../qemu-9.2.4/build/qemu-riscv64"; SYS="$ROOT/riscv_sysroot"
LDP="$ROOT/snipersim/python_kit/intel64/lib:$ROOT/snipersim/xed_kit/lib"
QCPU="rv64,zba=true,zbb=true,v=true,vlen=1024,vext_spec=v1.0,rvv_ta_all_1s=true,rvv_ma_all_1s=true"
export LD_LIBRARY_PATH="$LDP" QEMU_CPU="$QCPU"
cd "$ROOT/gap_work"
[ -f g18.sg ] || "$QEMU" -L "$SYS" "$ROOT/../gapbs/converter" -g 18 -b g18.sg > conv18.log 2>&1
bash "$ROOT/scripts/gap_func.sh" gaptc tc g18.sg -f g18.sg -n 1
