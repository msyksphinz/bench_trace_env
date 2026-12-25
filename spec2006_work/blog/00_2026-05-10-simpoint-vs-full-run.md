# SPEC CPU 2006 で SimPoint と full run を比較する (00. 100M interval で測る)

## はじめに

SPEC CPU 2006 をサイクルレベルで全区間 (Full-run) シミュレーションしようとすると、1 ベンチマークで数百億〜数兆命令のシミュレーションが必要になる。
これを Sniper のようなサイクル近似シミュレータでまわしても、1 つの subcmd を完走させるのに数日かかってしまう。

そこで現実的には [SimPoint](https://cseweb.ucsd.edu/~calder/simpoint/) を使ってベンチマーク全体を代表する数十個の 100M 命令区間 (= 1 simpoint) を選び、
そこだけをサイクルレベルでシミュレーションしてしまうのが定番だ。

しかし、ここで気になるのは

> SimPoint で推定した IPC、サイクル数、実行時間は、本当に Full-run と一致するのか？

という点である。今回は QEMU + Sniper で SPEC CPU 2006 を以下の 2 通りで動かして比較してみた。

- **SimPoint 版**: SIMPOINT_INTERVAL = 100M、SIMPOINT_K = 30 で生成した simpoint を 1 つずつ Sniper でサイクルシミュレーション
- **Full-run 版**: QEMU → FIFO → Sniper の構成で全区間を detailed モードで実行

使ったベンチマーク環境は [bench_trace_env](https://github.com/msyksphinz-self/bench_trace_env) で、コアの Sniper 設定 (`riscv.cfg`) は両者で同じものを使っている。

## 1. 比較に使うメトリクス

`make estimate_ipc` を改修して、SimPoint 結果から **subcmd ごとに**

- 命令数 (`simpoint_total_instructions`)
- サイクル数 (`simpoint_total_cycles`)
- 実行時間 (`simpoint_total_time_sec`)

を出すようにした。式は次のとおり。

```
per subcmd:
  avg_X_per_interval = sum(w_i * X_i) / sum(w_i)
  total_X            = total_intervals * avg_X_per_interval
                       (X は instructions / cycles / time_ns)
```

ここで `total_intervals` は、SimPoint がクラスタリングに使った BBV (Basic Block Vector) の総数で、
`simpoint_results/<bench>/bbv_<sub>.out.0.log` の冒頭に出る `(size: NxD)` の N に相当する。

Full-run 側は Sniper が `sim.out` に `Instructions` / `Cycles` / `Time (ns)` を直接吐いてくれるので、
これを subcmd ごとに突き合わせればフェアな比較ができる。

## 2. ベンチマーク: 403.gcc

ここでは 403.gcc (subcmd が 9 個ある) を例に挙げる。
Full-run はまだ全 subcmd ぶん完走しておらず、subcmd 1, 4, 5, 9 だけ `sim.out` が揃っていたので、
その 4 つを比較対象にした。

### 2.1 命令数の比較

| subcmd | full instr | simp instr | Δ |
|---:|---:|---:|---:|
| 1 | 70,986,169,374 | 70,190,963,735 | **−1.12%** |
| 4 | 89,386,265,667 | 88,406,960,542 | **−1.10%** |
| 5 | 99,680,550,582 | 98,603,951,070 | **−1.08%** |
| 9 | 54,562,174,864 | 53,954,969,878 | **−1.11%** |

命令数はどの subcmd も **−1.1% 程度の差** に収まっている。
一見するとピッタリではないが、これは `SIMPOINT_INTERVAL=100M` と設定しているのに対し、
QEMU プラグインが 1 区間 ~98,999,930 命令でカウントを切ってくる (interval 境界で BB 単位に丸めるため)
ことに由来する系統誤差で、フェアな比較としては実質誤差なしと言って良い。

### 2.2 サイクル数の比較

| subcmd | full cycles | simp cycles | Δ |
|---:|---:|---:|---:|
| 1 | 199,922,583,000 | 173,780,416,326 | **−13.08%** |
| 4 | 185,586,482,600 | 169,653,656,539 | **−8.59%** |
| 5 | 223,221,667,200 | 203,243,519,407 | **−8.95%** |
| 9 | 85,634,027,000 | 75,253,535,394 | **−12.12%** |

ところが、サイクル数は SimPoint 版が **−8〜−13% 過小評価** している。
命令数はほぼ一致しているのに、サイクル数だけ系統的にずれているということは、
1 命令あたりのサイクル数 (CPI) を SimPoint が低く見積もっている、つまり IPC を高く見積もっているということになる。

これは無視できないずれなので原因を追ってみる。

## 3. ずれの原因を探る: DRAM アクセス回数

「IPC が高すぎる」となれば、まずキャッシュミス系を疑う。
DRAM アクセス回数を SimPoint 推定値と Full-run 実測値で比較してみる。

| sub | full DRAM | simp DRAM | Δ DRAM | Δ cycles |
|---:|---:|---:|---:|---:|
| 1 | 1,216,211,282 | 964,829,408 | −20.67% | −13.08% |
| 4 | 816,560,032 | 675,006,116 | −17.34% | −8.59% |
| 5 | 1,353,597,202 | 1,154,349,005 | −14.72% | −8.95% |
| 9 | 297,570,212 | 220,370,384 | −25.94% | −12.12% |

DRAM アクセス回数の過小評価率が大きい subcmd ほどサイクルの過小評価率も大きい、明確な相関がある。
もう少し定量的にみると、`perf_model/dram/latency=200` (200ns = 2GHz で 400 cycles/access)、
MLP で実効レイテンシを 100 cycles/access 程度に均すと

```
extra_cycles ≈ extra_DRAM_accesses × ~100
```

でほぼサイクルのギャップ全体を説明できる。
たとえば subcmd 1 では `(1.21B − 0.96B) × ~100 = 25B cycles` で、
これは実際のサイクル差 26.14B (199.92B − 173.78B) とほぼ一致する。

つまり **「SimPoint シミュレーションで観測される DRAM アクセス回数が、本来 Full-run で発生しているものより少ない」** ことがサイクル差と整合的、ということになる。
あくまで相関であって因果関係を立証したわけではないが、まずはこのラインで仮説を立てて掘ってみる。

ではなぜ DRAM アクセス回数が足りないのか。

## 4. 個別 simpoint を覗いてみる

403.gcc subcmd 1 を選んだ 15 個の simpoint のうち、最も重みの大きい 2 つを抜き出してみる。

```
simp=410 weight=0.186  IPC=1.81  DRAM=    18,804
simp=359 weight=0.213  IPC=0.87  DRAM=   196,724
```

simpoint 410 (重み 19%、IPC 1.81) の cache stats を見ると

```
Cache L1-D miss rate : 2.62%
Cache L2   miss rate : 2.57%
DRAM accesses        : 18,804
```

これに対し Full-run の subcmd 1 全体は

```
Cache L1-D miss rate : 4.35%
Cache L2   miss rate : 51.86%
DRAM accesses        : 1,216,211,282  (per-Kinstr で見ると ~17/Kinstr)
```

simpoint 410 の DRAM アクセス頻度は ~0.19/Kinstr、Full-run 平均は ~17/Kinstr で、
**実に 80 倍以上** の開きがある。
重み 19% の代表 simpoint がこれだけ「キャッシュにやさしい」状況で動いていれば、
それが全体のサイクル平均を引き下げるのは当然と言える。

「BBV が似ているからクラスタリングされた intervals」だからと言って、
**ランタイムのキャッシュ状態まで似ているとは限らない** わけだ。

## 5. 仮説: SIFT にウォームアップ領域が含まれていない

簡単に Sniper 側の起動引数を確認したところ、`run_sift_single_simpoint.sh` ではこう書いていた。

```bash
WARMUP_LENGTH=0
DETAILED_LENGTH=${SIMPOINT_INTERVAL}
ROI_ICOUNT_PARAMS="0:${WARMUP_LENGTH}:${DETAILED_LENGTH}"

"${RUN_SNIPER}" \
  --roi-script \
  --no-cache-warming \
  -s "roi-icount:${ROI_ICOUNT_PARAMS}" \
  ...
```

ログにもしっかりこう出ている。

```
[ROI-ICOUNT] No warmup
[ROI-ICOUNT] Detailed region of 100000000 instructions
[ROI-ICOUNT] Icount = 0: going to WARMUP
[ROI-ICOUNT] Icount = 1000004: beginning ROI
```

つまり `roi-icount:0:0:100M` + `--no-cache-warming` で、
**完全に空のキャッシュから 100M 命令を detailed 実行している**。

さらに上流の `run_sift_benchmark.sh` を見ると、QEMU プラグインに

```bash
fast_forward_target=$((simpoint * interval))
detailed_target="${interval}"
```

を渡している。`fast_forward_target` までは QEMU 側で命令カウントだけして SIFT には書かない。
書き出されるのは `detailed_target = 100M` 命令ぴったりで、
**simpoint 直前のキャッシュウォームアップに使える命令が 1 つも SIFT に含まれていない**。

SIFT に warmup 領域がないので Sniper 側で warmup したくても出来ない、
というのが今回の cycle ギャップの「最も整合する仮説」になる。
ただしここまでで言えるのはあくまで以下の 2 点であって、

- DRAM アクセス回数の過小評価とサイクル過小評価が定量的に相関する
- 設定を見ると確かに warmup 領域が SIFT にもランタイム引数にも入っていない

「実際に warmup を足したら gap が消える」かどうかは別途検証実験が必要である (§7 で扱う)。

## 6. もし仮説が正しいとすると

仮説「SimPoint 側のコールドキャッシュ起動により DRAM アクセス回数が過小評価され、サイクルも過小評価される」が正しいとすると、こう説明できるはず。

- SimPoint 側の 100M 命令区間: **空キャッシュ** からスタート → 数 M 命令で working set がキャッシュに乗ってしまえば残りの 90M 命令は steady state で速く走る。
- Full-run 側の同じ 100M 命令区間: 直前の区間がキャッシュを「汚していて」、ホットな working set が追い出された状態で入ってくる。L2 miss rate 50%超のままずっと走る。

直感的には「コールドスタートだから Full-run より遅くなりそう」と思うが、
100M 命令もあるとコールドスタートの影響は最初の数 M 命令だけで、
むしろ後続の 95M 命令以上が「先行コードによる汚染がない、極めてキャッシュフレンドリーな状態」になるため、
ネットでは SimPoint 側の方がサイクル少なめになる、というのがこの仮説のストーリーだ。

403.gcc は subcmd ごとに大きな working set を抱えるベンチマークなので影響が大きく出ているが、
キャッシュにきれいに収まる小さな working set のベンチマークではこの差はもっと小さくなるはず、という予測も立てられる。

## 7. 仮説検証の実験計画

ここまではあくまで状況証拠ベースの仮説なので、warmup 量を変えた **コントロール実験** で検証する必要がある。
同じ simpoint を以下の 4 通りで再シミュレーションして、サイクルが Full-run に向かって収束するかを見る。

| 条件 | warmup | detailed | 期待値 |
|---|---|---|---|
| A (現状) | 0M  | 100M | cycles −13% (再現) |
| B       | 5M  | 100M | cycles 過小 (縮む) |
| C       | 20M | 100M | cycles ほぼ Full-run と一致 |
| D       | 50M | 100M | C とほぼ同じ (収束確認) |

clustering 結果と重みは固定で、A→D で変えるのは **キャッシュウォームアップ量だけ**。
判断としては:

- 期待どおり C・D で cycles が Full-run に近づく → 仮説支持、warmup 対応で本実装に進む
- warmup を増やしても gap が縮まない → 仮説棄却、別原因 (clustering の代表点偏り、Sniper config 差、QEMU 側の計測誤差等) を疑う

実験のために必要な改修は 2 か所:

**(1) SIFT に warmup 領域を含める** (`scripts/run_sift_benchmark.sh`)

```bash
warmup=20000000   # 検証実験では 0/5M/20M/50M に振る
fast_forward_target=$((simpoint * interval - warmup))
detailed_target=$((warmup + interval))
```

**(2) Sniper 起動引数を warmup 対応に** (`scripts/run_sift_single_simpoint.sh`)

```bash
WARMUP_LENGTH=20000000
DETAILED_LENGTH=${SIMPOINT_INTERVAL}
ROI_ICOUNT_PARAMS="0:${WARMUP_LENGTH}:${DETAILED_LENGTH}"

"${RUN_SNIPER}" \
  --roi-script \
  -s "roi-icount:${ROI_ICOUNT_PARAMS}" \
  ...   # --no-cache-warming は外す
```

なお、warmup を入れると `sim.out` の `Instructions` フィールドが ROI 区間ぶんを返してくるか、
warmup を含めた総命令数を返してくるかが Sniper のバージョン依存で挙動が変わる可能性がある。
`extract_ipc.py` で `Instructions` をそのまま読んでいる箇所が現在 100M ぴったり期待で書かれているので、
warmup 入りの sim.out では一度値を確認した上で、必要なら sqlite 側の `roi-end - roi-begin` 差分で取り直す対応も入れたい。

## 8. まとめ

- SPEC CPU 2006 / 403.gcc を SimPoint (100M interval) と Full-run の 2 通りで動かし、subcmd ごとに比較した。
- **命令数は −1.1% でほぼ一致**。SimPoint は「どの区間を選ぶか」については問題なく機能している。
- **サイクル数は −8〜−13% で SimPoint が過小評価**。
- 観測された DRAM アクセス回数の過小評価 (−15〜−26%) と整合的で、**「SIFT にウォームアップ領域がなく、Sniper も `--no-cache-warming` + `roi-icount:0:0:100M` で起動しているため、コールドキャッシュで simpoint を実行していること」が最も整合する仮説** だが、相関は確認できているものの因果関係は未立証。
- 立証には warmup 量を 0 / 5M / 20M / 50M と振った **コントロール実験** で「warmup を増やすと cycles が Full-run に向かって収束するか」を見るのが最短。

「SimPoint で IPC を 1% 以内で再現したいなら warmup を入れろ」というのは [Sniper の論文](http://snipersim.org/) でも触れられている話だが、
実際にやってみて命令数とサイクル数を分けて検証しないと、どこでズレているのかが見えてこない。
今回 `make estimate_ipc` に instructions / cycles / time の per-subcmd 出力を入れたことで、
こういう analytical な比較を回しやすくなったので、
仮説検証用に warmup 量を振った 4 条件を同じ枠組みでサクッとリベンチできるはず。

次はその検証実験を回す予定なので、結果が出たら改めて報告したい。
