#!/usr/bin/env bash
# GAP 公式の web 入力(sk-2005, 50.6M 頂点 / 1.949B 辺)を変換し、bfs / cc の 2 セルを回す。
#
# メモリ: 19.5億辺の辺リストが約16GB、CSR 構築でさらに約16GB 必要で、本機(31GB)では
#         素通しだと OOM する。converter の -m (in_place, 構築時のメモリ削減)を付ける。
# ディスク: .mtx の展開に約40GB。変換に成功したら即削除して .sg(約16GB)だけ残す。
# 失敗検知: 各段で成果物の存在を確認し、無ければ即 exit する(ログのフィルタはしない)。
# sssp/bc/pr/tc は full run が数週間になるため対象外。
set -u
ROOT=/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work
O="$ROOT/gap_work/official"
IMG=sniper-riscv
DR="docker run --rm -v $HOME:$HOME --user $(id -u):$(id -g) -w $ROOT $IMG"

if [ ! -f "$O/web.sg" ]; then
  echo "[web] === 展開 $(date +%H:%M:%S)"
  if [ ! -f "$O/sk-2005/sk-2005.mtx" ]; then
    tar -xzf "$O/sk-2005.tar.gz" -C "$O" || { echo "[web] 展開 FAILED"; exit 1; }
  fi
  ls -la "$O/sk-2005/"
  df -h /home | tail -1

  echo "[web] === 変換 $(date +%H:%M:%S)"
  $DR bash -c "
    export LD_LIBRARY_PATH=$ROOT/snipersim/python_kit/intel64/lib:$ROOT/snipersim/xed_kit/lib
    export QEMU_CPU='rv64,zba=true,zbb=true,v=true,vlen=1024,vext_spec=v1.0,rvv_ta_all_1s=true,rvv_ma_all_1s=true'
    cd $O && $ROOT/../qemu-9.2.4/build/qemu-riscv64 -L $ROOT/riscv_sysroot \
      $ROOT/../gapbs/converter -m -f sk-2005/sk-2005.mtx -b web.sg"
  [ -s "$O/web.sg" ] || { echo "[web] 変換 FAILED (web.sg が無い)"; exit 1; }
  ls -la "$O/web.sg"
  rm -rf "$O/sk-2005"
  df -h /home | tail -1
fi

for cell in "gapwebbfs bfs" "gapwebcc cc"; do
  set -- $cell
  name="$1"; exe="$2"
  echo "[web] === $name start $(date +%H:%M:%S)"
  bash "$ROOT/scripts/gap_cell.sh" "$name" "$exe" official/web.sg 1
  if [ -f "$ROOT/train_bridge/$name/pipeline.done" ]; then
    echo "[web] $name DONE $(date +%H:%M:%S)"
    python3 "$ROOT/scripts/train_bias_gap.py" "$name"
    # 完了したセルのグラフ複製を回収する(1 セル 16GB, 放置するとディスクが尽きる)
    rm -rf "$ROOT/train_bridge/$name/fullrun/run_dir" \
           "$ROOT/train_bridge/$name/fullrun/run_base_ref_gcc.0000" \
           "$ROOT/train_bridge/$name/run_base_ref_gcc.0000/web.sg"
  else
    echo "[web] $name FAILED $(date +%H:%M:%S)"
  fi
  df -h /home | tail -1
done
echo WEB_ALL_DONE
