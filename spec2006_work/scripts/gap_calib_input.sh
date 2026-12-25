#!/usr/bin/env bash
# 1 入力について 6 カーネルの「1 trial あたり命令数」と L2-MPKI を cachevec で較正する。
# ここで得た値から、各セルが約 4B 命令になるよう trial 数を決める。
# Args: <graph-dir-under-gap_work> <graph-prefix>
#   例: gap_calib_input.sh real pokec  -> real/pokec.sg, real/pokec.wsg, real/pokec_u.sg を使う
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
QEMU="$ROOT/../qemu-9.2.4/build/qemu-riscv64"; SYS="$ROOT/riscv_sysroot"
CV="$ROOT/../qemu-9.2.4/build/contrib/plugins/libcachevec.so"
CA="iblksize=64,iassoc=4,icachesize=32768,dblksize=64,dassoc=8,dcachesize=32768,l2blksize=64,l2assoc=16,l2cachesize=1048576"
export LD_LIBRARY_PATH="$ROOT/snipersim/python_kit/intel64/lib:$ROOT/snipersim/xed_kit/lib"
export QEMU_CPU="rv64,zba=true,zbb=true,v=true,vlen=1024,vext_spec=v1.0,rvv_ta_all_1s=true,rvv_ma_all_1s=true"
export OMP_NUM_THREADS=1
dir="$1"; pre="$2"
cd "$ROOT/gap_work/$dir"

run() {  # <kernel> <graph> <trials>
  k="$1"; g="$2"; n="$3"
  out="calib_${pre}_${k}.out"
  "$QEMU" -L "$SYS" -plugin "${CV},${CA},interval=100000000,outfile=calib_${pre}_${k}.csv" \
    "$ROOT/../gapbs/$k" -f "$g" -n "$n" > "$out" 2>&1
  tot=$(grep -a '\[cachevec\] Totals' "$out" | sed 's/.*l1i=[0-9]*\///; s/ .*//')
  l2m=$(grep -a '\[cachevec\] Totals' "$out" | sed 's/.*l2=//; s/\/.*//')
  if [ -z "${tot:-}" ]; then echo "[calib] $pre $k FAILED: $(tail -1 "$out")"; return; fi
  awk -v k="$k" -v p="$pre" -v n="$n" -v t="$tot" -v m="$l2m" \
    'BEGIN{printf "[calib] %s %s -n %d: instr=%d per_trial=%d MPKI=%.1f trials_for_4B=%d\n",
           p,k,n,t,t/n,m/t*1000,(4e9)/(t/n)+0.5}'
}

run bfs  ${pre}.sg     4
run cc   ${pre}.sg     2
run bc   ${pre}.sg     1
run sssp ${pre}.wsg    1
run pr   ${pre}.sg     1
run tc   ${pre}_u.sg   1
echo CALIB_${pre}_DONE
