#!/usr/bin/env bash
# Train-bridge functional measurement: assemble a persistent train run dir and run
# cachevec (per-interval L1/L2 cache stats) + BBV (basic-block vectors) on the train
# workload. Mirrors the mcf train bridge layout so reps/full-run can reuse the dir.
#
# Args: <bench> <exe> "<guest args...>" [stdin_file]
#   guest cmd becomes: ../run_base_ref_gcc.0000/<exe> <args>  [< stdin_file]
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
QEMU="$ROOT/../qemu-9.2.4/build/qemu-riscv64"
CV_PLUGIN="$ROOT/../qemu-9.2.4/build/contrib/plugins/libcachevec.so"
BBV_PLUGIN="$ROOT/../qemu-9.2.4/build/contrib/plugins/libbbv.so"
SYSROOT="$ROOT/riscv_sysroot"
LDP="$ROOT/snipersim/python_kit/intel64/lib"
QCPU="rv64,zba=true,zbb=true,v=true,vlen=1024,vext_spec=v1.0,rvv_ta_all_1s=true,rvv_ma_all_1s=true"
INTERVAL=100000000
CACHEARGS="iblksize=64,iassoc=4,icachesize=32768,dblksize=64,dassoc=8,dcachesize=32768,l2blksize=64,l2assoc=16,l2cachesize=1048576"

bench="$1"; exe="$2"; args="$3"; stdin_file="${4:-}"
bdir="$ROOT/spec2006_installed/benchspec/CPU2006/$bench"
brefbin=$(ls "$ROOT/sift_results/$bench"/subcmd_*/run_base_ref_gcc.0000/"$exe" 2>/dev/null | head -1)
[ -n "$brefbin" ] || { echo "[train] no binary $exe for $bench"; exit 1; }

tb="$ROOT/train_bridge/$bench"
rb="$tb/run_base_ref_gcc.0000"
mkdir -p "$rb"
cp "$brefbin" "$rb"/
# assemble inputs: data/all/input + data/train/input (train overrides all)
for src in "$bdir/data/all/input" "$bdir/data/train/input"; do
  [ -d "$src" ] && cp -r "$src"/. "$rb"/
done

guest="../run_base_ref_gcc.0000/$exe $args"
echo "[train] $bench: $guest ${stdin_file:+< $stdin_file}"

cv_csv="$tb/cachevec_train.csv"
bbv_base="$tb/bbv_train"
export LD_LIBRARY_PATH="$LDP" QEMU_CPU="$QCPU"

# Each plugin runs in its OWN fresh run_dir: some guests (e.g. sjeng) read/react
# to files left behind by a prior run, so reusing one cwd desyncs the two runs.
run_one() {  # <plugin_spec> <logsuffix>
  local pspec="$1" sfx="$2"
  local rd="$tb/run_${sfx}"
  rm -rf "$rd"; mkdir -p "$rd"; cp -r "$rb"/. "$rd"/
  ( cd "$rd" && if [ -n "$stdin_file" ]; then
      "$QEMU" -L "$SYSROOT" -plugin "$pspec" $guest 0< "$stdin_file" > "$tb/$sfx.out" 2> "$tb/$sfx.err"
    else
      "$QEMU" -L "$SYSROOT" -plugin "$pspec" $guest > "$tb/$sfx.out" 2> "$tb/$sfx.err"
    fi )
  rm -rf "$rd"
}

if [ ! -f "$cv_csv" ]; then
  run_one "${CV_PLUGIN},${CACHEARGS},interval=${INTERVAL},outfile=${cv_csv}" cv
  echo "[train] $bench cachevec: $(($(wc -l < "$cv_csv" 2>/dev/null || echo 1)-1)) intervals"
else echo "[train] $bench cachevec exists"; fi

if [ ! -f "${bbv_base}.0.bb" ]; then
  run_one "${BBV_PLUGIN},interval=${INTERVAL},outfile=${bbv_base}" bbv
  echo "[train] $bench bbv: $(($(wc -l < "${bbv_base}.0.bb" 2>/dev/null || echo 1)-1)) intervals"
else echo "[train] $bench bbv exists"; fi
