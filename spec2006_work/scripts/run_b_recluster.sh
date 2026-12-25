#!/usr/bin/env bash
# B: generate SIFT + run Sniper for the union (w0 ∪ w0.3) representative intervals.
# Resumable: skips reps whose sim.out already exists. Run inside sniper-riscv.
set -u
cd /home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
export LD_LIBRARY_PATH="$PWD/snipersim/python_kit/intel64/lib:$PWD/snipersim/xed_kit/lib"
JOBS="${JOBS:-8}"
mkdir -p work_l2/logs

run_one() {
  s="$1"; iv="$2"
  out="work_l2/sniper_l2/403.gcc/subcmd_${s}/simpoint_${iv}/sim.out"
  if [ -f "$out" ]; then echo "skip ${s} ${iv}"; return 0; fi
  make "run_sift_403.gcc_${s}_${iv}" \
    SIMPOINT_DIR="$PWD/work_l2/sp_union" \
    SIFT_DIR="$PWD/work_l2/sift_l2" \
    SIMULATION_DIR="$PWD/work_l2/sniper_l2" \
    QEMU="$PWD/../qemu-9.2.4/build/qemu-riscv64" \
    RISCV_SYSROOT="$PWD/riscv_sysroot" \
    > "work_l2/logs/sift_${s}_${iv}.log" 2>&1 \
    && echo "ok ${s} ${iv}" || echo "FAIL ${s} ${iv}"
}
export -f run_one
export LD_LIBRARY_PATH

xargs -P "$JOBS" -n2 bash -c 'run_one "$@"' _ < work_l2/worklist.txt
echo "B_RECLUSTER_DONE rc=$?"
