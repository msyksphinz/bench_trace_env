#!/usr/bin/env bash
# GAP 公式の twitter 入力(twitter_rv.net, 41.7M 頂点 / 1.468B 辺)を .sg に変換する。
# bfs/cc の 2 セルしか回さないので .wsg / _u.sg は作らない(sssp/tc は所要時間の都合で断念)。
# .el は 26GB あるので変換後に削除する。
# コンテナ(sniper-riscv)内で実行すること。
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
O="$ROOT/gap_work/official"
QEMU="$ROOT/../qemu-9.2.4/build/qemu-riscv64"; SYS="$ROOT/riscv_sysroot"
CONV="$ROOT/../gapbs/converter"
export LD_LIBRARY_PATH="$ROOT/snipersim/python_kit/intel64/lib:$ROOT/snipersim/xed_kit/lib"
export QEMU_CPU="rv64,zba=true,zbb=true,v=true,vlen=1024,vext_spec=v1.0,rvv_ta_all_1s=true,rvv_ma_all_1s=true"
cd "$O"

if [ ! -f twitter.sg ]; then
  [ -f twitter.el ] || { gunzip -c twitter_rv.net.00.gz twitter_rv.net.01.gz \
                                   twitter_rv.net.02.gz twitter_rv.net.03.gz > twitter.el; }
  ls -la twitter.el
  # 注意: このコンテナに /usr/bin/time は無い(シェル組込みの time のみ)。
  # 以前 /usr/bin/time -v を噛ませて失敗し、grep がエラーを握り潰していた。
  # 変換ログはフィルタせず全部残す。
  "$QEMU" -L "$SYS" "$CONV" -f twitter.el -b twitter.sg 2>&1 | tail -20
fi
ls -la twitter.sg
echo TWITTER_CONV_DONE
