# QEMU プラグインで A3 緩和策を実装する (06. cachevec による A3 緩和)

前回で、

- 403.gcc subcmd 1 の cycle gap (−13%) の主因は cluster 8 の代表点バイアス
- cluster 8 内 variance の主因は メモリ階層ストレス (DRAM access 密度)
- DRAM access 数で cycle の 97% が説明できる (r=0.986)
- BBV クラスタリングに「DRAM access 数」を加えれば cluster 8 のような broken cluster を分離できそう という指針

を得た。
今回はそれを実装する。具体的には:

1. QEMU プラグイン (`cachevec.so`) を開発 して各 BBV interval の L1I/L1D/L2 cache stats を取得
2. その値で cluster 8 を sub-cluster に分割
3. 3 つの sub-cluster representative を Sniper で実行
4. 新しい SimPoint estimate と Full-run の gap を測定

## 1. cachevec プラグインの開発

QEMU 9.2.4 の `contrib/plugins/` 配下に `cache.c` (機能キャッシュ simulator) と `bbv.c` (BBV 区間カウンタ) が同梱されている。
2 つを組み合わせて「区間ごとに cache stats を CSV で吐く」プラグインを作る。

### 1.1 設計

- `cache.c` から: tag-based cache 構造、LRU 置換、L1I/L1D/L2 階層
- `bbv.c` から: per-vcpu 命令カウンタ、区間境界 callback (`QEMU_PLUGIN_COND_GE`)
- 追加: 区間境界で全カウンタを CSV に flush、リセット

### 1.2 主要コード (抜粋)

```c
/* Memory access callback: L1-D access, miss check, then L2 on miss */
static void vcpu_mem_access(unsigned int vcpu_index,
                            qemu_plugin_meminfo_t info,
                            uint64_t vaddr, void *userdata)
{
    g_mutex_lock(&cache_lock);
    int_l1d_acc++;
    if (!cache_access(l1_dcache, vaddr)) {
        int_l1d_miss++;
        int_l2_acc++;
        if (!cache_access(l2_cache, vaddr)) int_l2_miss++;
    }
    g_mutex_unlock(&cache_lock);
}

/* Interval boundary: dump and reset */
static void vcpu_interval_exec(unsigned int vcpu_index, void *udata)
{
    VcpuCount *vc = qemu_plugin_scoreboard_find(vcpus_scb, vcpu_index);
    vc->count -= interval;
    g_mutex_lock(&cache_lock);
    fprintf(outfile_fp, "%"PRIu64",...,%"PRIu64"\n",
            interval_idx, int_l1i_acc, ..., int_l2_miss);
    interval_idx++;
    int_l1i_acc = int_l1i_miss = 0;
    /* ... reset all counters ... */
    g_mutex_unlock(&cache_lock);
}
```

呼び出し側の登録は `bbv.c` の流用:

```c
qemu_plugin_register_vcpu_tb_exec_inline_per_vcpu(
    tb, QEMU_PLUGIN_INLINE_ADD_U64, count_u64(), n_insns);
qemu_plugin_register_vcpu_tb_exec_cond_cb(
    tb, vcpu_interval_exec, QEMU_PLUGIN_CB_NO_REGS,
    QEMU_PLUGIN_COND_GE, count_u64(), interval, NULL);
```

これで 100M 命令ごとに `vcpu_interval_exec` が呼ばれて CSV が 1 行追加される。

### 1.3 出力フォーマット

出力 CSV:

```
interval_idx,l1i_acc,l1i_miss,l1d_acc,l1d_miss,l2_acc,l2_miss
0,99999999,599883,31593150,505648,1105531,131001
1,99999998,291034,33650119,511529,802563,162674
...
709,86135059,294746,27198354,261445,556191,179087
```

1 行 = 1 区間 (interval)。区間は 100M 命令ごとに区切られ、`interval_idx` 0 が最初の 100M 命令、1 が次の 100M 命令… という並びになる。最終行 (709) だけ命令数が少ないのは、トレース末尾の端数区間だから。

各列の意味:

| 列 | 意味 |
|---|---|
| `interval_idx` | 区間番号 (0 始まり) |
| `l1i_acc` | L1 命令キャッシュ (L1I) アクセス数。1 命令につき 1 フェッチなので、ほぼ区間内の命令数に等しい (完全区間なら ~100M) |
| `l1i_miss` | L1I ミス数 |
| `l1d_acc` | L1 データキャッシュ (L1D) アクセス数。load/store 命令の数を反映し、命令数のおよそ 1/3 |
| `l1d_miss` | L1D ミス数 |
| `l2_acc` | L2 アクセス数。L1I/L1D のミスが L2 に降りてくるので `l1i_miss + l1d_miss` に一致する (例: 行 0 は 599883 + 505648 = 1105531) |
| `l2_miss` | L2 ミス数。メインメモリ (DRAM) アクセスに相当し、本シリーズで主役となるメモリ階層ストレスの指標 |

403.gcc subcmd 1 で 710 行 (= 709 完全 interval + 1 末尾断片) 取得。実行時間 ~3 分 (Sniper 詳細 sim の数百倍速)。

## 2. cachevec の有効性検証

機能キャッシュ simulator なので、Sniper の詳細 timing sim とどこまで一致するかが鍵。
cluster 8 の 32 個の Sniper sim サンプルで突き合わせる:

| メトリクス | Pearson r |
|---|---:|
| cachevec L2 miss rate vs Sniper L2 miss rate | 0.9979 |
| cachevec L2 miss count vs Sniper DRAM access | 0.9792 |

ほぼ完全に一致する。
機能 sim でも timing sim と同じ情報量が取れる ということが定量的に確認できた。これで A3 の前提条件はクリア。

(absolute 値は cachevec の方が少なめだが、これは Sniper の DRAM access に prefetch / write-back が含まれているのに対し cachevec は単純な load miss のみ数えているため。ratio が安定しているのでクラスタリング特徴量としては問題ない)

## 3. cluster 8 の sub-clustering

### 3.0 なぜ再クラスタリングするのか

元の BBV クラスタリングでは、全 interval のうち 122 個が cluster 8 に分類されていた。問題はこの cluster 8 の内部ばらつきが大きすぎたこと — stdev/mean = 132% で、「1 つのクラスタ」と呼ぶには中身が不均一すぎた。

SimPoint は各クラスタを 代表点 1 個 で代表させ、その値を全 interval 数で外挿して全体を推定する。つまりクラスタ内が均一であることが暗黙の前提になっている。ところが cluster 8 は代表点 simpoint 359 (113.8M cycles, IPC 0.87) が low グループ寄りで、mid/high のメモリバウンドな interval を全く代表できていなかった。これが cycle を過小評価し、−13% gap の主因になっていた。

そこで、cluster 8 の 122 メンバーだけを取り出し、元の BBV では見えなかった軸 — cachevec で測った L2 miss density — で割り直す。broken cluster を別の特徴量でサブクラスタに分離し、代表点バイアスを解消するのが狙い。

### 3.1 k=3 sub-cluster

cluster 8 の 122 メンバーの L2 miss density に対して 1D k-means を回す。

```
Sub-cluster centroids (L2 miss count): [62628, 503225, 1727229]

sub 0 (low):  66 members, L2 miss 28K–209K,  stdev/mean = 67%
sub 1 (mid):  28 members, L2 miss 284K–987K, stdev/mean = 48%
sub 2 (high): 28 members, L2 miss 1.15M–3.19M, stdev/mean = 28%
```

元の cluster 8 全体の stdev/mean は 132% だったので、3 サブクラスタで variance が 67% / 48% / 28% に圧縮されている。
特に sub 2 (high) は tight にまとまっており、メモリバウンドな intervals だけが集まったクラスタとして機能している。

### 3.2 各 sub-cluster の代表点

重心に最も近い interval をピックアップ:

| sub | rep interval | L2 miss (cachevec) | 役割 |
|---:|---:|---:|---|
| 0 | 272 | 62,040 | low-miss グループの中心 |
| 1 | 570 | 421,994 | mid-miss グループの中心 |
| 2 | 129 | 1,771,190 | high-miss グループの中心 |

## 4. Sniper で 3 つの代表点を実行

### 4.0 Sniper 実行数はどう変わるか

SimPoint は 1 クラスタにつき代表点 1 個を Sniper で詳細実行する。subcmd 1 は元々 16 クラスタなので **16 回**の Sniper 実行だった。

A3 では cluster 8 を 3 sub-cluster に割るので、代表点は `16 − 1 + 3 = 18` 個に増える。ただし 18 個すべてを新規に流す必要はない:

| | 代表点 | Sniper 実行 |
|---|---:|---:|
| 元の SimPoint | 16 | 16 |
| A3 (cluster 8 → 3 sub) | 18 | +1 のみ |

sub 0 (272) と sub 2 (129) は前々回までの cluster member スキャンで既に Sniper data があり再利用できる。新規に流すのは sub 1 (570) の **1 個だけ**。つまり 16 回 → 実質 17 回 (+1) で gap を大きく縮められる。

- interval 272 と 129 は 既存の cluster member スキャン で Sniper data あり (再利用可能)
- interval 570 のみ新規実行 (Sniper 約 20 分)

実測 cycles:

| sub | rep | cycles | IPC |
|---:|---:|---:|---:|
| 0 | 272 | 121.4M | 0.82 |
| 1 | 570 | 215.6M | 0.46 |
| 2 | 129 | 568.3M | 0.17 |

original の rep simpoint 359 (113.8M cycles, IPC 0.87) は実は sub 0 と非常に近い値で、sub 1 と sub 2 のメンバーを全く代表できていなかったことが分かる。

## 5. A3 適用後の SimPoint estimate

3 つの sub-cluster で original の cluster 8 weight (0.213) を分担:

```
sub 0 weight = 0.213 × 66/122 = 0.1153
sub 1 weight = 0.213 × 28/122 = 0.0489
sub 2 weight = 0.213 × 28/122 = 0.0489
```

各 sub-cluster の cycle 寄与:

| sub | weight | rep_cycles | TOTAL_INTERVALS × weight × cycles |
|---:|---:|---:|---:|
| 0 | 0.115 | 121.4M | 9.92B |
| 1 | 0.049 | 215.6M | 7.47B |
| 2 | 0.049 | 568.3M | 19.70B |
| 合計 | 0.213 | | 37.09B |

旧 cluster 8 寄与 (rep 359 のみ): 17.18B
新 cluster 8 寄与 (3 sub-rep): 37.09B
差分: +19.91B cycles

## 6. ベンチマーク全体での効果

| 状態 | total cycles | gap vs Full-run |
|---|---:|---:|
| original SimPoint | 173.78B | −13.1% |
| A3 (cluster 8 を 3 sub-cluster) | 193.69B | −3.12% |
| Full-run 実測 | 199.92B | 0% |

gap が −13.1% から −3.12% に縮小、76% の改善。
追加 Sniper 実行 (interval 570) は 1 個だけ — 既存の cluster member スキャン data を再利用したことで実質コスト最小。

## 7. 残る −3.12% の説明可能候補

完全に gap が消えた訳ではないので、残差の要因を整理:

| 候補 | 推定寄与 |
|---|---|
| 他クラスタ (4, 7, 1) の微小バイアス合算 | 0.5〜1% |
| sub-cluster 代表点が完全 mean とは一致しないノイズ | 0.5〜1% |
| SIFT vs FIFO のトレース handling 差 | 不明 |
| inter-interval 状態累積 (TLB, branch predictor) | 不明 |

cluster 4 は前々回スキャンで bias −5.7% (寄与シェア 4.2%) が分かっており、これだけで残差の 0.24% を説明する。他クラスタも順次 cache stats で sub-cluster すれば、さらに gap を縮められる見込み。
