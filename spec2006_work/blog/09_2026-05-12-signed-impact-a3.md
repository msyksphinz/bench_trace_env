# 分割対象クラスタの選定基準をもう一度変える (09. signed impact)

前回で、cachevec の L2 miss から分割対象クラスタ (代表 simpoint がメンバをうまく代表できていないクラスタ) を選ぶ選定スコア (impact) ── どのクラスタを優先して分割するかを点数化する計算式 ── を試行した (cachevec で分割対象クラスタ検出 → sub-clustering → 追加 Sniper)。
最も手強い subcmd 6 では、impact による選定は stdev/mean より正しくなったものの、補正しても誤差がほぼ動かないという別の謎も見えた。

今回はまず、その impact を 403.gcc の 9 subcmd 全てに適用する。素直な absolute impact (= `Σ members × |L2_diff|`) で top-1 の分割対象クラスタを選ぶと:

- aggregate 誤差 −12.82% → −10.33%、誤差削減率 19.4% にとどまった
- subcmd 1, 5 では誤差が 悪化 し、subcmd 8 では overshoot

つまり分割対象クラスタの「選び方」にまだ問題が残っている。その対策が signed impact だ。今回はそれを実装して再評価する。
結論を先に書くと:

- 誤差削減率が 19.4% → 42.5% に倍増
- 特に subcmd 1, 3, 5 で top-1 cluster がガラリと変わり、各々誤差を 60〜87% 削減

## 1. なぜ absolute impact では足りなかったか

9 本目で導入した選定スコア (impact) は

```
impact = Σ_sub  members_in_sub × |sub_L2_miss − rep_L2_miss| × 100
```

絶対値で測っていたので、cluster が rep に対して全体的に重い (under-rep) か 軽い (over-rep) かを区別しなかった。

例 (subcmd 1):

| cluster | members | rep cycles | true mean (推定) | rep の bias |
|---:|---:|---:|---:|---:|
| 2 (新) | 122 | 113.8M | 236M | 過小評価 (under-rep) |
| 9 (新) | 51 | 483.3M | ~240M | 過大評価 (over-rep) |

absolute impact 計算ではどちらも `Σ members × |L2 diff|` が大きく出るので、cluster 9 が top-1 に選ばれてしまった。
しかし cluster 9 は 過大評価 なので、それを修正すると SP estimate が 減って誤差が逆に悪化する (subcmd 1 全体の誤差が −13.08% から −19.46% に)。

正しいのは under-rep の cluster 2 を選んで修正することで、それなら SP estimate が増えて誤差が縮む方向に効く (前のシリーズで subcmd 1 単独で誤差削減率 76% を達成済)。

## 2. signed impact の導入

修正案はシンプル:

```
signed_impact = Σ_sub  members_in_sub × (sub_L2_miss − rep_L2_miss) × 100
                                       ↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑↑
                                       絶対値を外す
```

- signed_impact > 0 → sub members が rep より L2 miss が多い → rep が under-rep
- signed_impact < 0 → sub members が rep より L2 miss が少ない → rep が over-rep

各 subcmd の cycle 誤差の方向に応じてターゲットを選ぶ:

```python
if subcmd_gap < 0:           # SP < Full、SP が不足
    # under-rep を優先 (修正で SP を増やす)
    targets = sorted(clusters, key=lambda c: -c.signed_impact)
elif subcmd_gap > 0:          # SP > Full
    # over-rep を優先 (修正で SP を減らす)
    targets = sorted(clusters, key=lambda c: c.signed_impact)
```

403.gcc は全 9 subcmd で誤差 < 0 なので、正の signed_impact が大きいクラスタを優先的に修正 する。

## 3. 実装と再評価

### 3.1 signed top-1 で cluster 選定が変わった subcmd

subcmd 1, 3, 5 の 3 つで top-1 cluster がガラリと変わった:

| sub | abs top-1 (旧) | signed top-1 (新) |
|---:|---|---|
| 1 | cluster 9 (signed −6.92B, over-rep) | cluster 2 (+5.60B, under-rep) |
| 3 | cluster 15 (signed −38.20B, over-rep) | cluster 2 (+16.56B, under-rep) |
| 5 | cluster 1 (signed −4.59B, over-rep) | cluster 8 (+6.51B, under-rep) |

subcmd 3 の絶対値最大は cluster 15 (|−38.20B| = 38.20B) だったが、これは over-rep だったので誤差削減に逆効果。
signed で再選定した cluster 2 (+16.56B、under-rep) は impact 絶対値で 2 番目だったが、修正方向が正しいため大幅な誤差削減につながる。

その他の subcmd は abs と signed で top-1 が一致 (元々 under-rep が impact 最大だった)。

### 3.2 必要な追加 Sniper 実行

abs 版で既に走らせた 27 run + 既存データから、signed 版で追加で必要なのは subcmd 3 と 4 と 5 の合計 10 run だけ:

| subcmd | 新 top-1 cluster の sub-rep |
|---:|---|
| 3 (cluster 2) | 159, 1044, 217 (rep 144 は既存) |
| 4 (cluster 10) | 810, 784, 779, 518 |
| 5 (cluster 8) | 11, 924, 446 (rep 972 は既存) |

8 並列で約 30 分。

### 3.3 全 9 subcmd の結果

| sub | top-1 cluster | signed_impact | A3 誤差 | 誤差削減率 |
|---:|---:|---:|---:|---:|
| 1 | 2 | +5.60B | −5.03% | 61.5% ✓ |
| 2 | 1 | +10.27B | −7.50% | 54.2% ✓ |
| 3 | 2 | +16.56B | −1.82% | 86.8% ✓ |
| 4 | 10 | +1.63B | −7.57% | 11.8% |
| 5 | 8 | +6.51B | −1.86% | 79.2% ✓ |
| 6 | 0 | +119.00B | −19.13% | −1.5% |
| 7 | 11 | +43.93B | −11.12% | 12.1% |
| 8 | 14 | +23.30B | +1.06% | 88.3% ✓ |
| 9 | 11 | +2.35B | −8.80% | 27.4% |
| AGG | — | — | −7.37% | 42.5% |

5 つの subcmd で 50%+ の誤差削減率を達成 (1, 2, 3, 5, 8)。

### 3.4 aggregate 比較

| 試行段階 | aggregate 誤差 | 誤差削減率 |
|---|---:|---:|
| 原版 SimPoint (9 subcmd) | −12.82% | (baseline) |
| absolute top-1 impact A3 | −10.33% | 19.4% |
| signed top-1 impact A3 (今回) | −7.37% | 42.5% ✓ |
| subcmd 1 単独で完全 A3 (シリーズ 7 本目) | subcmd 1: −3.12% | (76%) |

誤差削減率が 倍増。同じ Sniper 計算量で 2.2× の効果。

## 4. 残課題: subcmd 6 と 7 の解離

signed_impact 大きいのに誤差削減率 小さい subcmd:

| sub | signed_impact (期待効果) | 実際の削減率 |
|---:|---:|---:|
| 6 | +119.00B (誤差 の 36%) | −1.5% (なぜ?) |
| 7 | +43.93B (誤差 の 7.6%) | 12.1% |

subcmd 6 cluster 0 は signed_impact が突出して大きいのに誤差がほぼ動かなかった。これはなぜか?

### 仮説: cycle/miss コストが subcmd 依存

signed_impact の式は「miss 回数の差 × 100 cycle」で cycle に換算している。この 100 cycle/miss は subcmd 1 cluster 8 で実証した推定値 (DRAM 200ns × 2GHz / MLP 補正 = 100 cycles 程度) だ。

ここで「1 miss = 100 cycle」と置けるのは、miss が 1 個ずつ順番に処理され、その都度パイプラインがフルに止まる場合に限られる。つまりこの換算は miss どうしの待ち時間が一切重ならない (直列) と仮定した、損が最大になるケースの見積もりだ。

ところが memory-bound subcmd (IPC 0.41 の subcmd 6, IPC 0.29 の subcmd 7) では事情が違う:

- 多数の L2 miss が同時並行で DRAM に飛ぶ (MLP が高い) ので、長い待ち時間どうしが重なって隠れる
- その結果、miss 1 個が実際にパイプラインを止める時間は 100 cycle よりずっと短くなる (例: 30 cycle 程度)
- すると「miss 回数の差 × 100」で出した signed_impact は実際の cycle 差より大きく出る = 過大評価になる

これが「signed_impact は突出して大きいのに誤差が動かない」subcmd 6 の正体ではないか、というのが今の仮説だ。

### 改善案 (未実装): cycle/miss 係数を実測で校正する

根っこの問題は「1 miss = 100 cycle」を全 subcmd 共通の固定値にしていることだ。実際の係数は MLP の高さで変わるのだから、**推定で決め打ちするのをやめて、subcmd ごとに 1 回だけ実測する**のが素直な対策になる。

手順はシンプル:

1. 各 subcmd で Sniper を **1 本だけ余分に**走らせる (クラスタ内の sub-rep を 1 個ピックして実行)
2. その実測結果から「miss が 1 回増えると実際に何 cycle 増えたか」を逆算する:

   ```
   cycles_per_miss[sub] = (実測した cycle 差) / (実測した L2 miss 差)
   ```

3. 得られた subcmd 固有の係数で、その subcmd の全クラスタの signed_impact を計算し直す:

   ```python
   signed_impact_calibrated = Σ members × (sub_L2 − rep_L2) × cycles_per_miss[sub]
   ```

要は、式の中の固定値 100 を **「その subcmd で実際に測った値」** に差し替えるだけだ。MLP が高い subcmd 6 では係数が小さく出る (例: 100 → 30) ので、signed_impact の過大評価が自動的に縮み、クラスタ間の優先順位が正しく並び直す見込み。

追加コストは subcmd あたり Sniper +1 本 (9 subcmd で +9 本) と小さく、得られる校正は全クラスタに効く。

## 5. シリーズの収束図 (10 本目時点)

| 仮説/手法 | ステータス | aggregate 誤差 | 誤差削減率 |
|---|---|---:|---:|
| 元仮説: cold cache | 棄却 | — | — |
| A: warmup 量不足 | 棄却 | — | — |
| B: クラスタリングバイアス | 確定支持 | — | — |
| A3 緩和策 (cachevec + sub-cluster) | 実装成功 | — | — |
| absolute impact top-1 | 部分的 | −10.33% | 19.4% |
| signed impact top-1 (今回) | 大幅改善 | −7.37% | 42.5% |
| (将来) 動的係数 + top-3 | 期待値 | — | 〜70-80% |

## 6. まとめ

- 選定スコア (impact) を「絶対値」 から「符号付き (signed)」 に変更
  - 過小評価 cluster (under-rep) と過大評価 cluster (over-rep) を区別
  - subcmd の誤差方向 (大体は負方向) に応じて適切なクラスタを優先
- 9 subcmd の集計 誤差削減率: 19.4% → 42.5% に倍増
- 特に効いたのは subcmd 1 (cluster 9 → 2)、subcmd 3 (cluster 15 → 2)、subcmd 5 (cluster 1 → 8) で top-1 cluster がガラリと変わったケース
- 5 つの subcmd で 50%+ の誤差削減率 達成
- 追加コストはわずか 10 Sniper runs (8 並列で 30 分)

## 7. 次の課題

1. 動的 cycle/miss 係数推定: 100 cycles/miss は固定値で、MLP が高い memory-bound subcmd では過大評価。各 subcmd で実 Sniper の結果から係数を逆算するフィードバックループを追加
2. top-N (N>1) signed 適用: 各 subcmd で signed_impact 正のクラスタを順次修正していけば、残り誤差もさらに縮められるはず
3. 本実装パイプライン: `make estimate_ipc` の前段に
   - cachevec 並列実行
   - signed impact 計算 + 上位 cluster 抽出
   - sub-cluster 用 Sniper 自動追加実行
   - 補正済み estimate 出力
   を統合
4. 他ベンチマーク (401.bzip2, 429.mcf) への展開: 同じ手法で誤差がどこまで縮むか確認

## 副産物

- signed impact 計算の実装 (Python ~50 行、`a3_signed_plan.json` 生成)
- subcmd 3, 4, 5 の追加 cluster 内 Sniper データ (10 サンプル)
- 「選定スコア (impact) の方向を考慮することの重要性」 の定量的実証 (誤差削減率 19.4% → 42.5%)

シリーズはこれで一区切りつき、次は本実装パイプラインへの統合と他ベンチマークの検証に進む段階。
