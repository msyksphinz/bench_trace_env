#!/usr/bin/env bash
# tc は無向グラフを要求するため(road_fla.sg は directed で "tc requires undirected" で失敗)、
# FLA.gr を -s(symmetrize)付きで変換した road_fla_u.sg を作り、1trial の命令数を較正する。
# コンテナ(sniper-riscv)内で実行すること。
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

[ -f road_fla_u.sg ] || "$QEMU" -L "$SYS" "$ROOT/../gapbs/converter" -f FLA.gr -s -b road_fla_u.sg 2>&1 | tail -3
ls -la road_fla_u.sg

"$QEMU" -L "$SYS" -plugin "${CV},${CA},interval=100000000,outfile=calib_tc_u.csv" \
  "$ROOT/../gapbs/tc" -f road_fla_u.sg -n 1 > calib_tc_u.out 2>&1
grep -a "Graph has\|requires undirected" calib_tc_u.out
tot=$(grep -a '\[cachevec\] Totals' calib_tc_u.out | sed 's/.*l1i=[0-9]*\///; s/ .*//')
l2m=$(grep -a '\[cachevec\] Totals' calib_tc_u.out | sed 's/.*l2=//; s/\/.*//')
echo "[calib] tc(undirected) -n 1: instr=${tot} l2miss=${l2m} MPKI=$(awk -v m="$l2m" -v i="$tot" 'BEGIN{if(i>0) printf "%.1f", m/i*1000}')"
echo TC_PREP_DONE
