# SPEC CPU2006 × SimPoint × QEMU × Sniper 調査まとめ

このドキュメントは、SPEC CPU2006 のシミュレーションパイプラインに関して行った一連の調査・実装・考察の記録をまとめたものだ。

---

## 全体のパイプライン構成

調査対象となったシミュレーションパイプラインは以下の通りだ。

```
SPEC CPU2006 ベンチマーク (RISC-V ELF)
    │
    ▼
QEMU (qemu-riscv64) + qemu-frontend プラグイン
    │  BBV 収集 または SIFT トレース生成
    ▼
SimPoint (K-means クラスタリング)
    │  代表区間と重みを選択
    ▼
Sniper (サイクル精度シミュレータ)
    │  ROB モデル、2 GHz、RISC-V
    ▼
sim.out / sim.stats.sqlite3
    │
    ▼
IPC 推定 (加重平均) → ipc_estimation.csv
```

---

## 調査 1: CI パイプラインの断続的失敗 (SIGPIPE / Error 141)

### 問題

CI の Phase 2 (SIFT 生成 + Sniper シミュレーション) で断続的に `Error 141` が発生していた。

```
[FAILED] 400.perlbench subcmd=1 simpoint=32546
[FAILED] 403.gcc subcmd=2 simpoint=3713
[FAILED] 445.gobmk subcmd=1 simpoint=10297
```

### 原因

`run_sift_single_simpoint.sh` 内で以下のようなパイプが使われていた。

```bash
"${SPECINVOKE}" -n | head -n ${subcmd} | tail -n 1
```

`head` が必要行を読み終えた時点でパイプを閉じるため、まだ書き込み中の `specinvoke` に **SIGPIPE** が送られ、終了コード 141 (= 128 + 13) で終了する。`set -euo pipefail` 下ではこれがエラーとして扱われ、スクリプトが中断する。

### 修正

```bash
# 修正前
cmd=$(cd "$run_dir" && "$SPECINVOKE" -n | head -n "$subcmd" | tail -n 1)

# 修正後: 全行を取得してから awk で選択 (SIGPIPE が発生しない)
subcmds=$(cd "$run_dir" && "$SPECINVOKE" -n 2>/dev/null | grep -v "^#" | grep -v "^$")
cmd=$(printf '%s\n' "$subcmds" | awk -v n="$subcmd" 'NR==n{print; exit}')
```

### 関連ブログ

- `blog_sigpipe_ci_investigation.md`

---

## 調査 2: Sniper のフロントエンドアーキテクチャ

### 概要

Sniper には命令供給経路が 2 系統ある。

| 経路 | 方式 | 対象 ISA |
|---|---|---|
| 動的バイナリ計装 | Pin (x86) / QEMU / DynamoRIO | x86、RISC-V、ARM |
| SIFT トレース再生 | `trace_frontend` | ISA 非依存 |

RISC-V の場合は「QEMU がエミュレーションしながら SIFT トレースを生成 → Sniper がトレースを再生」という 2 段構成になる。

### SIFT フォーマット

SIFT (Sniper Instruction Trace Format) は Sniper 独自のバイナリトレースフォーマットで、ISA 非依存に設計されている。

```cpp
// マジックナンバー: 0x54464953 ("SIFT")
// 命令レコード: サイズ・メモリアクセス数・分岐情報をビットフィールドで格納
// その他レコード: システムコール、スレッド生成、VA→PA マッピング等
```

x86 の Pin 方式ではシステムコールは本物の Linux syscall を呼ぶが、RISC-V の SIFT 方式では `RecOtherSyscallRequest / Response` のペアでトレースに記録し再生する。

### シミュレーションモード

Sniper は 3 段階のモードを持ち、SIFT プロトコル上でフロントエンドとバックエンドが動的に切り替える。

| モード | SIFT 命令 | 内容 |
|---|---|---|
| FAST_FORWARD | ModeIcount | 命令数カウントのみ |
| CACHE_ONLY | ModeMemory | キャッシュシミュレーション |
| DETAILED | ModeDetailed | サイクル精度 ROB シミュレーション |

SimPoint の文脈では、ウォームアップ区間 (20%) が CACHE_ONLY、詳細区間 (80%) が DETAILED に相当する。

### 関連ブログ

- `blog_sniper_frontend_architecture_part1.md`
- `blog_sniper_frontend_architecture_part2.md`

---

## 調査 3: QEMU → FIFO → Sniper のリアルタイム接続

### 動機

SIFT ファイルは 1 SimPoint あたり数百 MB 〜 数 GB になる。全ベンチマーク × 全 SimPoint 分を蓄積するとディスクを圧迫するため、FIFO (名前付きパイプ) で QEMU と Sniper を直結し、ディスクへの書き出しを省く方式を調査した。

### 実現可能性

Sniper の `trace_manager.cc` にはすでに FIFO を作成する仕組みが実装されている。

```cpp
// trace_manager.cc
String filename = m_trace_prefix + ".app" + itostr(app_id)
                + ".th" + itostr(thread_num) + ".sift";
if (create)
    mkfifo(filename.c_str(), 0600);
```

QEMU フロントエンドの `output_file=` も単なるファイルパスとして扱うため、FIFO パスを渡せばそのまま動く。

### 注意点: `detailed_target=0` の罠

QEMU フロントエンドのヘルプには `detailed_target=0` で「全区間詳細」と記載されているが、実装は以下のようになっており、ROI が命令 0 で即座に開始・終了してしまう。

```cpp
// roi_inst_count=0 のとき両条件が同時に成立する
if (!m_in_roi && roi_inst_count == fast_forward_target)  // 0==0 → ROI 開始
if ( m_in_roi && roi_inst_count == fast_forward_target + detailed_target)  // 0==0 → ROI 終了
```

このため `detailed_target=9999999999999999` (10^16) を指定することで全区間詳細シミュレーションを実現した。SPEC CPU2006 ref の最大命令数は約 10^12 なので、この値には到達しない。

### 実装したファイル

| ファイル | 内容 |
|---|---|
| `scripts/run_full_benchmark_fifo.sh` | QEMU → FIFO → Sniper のフルランスクリプト |
| `Makefile` | `run_full_<benchmark>_<subcmd>` ターゲット追加 |
| `docs/full_run_fifo_design.md` | 設計ドキュメント |

### Makefile のターゲット設計

各ベンチマークの subcmd 数をあらかじめ定義し、`run_full_403.gcc -j9` で全 9 subcmd を並列実行できるようにした。

```makefile
SUBCMD_COUNT_403.gcc := 9

define make_run_full_bench_target
run_full_$(1): $(foreach i,$(shell seq 1 $(SUBCMD_COUNT_$(1))),run_full_$(1)_$(i))
endef
$(foreach b,$(bench_lists),$(eval $(call make_run_full_bench_target,$(b))))
```

### 関連ブログ

- `blog_sniper_qemu_fifo_pipe.md`
- `docs/full_run_fifo_design.md`

---

## 調査 4: sim.stats.sqlite3 の構造と IPC 計算式

### SQLite のテーブル構造

```
prefixes: prefixid → prefixname (start / roi-begin / roi-end / stop)
names:    nameid   → (objectname, metricname)
values:   (prefixid, nameid, core, value)  ← 累積値として記録
```

### 正しい IPC の計算式

```python
instructions = performance_model.instruction_count[roi-end]
               # roi-begin は 0 なので差分不要

delta_fs     = thread.elapsed_time[roi-end] - thread.elapsed_time[roi-begin]
               # 単位: フェムト秒 (fs = 10^-15 s)

clock_period_fs = 1e15 / (freq_ghz * 1e9)
               # 2 GHz → 500,000 fs/cycle

cycles = delta_fs / clock_period_fs
ipc    = instructions / cycles
```

403.gcc subcmd=1 simpoint=1824 での検証:

```
instructions = 15,999,949
delta_fs     = 9,603,561,125,000 fs
cycles       = 9,603,561,125,000 / 500,000 = 19,207,122
IPC          = 15,999,949 / 19,207,122 = 0.8330  ← sim.out の 0.83 と一致
```

---

## 調査 5: `ipc_estimation.csv` の IPC 推定バグ

### 問題

`ipc_estimation.csv` に記録された simpoint=1824 の IPC は **0.5868** だったが、`sim.out` の値は **0.83** だった。

### バグの構造

**バグ 1: `sim.stats.json` の破損**

シェルスクリプトが `convert_sniper_sqlite.py` の stdout を同じファイルにリダイレクトしていた。

```bash
# 問題: Python が JSON を書いた後、stdout (サマリーテキスト) が先頭を上書き
"${SCRIPT_DIR}/convert_sniper_sqlite.py" sqlite3 > sim.stats.json 2>&1

# 修正: --output で明示指定
"${SCRIPT_DIR}/convert_sniper_sqlite.py" sqlite3 --output sim.stats.json 2>&1
```

**バグ 2: roi-begin の累積値を命令数として使用**

JSON 先頭が破壊されているため `re.search` が最初にヒットする `core.instructions` の値は `roi-begin` 時点の **4,000,002** (ウォームアップ 20% 区間の累積命令数) になっていた。正しくは `roi-end` の **15,999,949**。

**バグ 3: 1 GHz を仮定したクロック計算**

```python
# 誤り: 1 GHz 仮定 (1 サイクル = 1 ns = 1,000,000 fs)
cycles = time_fs / 1e6

# 正しい: 2 GHz (1 サイクル = 0.5 ns = 500,000 fs)
cycles = time_fs / 5e5
```

### 2 つのバグが偶然打ち消し合った

| 命令数 | 時間 | クロック | サイクル | IPC |
|---|---|---|---|---|
| roi-begin: 4,000,002 | roi-begin 絶対値 | **1 GHz** | 6,817,086 | **0.5868** (バグ) |
| roi-end Δ: 15,999,949 | Δ | 2 GHz | 19,207,122 | **0.8330** (正解) |
| roi-begin: 4,000,002 | roi-begin 絶対値 | 2 GHz | 13,634,172 | 0.2934 |
| roi-end Δ: 15,999,949 | Δ | 1 GHz | 9,603,561 | 1.6660 |

バグ 2 (命令数が 1/4) とバグ 3 (サイクル数が 1/2) が逆方向に作用し、単独では 0.29 や 1.67 になるところが重なって「それらしい」0.59 に偶然収まっていた。

### 修正後の影響

```
全 subcmd 加重平均 IPC:  旧 0.608 → 新 0.830
subcmd=1 加重平均 IPC:  旧 0.574 → 新 0.844
```

### estimate_ipc.py の修正

```python
# 修正後の get_ipc() 優先順位
# 1. sim.out           ← Sniper 自身が算出した値、常に正しい
# 2. sim.stats.sqlite3 ← 正しい式で読めば正確
# 3. sim.stats.json    ← 破損の可能性あり、廃止
```

### 関連ブログ

- `blog_ipc_estimation_bug.md`

---

## 調査 6: SimPoint 推定 IPC と full-run 実測 IPC の乖離

### 比較結果

403.gcc subcmd=1 について:

| 方法 | IPC |
|---|---|
| SimPoint 加重平均 (修正後) | 0.844 |
| full-run 実測 | 0.355 |
| 乖離 | +0.489 (約 2.4 倍) |

### 原因: K-means のサンプリングバイアス

キャッシュ統計を比較すると原因が明確になる。

| simpoint | weight | IPC | L2 miss率 | DRAM mpki |
|---|---|---|---|---|
| 1824 | 0.195 | 0.83 | 5.3% | 1.5 |
| 2260 | 0.186 | 1.75 | 2.4% | 0.2 |
| 1433 | 0.043 | 0.04 | 99.6% | 227.4 |
| **SimPoint 加重平均** | | **0.84** | **31%** | **15.0** |
| **full-run** | | **0.36** | **52%** | **17.1** |

最高ウェイトの 2 つ (simpoint 1824, 2260、合計ウェイト 38%) の L2 miss 率は 5.3% と 2.4% だが、full-run の L2 miss 率は 52% に達している。

BBV K-means の構造的な偏りが原因だ。

```
計算集約フェーズ (最適化ループ等):
  → 少数の基本ブロックが高頻度で繰り返す
  → BBV 空間で密集 → K-means のクラスタ中心に選ばれやすい
  → 高 weight → 高 IPC

メモリ集約フェーズ (AST 走査・シンボルテーブル探索等):
  → 多様な基本ブロックが散発的に実行
  → BBV 空間で拡散 → K-means に選ばれにくい
  → 低 weight → 低 IPC (0.04 等) だが平均を引き下げない
```

「ウォームアップ不足で SimPoint IPC が下がるはず」という直感は正しいが、そのウォームアップ効果よりもサンプリングバイアス (高 IPC 区間の過大代表) の効果が大きいため、逆転が生じている。

### 関連ブログ

- `blog_simpoint_vs_fullrun_ipc.md`
- `blog_simpoint_sampling_bias.md`

---

## 調査 7: K-means クラスタリングの仕組み

### アルゴリズム

K-means はユークリッド距離を使って K 個のクラスタにデータを分類する反復アルゴリズムだ。

```
1. K 個の重心をランダムに初期化
2. 各データ点を最近傍の重心に割り当て
3. 各クラスタの平均を新しい重心に更新
4. 重心が変化しなくなるまで 2-3 を繰り返す
```

### SimPoint での使われ方

各インターバルを BBV (Basic Block Vector) というベクトルで表現し、K-means でクラスタリングする。各クラスタから重心に最も近いインターバルを「代表区間」として選び、クラスタサイズに比例したウェイトを与える。

### K-means の限界

- **球状クラスタを仮定**: 細長い分布や不規則な形には対応が悪い
- **K を事前に決める必要がある**: 最適な K は BIC 等で推定
- **局所最適解**: 初期値依存
- **密集領域の過大代表**: 繰り返し多い計算集約フェーズが選ばれやすい

### 関連ブログ

- `blog_kmeans_simpoint.md`

---

## 調査 8: BBV の限界を補う関連研究

SimPoint の「PC のみ使う BBV」の限界は国際学会でも長く研究されているテーマだ。

### Memory Access Vectors (MAV)
**Caculo et al. / ISCA 2025 Workshop**

BBV に加えて「各インターバルでアクセスした物理メモリブロック」をベクトル化して K-means に組み込む手法。間接メモリアクセスが多い `523.xalancbmk_r` でサンプリング精度が **80% → 98%** に改善された。

### Reuse Distance Vectors (RDV)
**Shen et al. / Journal of Systems Architecture 2018**

BBV の代わりに **再利用距離** (同一アドレスが再参照されるまでのユニークアクセス数) をベクトル化してクラスタリングする。キャッシュミス率との相関が強く、BBV ベースと比べてキャッシュミス率の推定誤差を **79% 削減** (平均相対誤差 1.08%)。

### MICA
**Hoste, Eeckhout / IEEE Micro 2007**

命令ミックス・ILP・メモリ作業セット・分岐挙動など**複数の特徴量**を Pin で計測し、PCA で次元削減してからクラスタリングする。BBV の「制御フローのみ」という制約を多次元化で補う。

### SMARTS
**Wunderlich et al. / ISCA 2003**

クラスタリングではなく**統計的無作為サンプリング**。等間隔にサンプリング窓を置き、信頼区間理論に基づいて必要サンプル数を決定する。統計的に偏りのない推定が可能だが、フェーズの解釈はできない。

### 各アプローチの比較

| 手法 | 特徴量 | 方式 | 対 BBV の改善点 |
|---|---|---|---|
| SimPoint | PC (BBV) | K-means | (基準) |
| MAV (2025) | PC + メモリブロック | K-means | メモリアクセスパターンを捕捉 |
| RDV (2018) | 再利用距離 | K-means | キャッシュ挙動を直接捕捉 |
| MICA (2007) | 多次元特徴量 | PCA + K-means | 多面的な実行特性を捕捉 |
| SMARTS (2003) | なし | 統計サンプリング | 偏りのない推定 |

---

## 発見された問題と修正一覧

| # | 問題 | 修正ファイル | 内容 |
|---|---|---|---|
| 1 | CI Error 141 (SIGPIPE) | `run_sift_single_simpoint.sh` | `head` パイプを `awk` に変更 |
| 2 | `detailed_target=0` の罠 | `run_full_benchmark_fifo.sh` | `9999999999999999` に変更 |
| 3 | `sim.stats.json` 破損 | `run_sift_single_simpoint.sh`, `run_full_benchmark_fifo.sh` | stdout リダイレクト廃止、`--output` オプション使用 |
| 4 | IPC 計算バグ (1 GHz 仮定) | `estimate_ipc.py` | `extract_ipc_from_sqlite` に置換、2 GHz 対応 |
| 5 | IPC 計算バグ (roi-begin 値使用) | `estimate_ipc.py` | roi-end / roi-begin 差分を正しく計算 |
| 6 | `get_ipc()` の優先順位 | `estimate_ipc.py` | sim.stats.json 優先 → sim.out 優先に変更 |
| 7 | `run_full_<bench>` が subcmd=1 のみ | `Makefile` | 全 subcmd に依存するターゲットを生成 |

---

## 今後の課題

1. **403.gcc 以外のベンチマークでのフルラン実行と SimPoint との比較**
   サンプリングバイアスが 403.gcc に特有なのか、他のベンチマーク (特に 400.perlbench、483.xalancbmk) でも同様に現れるかを確認する。

2. **RDV や MAV の実装と評価**
   本パイプラインに再利用距離ベースのサンプリングを組み込み、BBV ベース SimPoint との精度を定量比較する。

3. **ウォームアップ区間長の影響調査**
   現在は 20% ウォームアップを使用しているが、メモリ集約型ベンチマークに対してより長いウォームアップが有効かどうかを full-run と比較する。

4. **全 9 subcmd のフルラン完了**
   403.gcc subcmd=1 (run3) は完了している。残り 8 subcmd を実行し、SimPoint 推定との乖離をサブコマンド別に分析する。
