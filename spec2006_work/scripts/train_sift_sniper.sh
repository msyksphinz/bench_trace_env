#!/usr/bin/env bash
# Generate SIFT for one interval (fast-forward) and run Sniper on it, via FIFO.
# Args: <run_base_dir> <interval_idx> <outroot> <guest cmd...>
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
QEMU="$ROOT/../qemu-9.2.4/build/qemu-riscv64"
PLUGIN="$ROOT/snipersim/frontend/qemu-frontend/libqemu-frontend.so"
SYSROOT="$ROOT/riscv_sysroot"; SNIPER_ROOT="$ROOT/snipersim"
LDP="$SNIPER_ROOT/python_kit/intel64/lib:$SNIPER_ROOT/xed_kit/lib"
QCPU="rv64,zba=true,zbb=true,v=true,vlen=1024,vext_spec=v1.0,rvv_ta_all_1s=true,rvv_ma_all_1s=true"
INTERVAL=100000000

run_base="$1"; iv="$2"; outroot="$3"; shift 3; guest="$*"
case "$run_base" in /*) ;; *) run_base="$PWD/$run_base";; esac
case "$outroot" in /*) ;; *) outroot="$PWD/$outroot";; esac
out="$outroot/simpoint_${iv}"
[ -f "$out/sim.out" ] && { echo "skip $iv"; exit 0; }
mkdir -p "$out/run_dir" "$out/run_base_ref_gcc.0000"
cp -r "$run_base"/* "$out/run_dir"/ 2>/dev/null
cp -r "$run_base"/* "$out/run_base_ref_gcc.0000"/ 2>/dev/null
ff=$((iv * INTERVAL))
fifodir=$(mktemp -d /tmp/tsf_XXXXXX); FIFO="$fifodir/trace.app0.th0"; mkfifo "$FIFO.sift"
cleanup(){ [ -n "${SNP:-}" ] && kill "$SNP" 2>/dev/null; rm -rf "$fifodir"; }
trap cleanup EXIT
"$SNIPER_ROOT/run-sniper" -v -c "$SNIPER_ROOT/config/riscv.cfg" \
  -c general/magic=false -c general/app=train --roi-script --no-cache-warming \
  -c traceinput/timeout=3600 \
  -s "roi-icount:0:0:${INTERVAL}" \
  -c perf_model/core/rob_timer/vec_physical_registers=40 \
  -c perf_model/core/rob_timer/vec_reserve_policy=alloc_none \
  -c perf_model/dram/latency=200 -c perf_model/l1_dcache/outstanding_misses=48 \
  -c perf_model/l2_cache/outstanding_misses=9 \
  --traces="$FIFO" -d "$out" > "$out/sniper.log" 2>&1 &
SNP=$!
PSPEC="$PLUGIN,verbose=off,response_files=off,fast_forward_target=${ff},detailed_target=${INTERVAL},output_file=$FIFO"
if [ -n "${STDIN_FILE:-}" ]; then
  ( cd "$out/run_dir" && LD_LIBRARY_PATH="$LDP" QEMU_CPU="$QCPU" \
    "$QEMU" -L "$SYSROOT" -plugin "$PSPEC" $guest 0< "$STDIN_FILE" > "$out/qemu.log" 2>&1 )
else
  ( cd "$out/run_dir" && LD_LIBRARY_PATH="$LDP" QEMU_CPU="$QCPU" \
    "$QEMU" -L "$SYSROOT" -plugin "$PSPEC" $guest > "$out/qemu.log" 2>&1 )
fi
wait "$SNP"; SNP=""
if [ -f "$out/sim.out" ]; then echo "ok $iv $(grep -aE '^  Cycles' "$out/sim.out"|tr -dc 0-9)"; else echo "FAIL $iv"; fi
rm -rf "$out/run_dir" "$out/run_base_ref_gcc.0000"
