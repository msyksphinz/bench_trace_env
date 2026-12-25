# cache 情報によるサブクラスタリングを他の subcmd でも試す (07. broken cluster の選び方)

## はじめに

前回で、403.gcc subcmd 1 に対して

- QEMU `cachevec.so` プラグインで per-interval cache stats を取得
- 元の SimPoint で broken だったクラスタ (cluster 8) を L2 miss density で sub-cluster
- 3 つの sub-rep を Sniper で追加実行
- cycle gap が −13.1% → −3.12% に縮小 (76% 改善)

という成果が出た。

ここで「broken クラスタ」という言葉を使うので、先に定義しておく。SimPoint は実行を多数の interval に区切り、似た挙動の interval を 1 つのクラスタにまとめ、各クラスタから代表 interval を 1 つだけ選んで Sniper で回し、その結果をクラスタの大きさ (メンバー数) で重み付けして全体を推定する。このとき、クラスタ内のメンバーの挙動 (ここでは cycle 数) が実際にはばらついていると、1 つの代表点ではそのクラスタを十分に代表できず、そのクラスタが推定に寄与する cycle が Full-run の実測とずれる。本シリーズではこういう「代表点 1 つでは表しきれず、推定と Full-run の間にギャップを生んでいるクラスタ」を broken クラスタと呼んでいる。

この broken クラスタへの一連の対処を、本シリーズではこれまで「A3 緩和策」と呼んできた。中身を改めて整理すると次のとおり:

- cachevec プラグインで取った per-interval の cache 情報 (主に L2 miss 回数) を使って、
- SimPoint の 1 つのクラスタの代表点だけではうまく代表できていない (broken な) クラスタを、その内部でさらに細かく分割 (サブクラスタリング) し、
- 各サブクラスタの代表 interval を Sniper で追加実行して、weight で合算し直す

というものだ。要するに「cache 情報に基づくサブクラスタリング」である。以降この記事では、短く「A3 緩和策」とも書く。

今回はその続きで、

1. 403.gcc の他の subcmd でも同じ問題が起きているのか確認
2. subcmd 2 (gap −16.38%) と subcmd 6 (gap −18.84%) でこの cache 情報に基づくサブクラスタリングを試す

を行う。結果は subcmd 2 で大きく効いたが subcmd 6 で効かず、ここから「どのクラスタを fix するか」 の選び方が新しい課題として出てきた。

## 1. 403.gcc 全 subcmd で同じ問題が起きていることの確認

403.gccの 8 / 9 subcmd の full_run が完走していたので、SimPoint estimate と並べる。
Δ は `(SimPoint − Full-run) / Full-run` で、マイナスは SimPoint 側が Full-run より小さい (SimPoint の過小評価) ことを表す:

| sub | intervals | Δ instr | Δ cycles | full IPC | simp IPC (weighted) |
|---:|---:|---:|---:|---:|---:|
| 1 | 709 | −1.12% | −13.08% | 0.36 | 0.87 |
| 2 | 1426 | −1.05% | −16.38% | 0.54 | 0.74 |
| 3 | 1270 | −1.00% | −13.73% | 0.50 | 0.84 |
| 4 | 893 | −1.10% | −8.59% | 0.48 | 0.76 |
| 5 | 996 | −1.08% | −8.95% | 0.45 | 0.84 |
| 6 | 1357 | −1.00% | −18.84% | 0.41 | 0.89 |
| 7 | 1657 | (full_run 未完) | — | — | 0.82 |
| 8 | 1583 | −1.06% | −9.05% | 0.43 | 0.93 |
| 9 | 545 | −1.11% | −12.12% | 0.64 | 0.77 |

完走した 8 subcmd では、いずれも SimPoint 側の cycle が Full-run より −8 〜 −19% 小さく出ている。SimPoint reported IPC も Full-run 実測の 1.5〜2.5× と高い。
今回計測した範囲では、subcmd 1 に限らず 403.gcc の他 subcmd でも同方向のずれが見られた。

集計: Full-run 1,908.16B vs SimPoint 1,662.63B = aggregate −12.87% gap。

## 2. subcmd 2 と 6 に cache 情報に基づくサブクラスタリング (A3) を適用

cachevec / BBV / SimPoint -saveLabels を subcmd 2 と subcmd 6 で取り直し、変位の大きいクラスタを抽出した。
以下、まず効いた subcmd 2 を一通り見てから、次に効かなかった subcmd 6 を同じ流れで見ていく。

### 2.1 subcmd 2: 1 クラスタの補正で gap が半分以上縮んだ

まず broken クラスタ候補を抽出する (1426 intervals, 18 clusters)。

| cluster | members | mean L2 miss | max/min | stdev/mean |
|---:|---:|---:|---:|---:|
| 1 | 384 | 436K | 238× | 87% |
| 11 | 164 | 76K | 39× | 124% |
| 4 | 55 | 510K | 34× | 119% |
| 15 | 60 | 962K | 106× | 158% |

→ メンバー数最大 (384) かつ variance も高い cluster 1 を狙う。

cluster 1 を L2 miss density で k=3 にサブクラスタリングすると:

| sub | members | rep | rep cycles |
|---:|---:|---:|---:|
| 0 (low) | 259 (67%) | 422 | 139.6M |
| 1 (mid) | 117 (30%) | 635 | 291.7M |
| 2 (high) | 8 (2%) | 1378 | 459.5M |

各 sub の代表を Sniper で回して weight 合算した結果:

| original SP | サブクラスタ補正後 | Full-run | original gap | 補正後 gap | gap closed |
|---:|---:|---:|---:|---:|---:|
| 221.60B | 245.15B | 265.01B | −16.38% | −7.50% | 54.2% |

1 クラスタを補正しただけで gap の半分以上 (54.2%) を解消できた。

### 2.2 subcmd 6: 同じ手法を適用したが gap はほぼ動かなかった

subcmd 6 でも同じ手順で broken クラスタ候補を抽出する (1357 intervals, 18 clusters)。

| cluster | members | mean L2 miss | max/min | stdev/mean |
|---:|---:|---:|---:|---:|
| 4 | 224 | 35K | 186× | 347% |
| 14 | 36 | 117K | 83× | 305% |
| 13 | 38 | 387K | 27× | 189% |

→ メンバー数最大 (224) かつ最も変動の大きい cluster 4 を狙う。

cluster 4 を同じく k=3 にサブクラスタリングすると:

| sub | members | rep | rep cycles |
|---:|---:|---:|---:|
| 0 (low) | 214 (95.5%) | 344 | 52.8M |
| 1 (mid) | 5 (2.2%) | 122 | 114.6M |
| 2 (high) | 5 (2.2%) | 1104 | 258.9M |

同じく各 sub の代表を Sniper で回して合算した結果:

| original SP | サブクラスタ補正後 | Full-run | original gap | 補正後 gap | gap closed |
|---:|---:|---:|---:|---:|---:|
| 265.73B | 267.13B | 327.40B | −18.84% | −18.41% | 2.3% |

gap はほとんど動かず、解消できたのは 2.3% だけだった。

### 2.3 同じ手法なのに効果が桁違い

2 つの結果を並べると差がはっきりする。

| sub | original SP | サブクラスタ補正後 | Full-run | original gap | 補正後 gap | gap closed |
|---:|---:|---:|---:|---:|---:|---:|
| 2 | 221.60B | 245.15B | 265.01B | −16.38% | −7.50% | 54.2% |
| 6 | 265.73B | 267.13B | 327.40B | −18.84% | −18.41% | 2.3% |

同じ手法を同じように適用したのに、片方は gap の半分が消え、もう片方はほぼ変わらない。なぜこの差が出たのかを次章で見ていく。

## 3. なぜ subcmd 6 では効かなかったか — 「broken cluster の選び方」 問題

subcmd 6 cluster 4 のメンバー分布を見ると:

```
sub 0:  214 members @ 53M cycles  (95.5%)  ← rep とほぼ同じ
sub 1:    5 members @ 115M cycles  (2.2%)  ← 2.2× 重い
sub 2:    5 members @ 259M cycles  (2.2%)  ← 4.9× 重い
```

「2.2× / 4.9× の差」 と聞くと大きな bias がありそうに見えるが、それを掛けるメンバー数が 5 個ずつしかいない。

数値で見ると:

```
SimPoint 推定 (rep 53M × 224):   11,760M cycles
サブクラスタ補正後の合計:
  214 × 52.8M = 11,299M
    5 × 114.6M =   573M  ← 5 個しかいない
    5 × 258.9M = 1,295M  ← 5 個しかいない
  合計            13,167M cycles

差分 = +1,407M cycles  (実測 +1.40B と一致)
```

一方 subcmd 2 cluster 1 は 「2.2× 重いサブクラスタに 117 メンバー」 がいるので、それだけで 117 × (292−131) ≒ 18.8B ぶんの bias が立つ。

## 4. 教訓: stdev/mean は broken の良い指標ではない

最初は stdev/mean で「変動が大きい = broken cluster」 と判定したが、これは実際の bias 影響と一致しない。

stdev/mean が大きく出るパターン:
- 大多数が centroid 付近 + 数個の極端な外れ値 → stdev/mean は高くなるが impact は小さい

stdev/mean が小さく出るが impact 大のパターン:
- メンバーが 2 つのグループに分かれて両方とも centroid からそこそこ離れる → stdev/mean は中程度だが impact は大きい

subcmd 6 cluster 4 はちょうど前者で、stdev/mean 347% は外れ値 10 個 (4.4%) が押し上げているだけだった。

## 5. 次回へ: では何を指標にすべきか

ここまでで分かったのは、

- cache 情報に基づくサブクラスタリング (A3 緩和策) は、効くクラスタを選べれば subcmd 2 のように gap の半分を消せる
- だが broken クラスタを stdev/mean (正規化した変動) で選ぶと、subcmd 6 のように外れ値数個に釣られて空振りする

ということだ。次に必要なのは「変動の大きさ」ではなく「実際に推定をどれだけずらしているか」を測る指標である。
後編 [broken クラスタは variance ではなく impact (members × cycle 差) で選ぶ](08_2026-05-11-broken-cluster-impact-metric.md) で、その指標を組み立て、Sniper を回す前に安く計算する方法と本実装パイプラインまでをまとめる。

