#!/usr/bin/env bash
# road(FLA) の cc/pr/tc について 1trial あたりの命令数と L2-MPKI を cachevec で較正。
# 出力の l1i アクセス数 ≒ 総命令数、これを trial 数で割って 1trial 命令数を得る。
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
cd "$ROOT/gap_work/road"
QEMU="$ROOT/../qemu-9.2.4/build/qemu-riscv64"
export LD_LIBRARY_PATH="$ROOT/snipersim/python_kit/intel64/lib:$ROOT/snipersim/xed_kit/lib"
export QEMU_CPU="rv64,zba=true,zbb=true,v=true,vlen=1024,vext_spec=v1.0,rvv_ta_all_1s=true,rvv_ma_all_1s=true"
CV="$ROOT/../qemu-9.2.4/build/contrib/plugins/libcachevec.so"
CA="iblksize=64,iassoc=4,icachesize=32768,dblksize=64,dassoc=8,dcachesize=32768,l2blksize=64,l2assoc=16,l2cachesize=1048576"
SYS="$ROOT/riscv_sysroot"
export OMP_NUM_THREADS=1

run() {  # <kernel> <trials>
  k="$1"; n="$2"
  "$QEMU" -L "$SYS" -plugin "${CV},${CA},interval=100000000,outfile=calib_${k}.csv" \
    "$ROOT/../gapbs/$k" -f road_fla.sg -n "$n" > "calib_${k}.out" 2>&1
  tot=$(grep -a '\[cachevec\] Totals' "calib_${k}.out" | sed 's/.*l1i=[0-9]*\///; s/ .*//')
  l2m=$(grep -a '\[cachevec\] Totals' "calib_${k}.out" | sed 's/.*l2=//; s/\/.*//')
  echo "[calib] $k -n $n: instr=${tot} per_trial=$((tot / n)) l2miss=${l2m} MPKI=$(awk -v m="$l2m" -v i="$tot" 'BEGIN{printf "%.1f", m/i*1000}')"
}

run cc 4
run pr 1
run tc 1
echo CALIB2_DONE
