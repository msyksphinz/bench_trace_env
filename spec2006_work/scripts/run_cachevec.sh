#!/usr/bin/env bash
# Run cachevec (functional per-interval L1/L2 cache stats) for one (benchmark, subcmd).
# Uses the SIFT-pipeline run dirs (sift_results/<bench>/subcmd_N/run_base_ref_gcc.0000)
# which contain the guest binary + inputs + speccmds.cmd. Output: one CSV per subcmd.
# Cache config matches Sniper (L1I 32KB/4way, L1D 32KB/8way, L2 1MB/16way, 64B line).
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
QEMU="$ROOT/../qemu-9.2.4/build/qemu-riscv64"
PLUGIN="$ROOT/../qemu-9.2.4/build/contrib/plugins/libcachevec.so"
SYSROOT="$ROOT/riscv_sysroot"
SPECINVOKE="$ROOT/spec2006_installed/bin/specinvoke"
LDP="$ROOT/snipersim/python_kit/intel64/lib"
QEMU_CPU_OPTIONS="rv64,zba=true,zbb=true,v=true,vlen=1024,vext_spec=v1.0,rvv_ta_all_1s=true,rvv_ma_all_1s=true"
INTERVAL=100000000
CACHEARGS="iblksize=64,iassoc=4,icachesize=32768,dblksize=64,dassoc=8,dcachesize=32768,l2blksize=64,l2assoc=16,l2cachesize=1048576"

bench="$1"; subcmd="$2"
run_base="$ROOT/sift_results/${bench}/subcmd_${subcmd}/run_base_ref_gcc.0000"
[ -d "$run_base" ] || { echo "[cv] no run_base: $run_base"; exit 1; }

out_csv="$ROOT/cachevec_results/${bench}/subcmd_${subcmd}.csv"
mkdir -p "$(dirname "$out_csv")"
if [ -f "$out_csv" ]; then echo "[cv] skip ${bench} sub${subcmd} (csv exists)"; exit 0; fi

# guest command = line <subcmd> of specinvoke -n (strip comments/timer/blank)
cmd_raw=$(cd "$run_base" && "$SPECINVOKE" -n 2>/dev/null | grep -vE '^#|^timer|^$' | awk -v n="$subcmd" 'NR==n{print; exit}')
[ -n "$cmd_raw" ] || { echo "[cv] no cmd for ${bench} sub${subcmd}"; exit 1; }

# strip output redirects; extract optional stdin redirect
cmd_clean=$(printf '%s\n' "$cmd_raw" | awk '{gsub(/ [0-9]*>>* *[^ ]*/,""); print}')
stdin_redirect=""
if echo "$cmd_clean" | grep -qE ' [<] [^ ]+'; then
  stdin_redirect=$(echo "$cmd_clean" | awk 'match($0,/ [<] [^ ]+/){print substr($0,RSTART+3,RLENGTH-3); exit}')
  cmd_clean=$(echo "$cmd_clean" | awk '{if(match($0,/ [<] [^ ]+/)) print substr($0,1,RSTART-1) substr($0,RSTART+RLENGTH); else print}')
fi
# drop leading qemu launcher (match by basename); strip every -L <path>
first=$(printf '%s\n' "$cmd_clean" | awk '{print $1; exit}')
if [ "$(basename "$first")" = "$(basename "$QEMU")" ]; then
  body=$(echo "$cmd_clean" | awk '{$1="";sub(/^[ \t]+/,"");print}')
else
  body="$cmd_clean"
fi
cmd_for_qemu=$(echo "$body" | awk '{gsub(/-L +[^ ]+ */,"");print}')

# specinvoke commands use "../run_base_ref_gcc.0000/binary", so cwd must be a
# sibling of a run_base_ref_gcc.0000 dir. Recreate that layout: run_base (binary)
# + run_dir (cwd, inputs), matching the SIFT/full-run scripts.
work="$ROOT/cachevec_results/${bench}/work_subcmd_${subcmd}"
rm -rf "$work"; mkdir -p "$work/run_base_ref_gcc.0000" "$work/run_dir"
cp -r "$run_base"/* "$work/run_base_ref_gcc.0000"/ 2>/dev/null
cp -r "$run_base"/* "$work/run_dir"/ 2>/dev/null

echo "[cv] ${bench} sub${subcmd}: $cmd_for_qemu"
cd "$work/run_dir"
export LD_LIBRARY_PATH="$LDP" QEMU_CPU="$QEMU_CPU_OPTIONS"
if [ -n "$stdin_redirect" ]; then
  "$QEMU" -L "$SYSROOT" -plugin "${PLUGIN},${CACHEARGS},interval=${INTERVAL},outfile=${out_csv}" $cmd_for_qemu 0< "$stdin_redirect" > cv.stdout 2> cv.stderr
else
  "$QEMU" -L "$SYSROOT" -plugin "${PLUGIN},${CACHEARGS},interval=${INTERVAL},outfile=${out_csv}" $cmd_for_qemu > cv.stdout 2> cv.stderr
fi
rc=$?
cd "$ROOT"; rm -rf "$work"
if [ -f "$out_csv" ]; then echo "[cv] OK ${bench} sub${subcmd}: $(($(wc -l < "$out_csv")-1)) intervals"; else echo "[cv] FAIL ${bench} sub${subcmd} rc=$rc"; fi
