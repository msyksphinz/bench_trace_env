#!/usr/bin/env bash
# GAP kernel の cachevec + BBV を train_bridge/<name>/ に取得。
# run_base に kernel binary + graph を置き、cwd=run_base で ./<exe> <args> を実行。
# 引用符バグ回避のためスクリプトファイル化(インライン docker heredoc を避ける)。
# Args: <name> <exe> <graphfile> <args...>
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
GAPBS="$ROOT/../gapbs"
GAPWORK="$ROOT/gap_work"
QEMU="$ROOT/../qemu-9.2.4/build/qemu-riscv64"
CV="$ROOT/../qemu-9.2.4/build/contrib/plugins/libcachevec.so"
BBV="$ROOT/../qemu-9.2.4/build/contrib/plugins/libbbv.so"
SYS="$ROOT/riscv_sysroot"
LDP="$ROOT/snipersim/python_kit/intel64/lib:$ROOT/snipersim/xed_kit/lib"
QCPU="rv64,zba=true,zbb=true,v=true,vlen=1024,vext_spec=v1.0,rvv_ta_all_1s=true,rvv_ma_all_1s=true"
CA="iblksize=64,iassoc=4,icachesize=32768,dblksize=64,dassoc=8,dcachesize=32768,l2blksize=64,l2assoc=16,l2cachesize=1048576"
INTERVAL=100000000

name="$1"; exe="$2"; graph="$3"; shift 3; args="$*"
tb="$ROOT/train_bridge/$name"
rb="$tb/run_base_ref_gcc.0000"
rm -rf "$tb"; mkdir -p "$rb"
cp "$GAPBS/$exe" "$rb/"
cp "$GAPWORK/$graph" "$rb/"
export LD_LIBRARY_PATH="$LDP" QEMU_CPU="$QCPU" OMP_NUM_THREADS=1

echo "[gapfunc] $name: ./$exe $args"
( cd "$rb" && "$QEMU" -L "$SYS" -plugin "${CV},${CA},interval=${INTERVAL},outfile=${tb}/cachevec_train.csv" ./$exe $args > "$tb/cv.out" 2>&1 )
echo "[gapfunc] $name cachevec: $(($(wc -l < "$tb/cachevec_train.csv" 2>/dev/null || echo 1)-1)) intervals"
( cd "$rb" && "$QEMU" -L "$SYS" -plugin "${BBV},interval=${INTERVAL},outfile=${tb}/bbv_train" ./$exe $args > "$tb/bbv.out" 2>&1 )
echo "[gapfunc] $name bbv: $(grep -c '^T' "${tb}/bbv_train.0.bb" 2>/dev/null || echo 0) intervals"
echo "GAPFUNC_DONE" > "$tb/func.done"
