#!/usr/bin/env bash
# Run cachevec for all CINT2006 subcmds (except 403.gcc, already done).
# Resumable: run_cachevec.sh skips subcmds whose CSV already exists.
# Parallelized with xargs -P. Run inside sniper-riscv.
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
cd "$ROOT"
JOBS="${JOBS:-6}"

# benchmark:subcmd_count  (403.gcc excluded — its cachevec is already done)
LIST="400.perlbench:3 401.bzip2:6 429.mcf:1 445.gobmk:5 456.hmmer:2 458.sjeng:1 462.libquantum:1 464.h264ref:3 471.omnetpp:1 473.astar:2 483.xalancbmk:1"

wl="$ROOT/cachevec_results/worklist.txt"
: > "$wl"
for bs in $LIST; do
  b="${bs%%:*}"; n="${bs##*:}"
  for s in $(seq 1 "$n"); do
    [ -f "$ROOT/cachevec_results/${b}/subcmd_${s}.csv" ] || echo "$b $s" >> "$wl"
  done
done
echo "cachevec worklist: $(wc -l < "$wl") items (JOBS=$JOBS)"

xargs -P "$JOBS" -n2 bash "$ROOT/scripts/run_cachevec.sh" < "$wl"
echo "CACHEVEC_ALL_DONE rc=$?"
