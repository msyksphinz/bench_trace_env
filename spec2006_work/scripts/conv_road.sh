set -e
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
cd "$ROOT/gap_work/road"
QEMU="$ROOT/../qemu-9.2.4/build/qemu-riscv64"
export LD_LIBRARY_PATH="$ROOT/snipersim/python_kit/intel64/lib:$ROOT/snipersim/xed_kit/lib"
export QEMU_CPU="rv64,zba=true,zbb=true,v=true,vlen=1024,vext_spec=v1.0,rvv_ta_all_1s=true,rvv_ma_all_1s=true"
CONV="$ROOT/../gapbs/converter"; SYS="$ROOT/riscv_sysroot"
echo "== .sg (unweighted) =="; "$QEMU" -L "$SYS" "$CONV" -f FLA.gr -b road_fla.sg 2>&1 | tail -4
echo "== .wsg (weighted) =="; "$QEMU" -L "$SYS" "$CONV" -f FLA.gr -w road_fla.wsg 2>&1 | tail -4
ls -la road_fla.*
