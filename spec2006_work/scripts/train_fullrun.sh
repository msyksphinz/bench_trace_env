#!/usr/bin/env bash
# Full detailed run (QEMU -> FIFO -> Sniper) for a train-bridge benchmark.
# Args: <run_base_dir> <output_dir> <guest cmd...>
# run_base_dir must contain the binary; a sibling run_dir (cwd) with inputs is created.
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
QEMU="$ROOT/../qemu-9.2.4/build/qemu-riscv64"
PLUGIN="$ROOT/snipersim/frontend/qemu-frontend/libqemu-frontend.so"
SYSROOT="$ROOT/riscv_sysroot"
SNIPER_ROOT="$ROOT/snipersim"
LDP="$SNIPER_ROOT/python_kit/intel64/lib:$SNIPER_ROOT/xed_kit/lib"
QEMU_CPU_OPTIONS="rv64,zba=true,zbb=true,v=true,vlen=1024,vext_spec=v1.0,rvv_ta_all_1s=true,rvv_ma_all_1s=true"

run_base="$1"; outdir="$2"; shift 2; guest="$*"
case "$run_base" in /*) ;; *) run_base="$PWD/$run_base";; esac
case "$outdir" in /*) ;; *) outdir="$PWD/$outdir";; esac
mkdir -p "$outdir/run_dir"
cp -r "$run_base"/* "$outdir/run_dir"/ 2>/dev/null
# guest cmd uses ../run_base_ref_gcc.0000/binary ; provide that sibling
mkdir -p "$outdir/run_base_ref_gcc.0000"; cp -r "$run_base"/* "$outdir/run_base_ref_gcc.0000"/ 2>/dev/null

fifodir=$(mktemp -d /tmp/tfifo_XXXXXX); FIFO="$fifodir/trace.app0.th0"
mkfifo "$FIFO.sift"
cleanup(){ [ -n "${SNP:-}" ] && kill "$SNP" 2>/dev/null; rm -rf "$fifodir"; }
trap cleanup EXIT

"$SNIPER_ROOT/run-sniper" -v -c "$SNIPER_ROOT/config/riscv.cfg" \
  -c general/magic=false -c general/app=train \
  -c perf_model/core/rob_timer/vec_physical_registers=40 \
  -c perf_model/core/rob_timer/vec_reserve_policy=alloc_none \
  -c perf_model/dram/latency=200 -c perf_model/l1_dcache/outstanding_misses=48 \
  -c perf_model/l2_cache/outstanding_misses=9 \
  --traces="$FIFO" -d "$outdir" > "$outdir/sniper.log" 2>&1 &
SNP=$!
PSPEC="$PLUGIN,verbose=off,response_files=off,fast_forward_target=0,detailed_target=9999999999999999,output_file=$FIFO"
if [ -n "${STDIN_FILE:-}" ]; then
  ( cd "$outdir/run_dir" && LD_LIBRARY_PATH="$LDP" QEMU_CPU="$QEMU_CPU_OPTIONS" \
    "$QEMU" -L "$SYSROOT" -plugin "$PSPEC" $guest 0< "$STDIN_FILE" > "$outdir/qemu.log" 2>&1 ) ; QE=$?
else
  ( cd "$outdir/run_dir" && LD_LIBRARY_PATH="$LDP" QEMU_CPU="$QEMU_CPU_OPTIONS" \
    "$QEMU" -L "$SYSROOT" -plugin "$PSPEC" $guest > "$outdir/qemu.log" 2>&1 ) ; QE=$?
fi
echo "QEMU exit=$QE"
wait "$SNP"; SNP=""
grep -aE "^  Instructions |^  Cycles |^  IPC " "$outdir/sim.out" 2>/dev/null || echo "NO sim.out"
echo "TRAIN_FULLRUN_DONE"
