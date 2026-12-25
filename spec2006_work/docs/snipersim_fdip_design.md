# Sniper Simulator に FDIP (Fetch Directed Instruction Prefetching) を実装する

前回は Sniper の `rob_timer.cc` を読んで、フロントエンドのサイクル計算がどうなっているかを整理した。
今回はその続きとして、現在の実装に FDIP のようなモダンな命令プリフェッチを追加するとどうなるかを検討してみる。

## 現在のモデルの限界

まず Sniper の現状のフロントエンドモデルを改めて確認する。

なお、Sniper の `SimplePrefetcher` / `GhbPrefetcher` / `A53Prefetcher` は `cache_cntlr.cc` に組み込まれており、インフラとしては L1_ICACHE も含む全キャッシュレベルに接続可能な構造になっている (`memory_manager.cc:138`)。設定ファイルで `[perf_model/l1_icache]` に `prefetcher = simple` と書けば I-キャッシュへのミス駆動型プリフェッチャが動作する。

ただし、標準設定ではすべて `prefetcher = none` になっている (`base.cfg:139`)。Nehalem 設定でも I-キャッシュ側のプリフェッチャは無効だ。

また、仮に `prefetcher = simple` を L1_ICACHE に有効化しても、それは I-キャッシュミスが起きてから次のラインを先読みするリアクティブ型の動作にすぎない。FTQ (Fetch Target Queue) を通じて分岐予測器が実フェッチより先行してプリフェッチを発行する FDIP 的な動作は、この仕組みでは実現できない。そのため本記事では FDIP を「ゼロから追加実装」として設計する。

I-キャッシュミスが発生すると、`doDispatch()` 内で以下のように処理される (rob_timer.cc:494)。

```cpp
frontend_stalled_until = now + uop.getICacheLatency();
in_icache_miss = true;
break;  // ディスパッチを停止
```

つまり、I-キャッシュミスが起きた瞬間にディスパッチを止めて、フルのミスレイテンシをそのままペナルティとして課す形だ。プリフェッチという概念は現時点では存在しない。

現実のプロセッサでは分岐予測器が実際のフェッチよりも数十サイクル先行して動作しており、FTQ (Fetch Target Queue) にフェッチ対象アドレスを蓄えておくことで、I-キャッシュミスのレイテンシの多くを隠蔽できる。これが FDIP の基本的なアイデアだ。

## FDIP とは

FDIP (Fetch Directed Instruction Prefetching) は Reinman ら (1999) が提案した手法で、分岐予測器を命令プリフェッチのエンジンとして活用するアーキテクチャだ。構成は以下のようになる。

```
Branch Predictor (実フェッチよりN サイクル先行)
      ↓ 分岐ターゲット予測
FTQ (Fetch Target Queue, 16〜64 エントリ)
      ↓ フェッチアドレスストリーム
I-Cache Prefetch Engine
      ↓ (miss latency サイクル後に完了)
I-Cache Fill
      ↓
Dispatch (ミスペナルティなし or 削減)
```

FTQ のルックアヘッド距離が I-キャッシュミスレイテンシを上回っていれば、ディスパッチ時点でデータはすでにキャッシュに存在するためペナルティゼロになる。

### ルックアヘッド距離の現実的な見積もり

Nehalem 設定のパラメータで考えると:
- FTQ のルックアヘッド命令数: 64 uops (仮定)
- ディスパッチ幅: 4 uops/cycle
- ルックアヘッドサイクル数: 64 ÷ 4 ÷ IPC ≈ 8〜32 サイクル (IPC = 1〜4 想定)

これと各キャッシュレベルのレイテンシを比べると:

| キャッシュレベル | レイテンシ (Nehalem) | 効果 |
|---|---|---|
| L1 I-cache (HIT) | 4 サイクル | そもそもミスなし |
| L2 (256KB) | ~10 サイクル | ルックアヘッドが勝てば完全ヒット |
| L3 (LLC) | ~40 サイクル | 部分的な削減 |
| DRAM | ~200 サイクル | ほとんど削減できない |

つまり FDIP が最も効果的なのは L2/L3 レベルのミスに対してで、DRAM ミスが多いコードでは効果が限定的になる。

## Sniper への実装設計

Sniper のトレース駆動モデルでは、命令はすでに「実行済み」で `iCacheHitWhere` と `iCacheLatency` が事前に確定している。そのため FDIP の実装は「将来発生するミスをどれだけ早く知ることができるか」をモデル化することになる。

具体的には、ROB の pre-ROB バッファ（ディスパッチ待ちキュー）に積まれた将来命令をスキャンして、I-キャッシュミスが起きる命令を先読みし、プリフェッチ完了予定時刻を記録する。

### 追加するデータ構造

`rob_timer.h` に以下を追加する。

```cpp
// FDIP: 発行済みプリフェッチのキャッシュライン → 完了予定時刻
std::unordered_map<IntPtr, SubsecondTime> m_fdip_prefetch_buffer;

// 設定パラメータ
uint64_t m_fdip_ftq_lookahead;   // 先読みする uop 数
bool     m_fdip_enabled;

// 統計
uint64_t m_fdip_hits;            // プリフェッチが完全に間に合った回数
uint64_t m_fdip_partial_hits;    // 部分的に間に合った回数
uint64_t m_fdip_misses;          // プリフェッチが間に合わなかった回数
uint64_t m_fdip_wasted_mispred;  // 分岐予測ミスで無駄になった回数
```

### FTQ ルックアヘッド処理

新しいメソッド `doFDIPLookahead()` を `execute()` ループの冒頭で呼ぶ。

```cpp
void RobTimer::doFDIPLookahead()
{
    if (!m_fdip_enabled) return;

    // pre-ROB バッファの先頭から m_fdip_ftq_lookahead 命令先までスキャン
    uint64_t scan_end = std::min(rob.size(), m_num_in_rob + m_fdip_ftq_lookahead);

    for (uint64_t i = m_num_in_rob; i < scan_end; i++) {
        DynamicMicroOp &future_uop = *rob.at(i).uop;

        // 各命令の先頭 uop のみを対象にする
        if (!future_uop.isFirst()) continue;

        bool iCacheMiss = (future_uop.getICacheHitWhere() != HitWhere::L1I);
        if (!iCacheMiss) continue;

        // 命令ポインタからキャッシュラインアドレスを取得
        IntPtr ip         = future_uop.getMicroOp()->getInstructionPointer().addr;
        IntPtr cache_line = ip & ~(IntPtr)(CACHE_LINE_SIZE - 1);

        // すでにプリフェッチ済みならスキップ
        if (m_fdip_prefetch_buffer.count(cache_line)) continue;

        // プリフェッチを「今」発行したとして完了時刻を計算
        // 実際のプロセッサでは FTQ がルックアヘッド位置から発行するが、
        // ここではシンプルに now から icache_latency サイクル後とする
        SubsecondTime complete = now + future_uop.getICacheLatency() * now.getPeriod();
        m_fdip_prefetch_buffer[cache_line] = complete;
    }
}
```

キャッシュラインアドレスは `uop.getMicroOp()->getInstructionPointer().addr` で取れる (`micro_op.h:184` の `getInstructionPointer()`)。

### doDispatch() の変更

I-キャッシュミス検出部分 (rob_timer.cc:478-499) を以下のように置き換える。

```cpp
bool iCacheMiss = (uop.getICacheHitWhere() != HitWhere::L1I);
if (iCacheMiss)
{
    if (in_icache_miss) {
        // 前サイクルのミスレイテンシを消費済み → そのまま通す
        in_icache_miss = false;
    } else {
        IntPtr ip         = uop.getMicroOp()->getInstructionPointer().addr;
        IntPtr cache_line = ip & ~(IntPtr)(CACHE_LINE_SIZE - 1);

        auto it = m_fdip_prefetch_buffer.find(cache_line);

        if (m_fdip_enabled && it != m_fdip_prefetch_buffer.end()
            && it->second <= now)
        {
            // プリフェッチ完了済み → ペナルティなし (L1 ヒットとして扱う)
            m_fdip_prefetch_buffer.erase(it);
            ++m_fdip_hits;
            // break しない → 通常ディスパッチを続ける
        }
        else if (m_fdip_enabled && it != m_fdip_prefetch_buffer.end())
        {
            // プリフェッチがまだ飛んでいる → 残りのレイテンシだけストール
            frontend_stalled_until = it->second;
            in_icache_miss = true;
            m_fdip_prefetch_buffer.erase(it);
            ++m_fdip_partial_hits;
            cpiFrontEnd = &m_cpiInstructionCache[uop.getICacheHitWhere()];
            break;
        }
        else
        {
            // プリフェッチなし → 従来通りフルミスペナルティ
            frontend_stalled_until = now + uop.getICacheLatency();
            in_icache_miss = true;
            ++m_fdip_misses;
            cpiFrontEnd = &m_cpiInstructionCache[uop.getICacheHitWhere()];
            break;
        }
    }
}
```

### 分岐予測ミス時の FTQ フラッシュ

分岐予測ミスが発生すると、FTQ に積まれていたプリフェッチは wrong-path のものとして捨てる必要がある。現在の分岐ミス処理 (rob_timer.cc:529) に追加する。

```cpp
if (uop.getMicroOp()->isBranch() && uop.isBranchMispredicted())
{
    // wrong-path プリフェッチを破棄
    m_fdip_wasted_mispred += m_fdip_prefetch_buffer.size();
    m_fdip_prefetch_buffer.clear();

    frontend_stalled_until = SubsecondTime::MaxTime();
    cpiFrontEnd = &m_cpiBranchPredictor;
    break;
}
```

### execute() への組み込み

メインループ (rob_timer.cc:889) の先頭に lookahead を差し込む。

```cpp
void RobTimer::execute(uint64_t& instructionsExecuted, SubsecondTime& latency)
{
    // ...
    while (...) {
        doFDIPLookahead();   // ← ここで将来の I-キャッシュミスに先行してプリフェッチ登録
        SubsecondTime next_dispatch = doDispatch(&cpiComponent);
        SubsecondTime next_issue    = doIssue();
        SubsecondTime next_commit   = doCommit(instructionsExecuted);
        // ...
    }
}
```

### 設定ファイルへの追加

`config/rob.cfg` に以下を追加する。

```ini
[perf_model/core/rob_timer/fdip]
enabled              = true
ftq_lookahead_uops   = 64    # FTQ が何 uop 先を見るか
```

## 実装上の注意点

### キャッシュライン粒度

複数の連続した命令が同一の 64B キャッシュラインに属していることがある。最初のアクセスだけがミスを起こし、後続命令は `in_icache_miss` フラグによって「ミス後の通過」として処理される。プリフェッチの重複発行を防ぐため、`m_fdip_prefetch_buffer` のキーはキャッシュラインアドレスで管理する必要がある（上記コードはそうなっている）。

### プリフェッチ発行タイミングの精度

上記の実装では `doFDIPLookahead()` を毎サイクル `now` 時点で発行するとしているが、より正確にモデル化するなら「将来命令 i がフェッチされると推定されるサイクル」から発行するべきだ。

```cpp
// より精密な発行タイミング計算
uint64_t uops_ahead = i - m_num_in_rob;
SubsecondTime estimated_fetch = now + (uops_ahead / dispatchWidth) * now.getPeriod();
SubsecondTime complete = estimated_fetch + future_uop.getICacheLatency() * now.getPeriod();
```

ただしこれだと IPC が 1 未満になる状況（ROB ストール中など）で精度が落ちる。単純モデルとして `now` から発行するほうが実装しやすく、悲観的な推定になるため安全側ではある。

### 分岐予測精度との相互作用

分岐予測ミスが多いコードでは `m_fdip_wasted_mispred` が増え、プリフェッチの効果が薄まる。統計として記録しておくことで、「分岐予測精度を上げれば FDIP の効果が伸びる」という定量的な分析もできる。

### プリフェッチバッファのサイズ制限

実際の FTQ には容量上限がある（通常 16〜64 エントリ）。`m_fdip_prefetch_buffer` に上限を設けるには `map.size() >= m_fdip_ftq_lookahead / 4` のような条件で発行を止める処理を加える。

## より発展的なアーキテクチャへの拡張

今回の設計は FDIP の基本形（分岐予測器主導のシーケンシャルプリフェッチ）だが、最近の研究ではさらに高度な手法が提案されている。

### Boomerang / RDIP (Return-address Directed Instruction Prefetching)

関数呼び出しの戻りアドレスを使ってプリフェッチをかける手法。`call/ret` ペアを追跡することで、間接分岐の多いコード（仮想関数、コールバック）でも高い精度が得られる。

Sniper への実装としては、`isBranch()` の判定に加えて `branchTargetAddress` を参照して間接分岐かどうかを識別し、専用のリターンアドレスキャッシュを持つ形になる。

### Shotgun Prefetcher

Kumar ら (MICRO 2018) が提案した手法で、分岐予測器ではなく実行済みの命令フットプリントをベースにプリフェッチパターンを学習する。Sniper のトレース駆動モデルとの相性がよく、過去のフェッチパターンをテーブルに記録して次回のプリフェッチに使う形で実装できる。

```
Instruction Footprint Table:
  PC → {delta0, delta1, delta2, ...}  (次に参照されるキャッシュラインの差分)
```

### Confluence Prefetcher

複数のコードパスが合流するポイント（ループヘッダ、関数エントリ）を起点にプリフェッチをかける。Sniper では `in_icache_miss` が解消されて最初にディスパッチされる命令のアドレスを「合流点」として記録し、そこから先のストリームをプリフェッチするモデルになる。

## 統計出力

追加した統計を `registerStats()` で登録しておくと、Sniper のシミュレーション結果に自動的に出力される。

```cpp
registerStatsMetric("rob_timer", core->getId(), "fdip-prefetch-hits",
                    &m_fdip_hits);
registerStatsMetric("rob_timer", core->getId(), "fdip-prefetch-partial-hits",
                    &m_fdip_partial_hits);
registerStatsMetric("rob_timer", core->getId(), "fdip-prefetch-misses",
                    &m_fdip_misses);
registerStatsMetric("rob_timer", core->getId(), "fdip-wasted-mispred",
                    &m_fdip_wasted_mispred);
```

これで `sim.out` の `rob_timer` セクションに FDIP の効果が数値として現れるようになる。

## まとめ

Sniper への FDIP 実装は以下の3点に集約される。

1. `doFDIPLookahead()` で pre-ROB バッファをスキャンし、将来の I-キャッシュミスに対するプリフェッチ完了予定時刻を `m_fdip_prefetch_buffer` に登録する
2. `doDispatch()` の I-キャッシュミス処理で、プリフェッチ完了済みならペナルティなし、飛行中なら残レイテンシのみをストール、未発行ならフルミスペナルティという3分岐を追加する
3. 分岐予測ミス時に `m_fdip_prefetch_buffer.clear()` で wrong-path プリフェッチを破棄する

既存の `rob_timer.cc` の変更量は `doDispatch()` 内の30行程度と `execute()` への1行追加で、比較的小さいパッチで実装できる。命令ポインタは `uop.getMicroOp()->getInstructionPointer().addr` で取得できる点も確認済みだ。
