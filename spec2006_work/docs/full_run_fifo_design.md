# Full-Run FIFO Design: QEMU → FIFO → Sniper

## 動機 (Motivation)

既存の SimPoint フローでは以下の問題がある:

1. **ディスク消費**: SIFT ファイルをディスクに書き出す。1 ベンチマーク × 複数 SimPoint × 複数サブコマンドで数十〜数百 GB になりうる。
2. **ワークフロー複雑性**: BBV 収集 → SimPoint 解析 → SIFT 生成 → Sniper シミュレーション という多段階が必要。
3. **SimPoint バイアス**: サンプリングによる近似であり、ベンチマーク全体の挙動を正確に反映しない場合がある。

新フローでは SIFT ファイルをディスクに書き出さず、QEMU と Sniper を FIFO で直結することで上記を解決する。

---

## フロー設計図

```
RISC-V ELF バイナリ (SPEC CPU2006)
    │
    ▼
QEMU ユーザランドエミュレーション (qemu-riscv64)
    │  qemu-frontend プラグイン
    │  fast_forward_target=0, detailed_target=0 (全区間詳細)
    │  output_file=/tmp/sniper_fifo_XXXXXX/trace.app0.th0
    ▼
FIFO (/tmp/sniper_fifo_XXXXXX/trace.app0.th0.sift)
    │  カーネルバッファ経由のリアルタイム転送
    ▼
Sniper (standalone trace-input モード)
    │  --traces=/tmp/sniper_fifo_XXXXXX/trace.app0.th0
    │  findtrace() が .sift を付加してFIFOを検出
    ▼
sim.out / sim.stats.sqlite3 (シミュレーション結果)
```

**起動順序**: Sniper を先にバックグラウンドで起動(FIFO 読み待ち) → QEMU をフォアグラウンドで起動 → QEMU 終了後 Sniper の完了を wait

---

## 既存フローとの比較

| 項目 | SimPoint フロー | 新 FIFO フロー |
|------|----------------|---------------|
| 必要な前処理 | BBV 収集 → SimPoint 解析 | 不要 |
| SIFT ファイル | ディスクに書き出し (数 GB) | 不要 (FIFO のみ) |
| シミュレーション範囲 | SimPoint サンプル区間のみ | 全区間 |
| 精度 | 統計的近似 | 完全 (ただし時間がかかる) |
| ディスク使用量 | 大 | 小 (結果のみ) |
| 実行時間 | 短い (サンプル区間のみ) | 長い (全命令) |
| 適用場面 | 高速な IPC 推定 | 正確なフル実行検証 |

---

## FIFO の仕組み

### Sniper の `--traces=` オプション

`run-sniper` スクリプトの `findtrace()` 関数は、指定されたパスに `.sift` サフィックスを付加して
ファイルの存在確認を行う:

```python
def findtrace(trace, suffix = '.sift'):
    dirnames = (curdir, os.getenv('BENCHMARKS_TRACES', '.'), ...)
    return findfile(trace, suffix, dirnames, ('.', 'traces'))
```

`os.path.exists()` は FIFO (名前付きパイプ) に対しても `True` を返すため、
FIFO ファイルが存在する限り通常のファイルと同様に扱われる。

### QEMU フロントエンドプラグインの `output_file=`

既存の `run_sift_single_simpoint.sh` での使用例:

```bash
"${QEMU}" ${QEMU_FLAGS} \
  -plugin "${QEMU_FRONTEND_PLUGIN}",verbose=on,response_files=off,\
fast_forward_target=${fast_forward_target},detailed_target=${detailed_target},\
output_file="${output_base}" \
  ${cmd_for_qemu}
```

新フローでは `fast_forward_target=0,detailed_target=9999999999999999` を指定し、
全区間を詳細シミュレーション対象とする。

**注意: `detailed_target=0` は使用不可**

ヘルプテキストには "default = 0 = all" と記載されているが、実装は以下のようになっており、
`detailed_target=0` を指定すると ROI が即座に開始・終了してしまう。

```cpp
// qemu_frontend.cc:75-83
if (!m_in_roi && roi_inst_count == m_fast_forward_target) {
    // ROI 開始 → m_in_roi = true
}
if (m_in_roi && roi_inst_count == m_fast_forward_target + m_detailed_target) {
    // ROI 終了: roi_inst_count == 0+0 == 0 で即成立
    m_control->setInstrumentationMode(Sift::ModeStop);
}
```

`roi_inst_count=0` の同一イテレーションで両条件が成立するため、SIFT データが不完全な
まま FIFO が閉じられ、Sniper 側で zlib デコーダがアサーション失敗する
(`zfstream.cc: Assertion 'ret == Z_OK' failed`)。

回避策として `detailed_target=9999999999999999`（10^16 命令）を指定する。
SPEC CPU2006 ref ワークロードは最大でも約 10^12 命令程度なので、この値には到達しない。

### 命名規則

Sniper の trace_manager は以下の命名規則で SIFT ファイルを扱う:

- トレースファイル: `<prefix>.app0.th0.sift`
- (response_files=off の場合、レスポンスファイルは不要)

したがって:
- FIFO 作成: `mkfifo ${FIFO_PREFIX}.app0.th0.sift`
- Sniper 指定: `--traces=${FIFO_PREFIX}.app0.th0`  (`.sift` は findtrace が付加)
- QEMU 指定: `output_file=${FIFO_PREFIX}.app0.th0`  (プラグインが `.sift` を付加)

---

## 実装ファイル

### `spec2006_work/scripts/run_full_benchmark_fifo.sh`

メインシェルスクリプト。

**引数**:
- `$1`: ベンチマーク名 (例: `429.mcf`)
- `$2`: サブコマンドインデックス (1 始まり)

**環境変数**:

| 変数名 | 説明 |
|--------|------|
| `SPEC_ROOT` | SPEC CPU2006 インストールディレクトリ |
| `SPECINVOKE` | specinvoke バイナリのパス |
| `SNIPER_ROOT` | Sniper ルートディレクトリ |
| `SIMULATION_DIR` | シミュレーション結果出力先 |
| `QEMU` | qemu-riscv64 コマンド名 |
| `QEMU_FLAGS` | QEMU 共通フラグ (例: `-L /riscv-linux/sysroot`) |
| `QEMU_CPU_OPTIONS` | QEMU CPU オプション (RVV 等) |
| `QEMU_FRONTEND_PLUGIN` | qemu-frontend プラグイン .so パス |
| `SNIPER_CONFIG_DIR` | Sniper 設定ファイルディレクトリ |
| `SNIPER_SIM_LD_PATH` | (任意) Sniper 用 LD_LIBRARY_PATH |
| `PIN_HOME` | (任意) Pin ホームディレクトリ |

**出力先**: `${SIMULATION_DIR}/<benchmark>/full_run/subcmd_<N>_run<M>/`
- 同じサブコマンドを複数回実行した場合は `run<M>` の番号が増える。

**処理の流れ**:
1. 引数・環境変数チェック
2. `specinvoke -n` でサブコマンド取得・パース
3. 出力ディレクトリ作成 (重複防止のため連番付き)
4. ベンチマーク実行ディレクトリをコピー
5. `mktemp -d` で一時ディレクトリ作成 → `mkfifo` で FIFO 作成
6. `trap cleanup EXIT` でクリーンアップを保証
7. Sniper をバックグラウンドで起動
8. QEMU をフォアグラウンドで起動
9. `wait $SNIPER_PID` で完了を待機
10. `sim.out` 存在確認
11. SQLite → JSON 変換 (あれば)
12. FIFO 削除 (trap による自動クリーンアップ)

### `spec2006_work/Makefile` への追記

```makefile
# 集約ターゲット (全ベンチマーク、subcmd=1)
run_full: $(RUN_FULL_TARGETS)

# ベンチマーク別ターゲット (subcmd=1)
$(RUN_FULL_TARGETS): ...

# 個別ターゲット: run_full_<benchmark>_<subcmd>
run_full_%:
    $(eval benchmark := ...)
    $(eval subcmd    := ...)
    ...
```

---

## 使い方

### 特定ベンチマークのサブコマンド 1 を実行

```bash
cd spec2006_work
make run_full_429.mcf_1
```

### 特定ベンチマークのサブコマンド 2 を実行

```bash
make run_full_445.gobmk_2
```

### 全ベンチマーク (subcmd=1) を並列実行

```bash
make -j4 run_full
```

### 環境変数を上書きして実行

```bash
SIMULATION_DIR=/scratch/results make run_full_401.bzip2_1
```

### スクリプトを直接実行

```bash
SPEC_ROOT=./spec2006_installed \
SPECINVOKE=./spec2006_installed/bin/specinvoke \
SNIPER_ROOT=./snipersim \
SIMULATION_DIR=./sniper_results \
QEMU=qemu-riscv64 \
QEMU_FLAGS="-L /riscv-linux/sysroot" \
QEMU_CPU_OPTIONS="rv64,zba=true,zbb=true,v=true,vlen=1024,vext_spec=v1.0,rvv_ta_all_1s=true,rvv_ma_all_1s=true" \
QEMU_FRONTEND_PLUGIN=./snipersim/frontend/qemu-frontend/libqemu-frontend.so \
SNIPER_CONFIG_DIR=./snipersim/config \
./scripts/run_full_benchmark_fifo.sh 429.mcf 1
```

---

## 注意事項

- QEMU が生成する SIFT データを Sniper がリアルタイムで消費するため、**QEMU と Sniper の速度差**に注意。
  QEMU が速すぎる場合、カーネルの FIFO バッファ (デフォルト 64 KB) が詰まり QEMU がブロックする。
  これは正常動作であり、デッドロックではない。
- **Sniper を先に起動すること**。Sniper が FIFO を開くまで QEMU の FIFO への書き込みはブロックされる
  (これが正しい同期メカニズムになっている)。
- `response_files=off` を指定することで Sniper → QEMU の逆方向 FIFO が不要になる。
- 全区間シミュレーションのため、SimPoint フローと比べて**実行時間が大幅に長くなる**。
- `trap cleanup EXIT` により、スクリプトが中断・エラー終了した場合でも FIFO と一時ディレクトリは削除される。
