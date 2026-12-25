set -e
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
cd "$ROOT/gap_work/road"
QEMU="$ROOT/../qemu-9.2.4/build/qemu-riscv64"
export LD_LIBRARY_PATH="$ROOT/snipersim/python_kit/intel64/lib:$ROOT/snipersim/xed_kit/lib"
export QEMU_CPU="rv64,zba=true,zbb=true,v=true,vlen=1024,vext_spec=v1.0,rvv_ta_all_1s=true,rvv_ma_all_1s=true"
CV="$ROOT/../qemu-9.2.4/build/contrib/plugins/libcachevec.so"
CA="iblksize=64,iassoc=4,icachesize=32768,dblksize=64,dassoc=8,dcachesize=32768,l2blksize=64,l2assoc=16,l2cachesize=1048576"
BFS="$ROOT/../gapbs/bfs"; SYS="$ROOT/riscv_sysroot"
export OMP_NUM_THREADS=1
"$QEMU" -L "$SYS" -plugin "${CV},${CA},interval=100000000,outfile=calib_bfs_n8.csv" "$BFS" -f road_fla.sg -n 8 > calib_bfs_n8.out 2>&1
echo "intervals(x100M instr): $(($(wc -l < calib_bfs_n8.csv)-1))"
echo "--- bfs.out tail (trial times) ---"; tail -6 calib_bfs_n8.out
echo "--- total L2 miss / acc ---"; awk -F, 'NR>1{a+=$6;m+=$7}END{printf "l2_acc=%d l2_miss=%d MPKI=%.1f\n",a,m,m/(NR-1)/1e5}' calib_bfs_n8.csv
