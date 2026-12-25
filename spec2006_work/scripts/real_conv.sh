#!/usr/bin/env bash
# GAP 公式入力の twitter / web は数千万頂点・十数億辺で QEMU+Sniper には大きすぎるため、
# 同じ性質(べき乗則・コミュニティ構造)を持つ実グラフを扱えるサイズで代替する。
#   twitter 代替 = soc-Pokec   (SNAP, 1.63M 頂点 / 30.6M 有向辺, ソーシャルグラフ)
#   web     代替 = web-Google  (SNAP, 0.88M 頂点 / 5.1M 有向辺, Web リンクグラフ)
# 各入力について .sg(有向) / .wsg(重み付き, sssp 用) / _u.sg(対称化, tc 用) を作る。
# コンテナ(sniper-riscv)内で実行すること。
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
R="$ROOT/gap_work/real"
QEMU="$ROOT/../qemu-9.2.4/build/qemu-riscv64"; SYS="$ROOT/riscv_sysroot"
CONV="$ROOT/../gapbs/converter"
export LD_LIBRARY_PATH="$ROOT/snipersim/python_kit/intel64/lib:$ROOT/snipersim/xed_kit/lib"
export QEMU_CPU="rv64,zba=true,zbb=true,v=true,vlen=1024,vext_spec=v1.0,rvv_ta_all_1s=true,rvv_ma_all_1s=true"
cd "$R"

# コメント行(#)を落として .el に。converter は拡張子で形式を決める。
[ -f pokec.el  ] || zcat soc-Pokec.txt.gz  | grep -v '^#' > pokec.el
[ -f google.el ] || zcat web-Google.txt.gz | grep -v '^#' > google.el
wc -l pokec.el google.el

for g in pokec google; do
  [ -f ${g}.sg   ] || "$QEMU" -L "$SYS" "$CONV" -f ${g}.el -b ${g}.sg      2>&1 | grep -a "Graph has\|Time"
  [ -f ${g}.wsg  ] || "$QEMU" -L "$SYS" "$CONV" -f ${g}.el -w -b ${g}.wsg  2>&1 | grep -a "Graph has\|Time"
  [ -f ${g}_u.sg ] || "$QEMU" -L "$SYS" "$CONV" -f ${g}.el -s -b ${g}_u.sg 2>&1 | grep -a "Graph has\|Time"
  echo "[conv] $g done"
done
ls -la *.sg *.wsg
echo REAL_CONV_DONE
