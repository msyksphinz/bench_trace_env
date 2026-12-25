# broken クラスタの選定基準を variance から変える (08. impact メトリクス)

## はじめに

[SimPoint vs Full-run 検証シリーズ](00_2026-05-10-simpoint-vs-full-run.md) の 9 本目。

前編 ([8 本目](07_2026-05-11-a3-multisubcmd-broken-selection.md)) では、cache 情報に基づくサブクラスタリング (A3 緩和策) を 403.gcc の subcmd 2 と 6 に適用した。結果は:

- subcmd 2: 1 クラスタの補正で gap −16.38% → −7.50% (54.2% 解消)
- subcmd 6: 同じ手法を適用したのに gap −18.84% → −18.41% (2.3% のみ)

同じ手法なのに効果が桁違いになった原因は、broken クラスタを stdev/mean (正規化した変動) で選んでいたことにあった。stdev/mean は外れ値が数個あるだけで跳ね上がるので、実際に推定をずらしている量とは一致しない。

ではどう選べばいいのか。今回はその「正しい指標」を組み立て、Sniper を回す前に安く計算する方法と、本実装パイプラインまでをまとめる。

> broken クラスタ = SimPoint が 1 つの代表点では表しきれず、推定と Full-run の間にギャップを生んでいるクラスタ。定義の詳細は前編を参照。

## 1. どんな指標にすべきか — まず考え方から

前編の失敗から分かったのは、broken クラスタを選ぶときに知りたいのは「ばらつきが大きいか」ではなく、「そのクラスタをきちんとサブクラスタに分けて扱い直したら、SimPoint の推定が結局どれだけ動くか」だということだ。動く量が大きいクラスタほど、追加 Sniper を投じる価値がある。

その「動く量」は、直感的には次の 2 つの掛け算で決まる:

- どれだけずれているか — 各サブクラスタの cycle が、元の代表点の cycle からどれだけ離れているか
- 何個ずれているか — そのサブクラスタにメンバーが何 interval いるか

片方だけでは足りない。大きくずれていてもメンバーが数個なら全体への影響は小さいし (前編の subcmd 6 cluster 4)、逆に少しのずれでもメンバーが大量にいれば影響は大きい。だから「ずれ × 個数」をサブクラスタごとに出して足し合わせたものを、そのクラスタの impact と呼ぶことにする。

これを式にすると:

```
impact(cluster) = Σ_{sub}  members_in_sub × |sub_cycles − rep_cycles|
                          (個数)              (ずれ)
```

実際に前編の 2 クラスタで計算してみると:

| cluster | sub 計算 (個数 × ずれ) | impact |
|---|---|---:|
| subcmd 6 cluster 4 | 214×0.3 + 5×62.1 + 5×206.4 | 1.4B |
| subcmd 2 cluster 1 | 259×9 + 117×161 + 8×329 | 23.8B |

実測の delta (+1.40B, +23.55B) と impact 見積もりはほぼ一致する。

これが本来の「broken priority」 指標になるべきだ。stdev/mean と違って個数とずれの両方を掛け合わせているので、前編で見た「重い sub にメンバーが 5 個しかいない」ケースを正しく低く評価できる。

## 2. cycle が要るという鶏と卵 → L2 miss を代理に使って解く

### 問題: impact を出すのに cycle が要るが、cycle は高い

ここで困ったことに気づく。impact = 個数 × cycle 差 なので、計算するには各メンバーの cycle が要る。ところが cycle を取るには Sniper を回すしかなく、

- そもそもこの手法の目的は「Sniper 回数を抑える」 こと
- なのに、どのクラスタを sub-cluster するか選ぶためだけに全メンバーの Sniper を回したら、節約するはずが本末転倒

という鶏と卵になる。選別のために cycle を計算する、という素直なやり方は取れない。

### 解決策: cachevec の L2 miss を cycle の代理にする

そこで cycle は計算しない。代わりに、cachevec で既に取れている L2 miss を cycle の代理として使う。Sniper を回さなくても手元にある量なので、追加コストはゼロだ。
subcmd 1 cluster 8 で実証済の関係:

```
cycle ≈ 100 × L2_miss + base
   (DRAM レイテンシ ~200ns × 2GHz, MLP 補正で 1 アクセス ~100 cycles)
```

これを使って impact を推定:

```python
def estimate_impact(cluster, cachevec_data, rep_l2miss):
    sub_clusters = kmeans_1d([cachevec_data[m] for m in cluster.members], k=3)
    impact = 0
    for sub in sub_clusters:
        l2_diff = sub.mean_l2 - rep_l2miss
        cycle_diff_est = 100 * abs(l2_diff)  # cycles per L2 miss
        impact += sub.member_count * cycle_diff_est
    return impact
```

これなら Sniper を回す前に broken cluster を impact 順に並べられる。

## 3. 最も手強い subcmd 6 で試す

提案した impact (L2 miss を代理にした推定) を実際に試す。前編で「同じ手法なのに効かなかった」最大の問題児が subcmd 6 だったので、ここではそれを見る。

前編では broken 候補を stdev/mean で選んで cluster 4 を補正したが、closure は 2.3% にとどまった。今回の impact 指標で選び直すと、top-1 は別のクラスタ cluster 0 に変わる:

| 選び方 | top-1 cluster | members | サブクラスタ構成 | impact 見積 | 補正後 gap | closed |
|---|---:|---:|---|---:|---:|---:|
| stdev/mean (前編) | 4 | 224 | [214, 5, 5] | 1.4B | −18.41% | 2.3% |
| impact (今回) | 0 | 265 | [59, 174, 32] | 119.0B | −19.13% | −1.5% |

(subcmd 6 の元の gap は −18.84%)

ここで impact 指標は意図通りに働いている。前編で見た cluster 4 は、重いサブクラスタにメンバーが 5 個ずつしかいない退化したクラスタで impact はわずか 1.4B。stdev/mean (347%) は高く出ても影響は小さい。impact はこれを正しく低く評価し、代わりに cluster 0 を選んだ。cluster 0 は代表点 (simpoint 1241) の L2 miss が 28K と極端に低いのに、265 メンバーの平均 L2 miss はその 100 倍以上あり、サブクラスタも 174 / 32 とメンバー数が多い。結果 impact は 119.0B に達する。「どのクラスタが最も誤って代表されているか」の選定は、stdev/mean より明らかに正しくなった。

ところが — それを補正しても gap は −18.84% → −19.13% とほとんど動かず、むしろわずかに悪化した (closed −1.5%)。119B ぶん動くと見積もったのに、実 cycle はほとんど動かなかった。

### 課題: 選定は正しいのに gap が動かない

ここで課題がはっきりする。impact による broken クラスタの選定そのものは、stdev/mean より正しくなった。にもかかわらず gap が縮まないのは、選定の問題ではなく、見積もった impact (119B) が実際の cycle 変化に結びついていないからだ。L2 miss を cycle に換算する係数 (~100 cycles/miss) が、この subcmd では合っていない疑いが強い。

### 次回へ

次回 [A3 緩和策の broken cluster 選定を signed impact にしたら gap closure が倍になった](09_2026-05-12-signed-impact-a3.md) で、この impact 指標を 9 subcmd 全体で評価し直す。そこで見つかる別の問題 (impact が補正の「向き」を区別していないこと) への対処として signed impact を導入して closure を 19.4% → 42.5% に改善し、あわせてここで見た subcmd 6 の「選定は正しいのに動かない」謎 — cycle/miss 係数が memory-bound subcmd で過大という原因 — にも踏み込む。
