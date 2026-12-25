# Sniper Simulator のフロントエンドアーキテクチャを読む

Sniper Simulator のサイクル計算がどうなっているか気になって、ソースを読んでみた。
特に ROB タイマー (`rob_timer.cc`) 周辺の、フェッチ・デコード・ディスパッチ・イシューのサイクル構成と、プリフェッチャの実装を中心にまとめておく。

## ROB タイマーの構造

実装の本体は `common/performance_model/performance_models/rob_performance_model/rob_timer.cc` で、約1054行ある。

各 ROB エントリ (`RobEntry`) には以下の時刻フィールドが入っている。

| フィールド | 意味 |
|---|---|
| `dispatched` | ROB へのディスパッチ時刻 |
| `ready` | 依存関係が解決され実行可能になった時刻 |
| `issued` | 実行ユニットへのイシュー時刻 |
| `done` | 実行完了・コミット可能になった時刻 |
| `addressReady / addressReadyMax` | ストアのアドレス生成完了時刻 |

フロントエンドのストール管理はシンプルで、`frontend_stalled_until` という `SubsecondTime` 型の変数1つで表現されている。

```cpp
// rob_timer.h (Line 66)
SubsecondTime frontend_stalled_until;  // ストール解消時刻
bool in_icache_miss;                   // I-キャッシュミス中フラグ
```

I-キャッシュミスと分岐予測ミスのどちらもこの変数に収束する形になっている。

```cpp
// I-キャッシュミス (rob_timer.cc:494)
frontend_stalled_until = now + uop.getICacheLatency();

// 分岐予測ミス (rob_timer.cc:705)
frontend_stalled_until = now + (misprediction_penalty - 2);
```

## メインループ

メインループは `execute()` 関数 (rob_timer.cc:889-968) に実装されており、1サイクルごとに次の3つを順に処理する。

```
doDispatch()  (rob_timer.cc:915)  フロントエンドバッファ → ROB へのディスパッチ
doIssue()     (rob_timer.cc:916)  準備完了命令を実行ユニットへイシュー
doCommit()    (rob_timer.cc:917)  ROB ヘッドから完了命令をコミット
```

サイクル進行はイベント駆動で、次のイベントまで一気にスキップできる (`skip = next_event - now`)。次イベントがなければ1サイクルずつ進める (`skip = now.getPeriod()`)。

## パイプラインステージ

パイプライン全体の構成はこうなっている。

```
Fetch → Decode → Dispatch → Issue → Execute → Commit
```

一点注意があって、デコードステージは明示的にはモデル化されていない。
コード中のコメント (rob_timer.cc:913) にも「Decode stage is not modeled, assumes the decoders can keep up with (up to) dispatchWidth uops per cycle」とある。ディスパッチ幅以内なら常に追いつけると仮定しているということだ。

### Fetch

I-キャッシュヒット時はその레이テンシを加算する。ミスが発生すると `frontend_stalled_until` まで次のディスパッチがブロックされる。フェッチされた命令はプリ ROB バッファに積まれてディスパッチを待つ。

### Dispatch

`doDispatch()` (rob_timer.cc:452-579) が担当する。1サイクルに最大 `dispatchWidth` 命令をディスパッチするが、以下の条件をすべて満たす必要がある。

- ROB に空きがある (`m_num_in_rob < windowSize`)
- RS エントリに空きがある (`m_rs_entries_used < rsEntries`)
- `now >= frontend_stalled_until`（I-キャッシュミス・分岐予測ミスからの回復済み）

ディスパッチされると、エントリに時刻が刻まれる。

```cpp
entry->dispatched = now;
entry->ready = max(entry->ready, now + 1);  // 最低でも次サイクルには実行可能
```

### Issue

`doIssue()` (rob_timer.cc:712-844) が担当する。`entry->ready <= now` になった命令を実行ユニットへ送る。

メモリ命令についてはロードキュー・ストアキューの空き確認も行う。

```cpp
load_queue.hasFreeSlot(now)   // ロードキュー空き (rob_timer.cc:767)
store_queue.hasFreeSlot(now)  // ストアキュー空き (rob_timer.cc:773)
```

アドレス曖昧性解消 (`address_disambiguation`) が無効の場合、未解決ストアがあると後続ロードはブロックされる。

実行レイテンシはこう計算される。

```cpp
SubsecondTime cycle_depend = now + uop.getExecLatency();  // (rob_timer.cc:614)
SubsecondTime cycle_done   = cycle_depend + 1ul;          // (rob_timer.cc:615)
```

### Commit

`doCommit()` (rob_timer.cc:846-887) が担当する。ROB ヘッドの命令で `done <= now` になったものをインオーダで最大 `commitWidth` 命令コミットする。Nehalem 設定では `commitWidth = 128` と非常に大きい。

## CPI スタック

`rob_timer.cc` では CPI の内訳をコンポーネントごとに追跡している。

| 変数 | 意味 |
|---|---|
| `m_cpiBase` | ストールなしのベース CPI |
| `m_cpiBranchPredictor` | 分岐予測ミスによる損失 |
| `m_cpiSerialization` | シリアライズ命令による損失 |
| `m_cpiRSFull` | RS フルによる損失 |
| `m_cpiInstructionCache[h]` | I-キャッシュレベル別の損失 |
| `m_cpiDataCache[h]` | D-キャッシュレベル別の損失 |

## フロントエンドストール条件

ストール条件をまとめるとこうなる。

| 条件 | 影響 | 解消のきっかけ |
|---|---|---|
| I-キャッシュミス | ディスパッチ停止 | `now >= frontend_stalled_until` |
| 分岐予測ミス | フラッシュ + ディスパッチ停止 | ペナルティサイクル経過 |
| ROB フル | ディスパッチ停止 | コミットによる空き |
| RS フル | ディスパッチ停止 | イシュー後の RS 解放 |
| ロードキューフル | ロードのイシュー停止 | ロード完了 |
| ストアキューフル | ストアのイシュー停止 | ストア完了 |

## 分岐予測器

インターフェースは `common/performance_model/branch_predictor.h` で定義されている。

```cpp
predict(bool indirect, IntPtr ip, IntPtr target);
update(predicted, actual, indirect, ip, target);
getMispredictPenalty();
```

Nehalem 設定では `pentium_m` タイプを使う。実装は `common/performance_model/branch_predictors/` 以下にある。

- `pentium_m_branch_predictor.h` — 複合予測器 (デフォルト)
- `pentium_m_bimodal_table.h` — バイモーダルテーブル
- `pentium_m_global_predictor.h` — グローバル履歴予測器
- `pentium_m_indirect_branch_target_buffer.h` — 間接分岐 BTB
- `pentium_m_loop_branch_predictor.h` — ループ分岐予測器

ミスペナルティは Nehalem 設定で 8 サイクル (`nehalem.cfg:24`)。

## プリフェッチャ

### インフラの構造

`SimplePrefetcher` / `GhbPrefetcher` / `A53Prefetcher` はすべて `cache_cntlr.cc` の `CacheCntlr` クラスに組み込まれており、**全キャッシュレベルに対して共通のインフラ**が使われている。`memory_manager.cc:138` では L1_ICACHE も含む全キャッシュレベルに対して `prefetcher` 設定フィールドを読み込んでいる。

```cpp
// memory_manager.cc:138
Sim()->getCfg()->getStringArray("perf_model/" + configName + "/prefetcher", core->getId())
```

`configName` は L1_ICACHE なら `"l1_icache"`、L1_DCACHE なら `"l1_dcache"` になるため、`[perf_model/l1_icache]` セクションに `prefetcher = simple` と書けば I-キャッシュにも同じプリフェッチャが接続される仕組みだ。

プリフェッチャの学習・発行は `cache_cntlr.cc:595` の `trainPrefetcher()` 内で行われ、I-キャッシュアクセス (`MemComponent::L1_ICACHE`) が発生した際も同じコードパスを通る。

### 標準設定での状況

ただし、`base.cfg:139` では `[perf_model/l1_icache]` に `prefetcher = none` がデフォルトとして設定されており、Nehalem をはじめ主要な設定ファイルはすべてこれを継承している。

```
# base.cfg:139
[perf_model/l1_icache]
  prefetcher = none

# nehalem.cfg:87 (l3_cache 側も none)
[perf_model/l3_cache]
  prefetcher = none
```

唯一の例外は `cortex-a53.cfg` で、`[perf_model/l1_dcache]` に `prefetcher = a53prefetcher` が設定されているが、これも D-キャッシュ側のみだ。

### Simple プリフェッチャ

実装は `common/core/memory_subsystem/parametric_dram_directory_msi/simple_prefetcher.h`。
`prefetcher.cfg` では `[perf_model/l2_cache/prefetcher/simple]` として L2 に接続する例が示されている。

前回のミスアドレスとのストライドを外挿して、`num_prefetches` 個のキャッシュラインを先読みする。

```
flows                 = 16
num_prefetches        = 4
stop_at_page_boundary = true
flows_per_core        = false
```

### GHB (Global History Buffer) プリフェッチャ

実装は `common/core/memory_subsystem/parametric_dram_directory_msi/ghb_prefetcher.h`。
512 エントリの循環バッファにアドレス差分 (delta) を記録し、パターンマッチングで先読みアドレスを生成する。

### Cortex A53 プリフェッチャ

`common/core/memory_subsystem/parametric_dram_directory_msi/a53prefetcher.h` に実装。
`cortex-a53.cfg` では `[perf_model/l1_dcache/prefetcher]` に接続される。

### 命令プリフェッチャとしての利用可能性

インフラ上は `[perf_model/l1_icache]` に `prefetcher = simple` を設定するだけで I-キャッシュへのミス駆動型ストライドプリフェッチャが機能する。ただしこれは FDIP のような「分岐予測主導の先行フェッチ」ではなく、I-キャッシュミスが発生してから次のラインを先読みする**リアクティブ型**の動作になる。FTQ を使った真の命令プリフェッチャは実装されていない。

プリフェッチャ共通インターフェース (`prefetcher.h:13`):

```cpp
vector<IntPtr> getNextAddress(IntPtr current_address, core_id_t core_id);
```

## Nehalem 設定のパラメータ

参考までに `config/nehalem.cfg` と `config/rob.cfg` の主なパラメータをまとめておく。

`nehalem.cfg`:

| パラメータ | 値 |
|---|---|
| `dispatch_width` | 4 uops/cycle |
| `window_size` (ROB) | 128 エントリ |
| `misprediction_penalty` | 8 サイクル |
| I-キャッシュ | 32 KB / 4-way / 4 サイクル |
| L1 D-キャッシュ | 32 KB / 8-way / 4 サイクル |
| L2 キャッシュ | 256 KB / 8-way |

`rob.cfg`:

| パラメータ | 値 |
|---|---|
| `commit_width` | 128 |
| `rs_entries` | 36 |
| `outstanding_loads` | 48 |
| `outstanding_stores` | 32 |
| `store_to_load_forwarding` | true |
| `address_disambiguation` | true |
| `issue_contention` | true |
