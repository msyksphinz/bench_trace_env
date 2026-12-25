# SimPoint の cold-cache 仮説を再検証する (02. warmup を 50M に伸ばす)

## はじめに

これは [SimPoint vs Full-run 検証シリーズ](00_2026-05-10-simpoint-vs-full-run.md) の 3 本目になる。
前回 ([warmup 20M 検証](01_2026-05-10-simpoint-warmup-verification.md)) では、

- SIFT に 20M 命令の warmup 領域を入れて再シミュレーション
- 高重み 3 simpoint (合計重み 52%) で cycle 変化は **+0.06〜+1.0% でほぼゼロ**
- 「cold-cache が cycle 過小評価の主因」という仮説は 20M レベルでは支持されない

という結果を得た。
ただ「**20M では単純に短すぎるだけで、100M / 200M ぶん warmup を入れれば cycle gap が埋まる**」(以下、仮説 A) という可能性は残っていた。
今回はその仮説を潰すために、最も効果が出るはずだった simpoint 410 で warmup=50M を試した。

## 1. なぜ simpoint 410 を選んだか

403.gcc subcmd 1 の 15 simpoint のうち、warmup の効果が見えやすい候補として:
'
| 候補 | 特徴 | warmup の効きやすさ |
|---|---|---|
| **simpoint 410** | weight 0.19, IPC 1.81, DRAM access 18.8K (極小) | ◎ 効くなら一番大きく動くはず |
| simpoint 359 | weight 0.21, IPC 0.87, DRAM 197K (中) | △ 既に miss 多めで余地小 |
| simpoint 243 | weight 0.12, IPC 0.62, DRAM 44K | ○ |

simpoint 410 の魅力は、cold-cache 時の DRAM access density が **0.19 / Kinstr** で、Full-run subcmd 1 の **17 / Kinstr** との隔たりが圧倒的 (80×) なこと。
仮に warmup で本当にキャッシュが Full-run 並みに汚染されるなら、ここの伸びしろが最大になる。

## 2. 実験設定

QEMU のフロントエンドプラグインに渡す引数を 50M warmup 用に振り直す。

```bash
SIMPOINT=410
WARMUP=50000000   # 50M
INTERVAL=100000000

ff_target=$((SIMPOINT * INTERVAL - WARMUP))   # = 40,950,000,000
det_target=$((WARMUP + INTERVAL))             # = 150,000,000
```

これで SIFT には simpoint 直前 50M + simpoint 100M の合計 150M 命令が書き出される。
Sniper 側は

```bash
roi-icount:0:50000000:100000000
```

で先頭 50M を cache-only モードでウォームアップ → 続く 100M を detailed モードで計測する。

## 3. 結果

これまでの 3 条件 (cold / +20M / +50M) を並べると:

| simpoint 410 | cold (0M) | +20M warmup | +50M warmup |
|---|---:|---:|---:|
| Instructions (ROI) | 98,999,946 | 99,999,937 | 99,999,937 |
| **Cycles** | **54,778,515** | **55,353,755** | **55,396,128** |
| IPC | 1.81 | 1.81 | 1.81 |
| DRAM accesses | 18,804 | 21,749 | 26,547 |
| Δ cycles vs cold | — | **+1.05%** | **+1.13%** |
| Δ DRAM vs cold | — | +15.7% | +41.2% |

**観察:**

- warmup 量を 2.5× (20M → 50M) に増やしたのに、**cycle 変化は +1.05% → +1.13% でほぼ頭打ち**
- DRAM access 数は +15.7% → +41.2% と着実に増えている (= 長い warmup ほどキャッシュは確かに汚染される)
- にもかかわらず cycle に効いていない

## 4. 「DRAM が増えても cycle が動かない」を分解する

20M → 50M の差分だけ取り出して算数してみる。

```
extra DRAM accesses     : 26,547 − 21,749 = 4,798
extra cycles            : 55,396,128 − 55,353,755 = 42,373
1 access あたりの実効 cost : 42,373 / 4,798 ≈ 8.8 cycles/access
```

DRAM レイテンシは config で 200ns、2GHz で 400 cycle。MLP 込みの実効レイテンシは典型的には 50〜150 cycle 程度。
それに対して **1 access あたり 9 cycle** というのは異常に小さい。
これは

- MLP / out-of-order で DRAM stall がほぼ完全に隠蔽されている
- prefetch がよく効いている
- そもそも dependent でない load (= stall に効かない load) が多い

のいずれかで、要するに「**この simpoint の DRAM access は cycle にほとんど効かない種類のアクセス**」だということが見えてくる。

これは simpoint 410 の IPC 1.81 という値とも整合的で、
out-of-order スーパースカラ的にメモリ命令が全くボトルネックになっていない計算ヘビーな区間、と読める。

## 5. 仮説 A の死亡確認 + 仮説 C の補強

ここから言えるのは:

- **仮説 A** (20M では短すぎるだけ、もっと長ければ cycle が伸びる) は **事実上棄却**
  - 50M でも頭打ち傾向なので、100M / 200M でも +1% 台のままになる可能性が高い
  - 今の cycle gap (−13%) を埋めるためには、現状から +12% ぶん cycle が増える必要がある。これを warmup 延伸で実現するのは現実的ではない
- **仮説 C** (simpoint 自身の working set がコンパクトすぎて、いくら warmup を入れても cache miss が増えない) は **強い傍証** を得た
  - DRAM access は warmup を伸ばすぶん増えるが、cycle に効かない種類のアクセス
  - つまりこの simpoint は本質的に「キャッシュフレンドリー」で、Full-run 全体平均の miss density (17/Kinstr) には warmup を無限に長くしても到達できない可能性

ここで残る本質的な疑問は

> Full-run subcmd 1 全体では DRAM density 17/Kinstr なのに、なぜ重み 19% を占める simpoint 410 の DRAM density が 0.22/Kinstr (Full-run の 1/77) なのか？

ここを説明できる仮説が必要になる。
これは「クラスタ全体の挙動 vs 代表 simpoint の挙動」の問題、つまり SimPoint クラスタリングそのものに踏み込む話になる。

## 6. 次に進む方向性: 仮説 B (クラスタリングバイアス) の検証

SimPoint は basic block vector (BBV) のユークリッド距離で intervals をクラスタリングしている。
クラスタの代表 simpoint は「クラスタ重心に最も近い 1 個の interval」だが、

- BBV が似ている = 実行されているコード経路が似ている
- ただし「コード経路が似ている」と「キャッシュ動作が似ている」は別物

なので、もし simpoint 410 がたまたま「クラスタ内で最もキャッシュフレンドリーな点」を引き当てたなら、
クラスタの他のメンバー (実 BBV interval) はもっと miss が多いはず。
重み 0.19 で 134 intervals (= 0.19 × 709) が同じクラスタに分類されているわけだから、その 134 個がすべて simpoint 410 と同じ low-miss 挙動をするとは考えにくい。

これを検証する手順は:

1. **SimPoint を `-saveLabels` 付きで再実行**
   ```bash
   simpoint -loadFVFile bbv.bb -saveSimpoints out.simpoints \
            -saveSimpointWeights out.weights -saveLabels out.labels \
            -maxK 30
   ```
   これで全 BBV interval にクラスタ ID が振られた `out.labels` が出力される。

2. **simpoint 410 のクラスタに属する非代表 interval を 5〜10 個抽出**
   `out.simpoints` から simpoint 410 が属するクラスタ ID を引き、`out.labels` から同じ ID の interval をランダムに数個ピックアップ。

3. **それらを SIFT 生成 + Sniper 実行 (warmup なし、cold-cache のままで OK)**
   各 interval の cycles, IPC, DRAM access を取得。

4. **代表点 410 (cycles 54.8M, DRAM 18.8K) と非代表点の分散を比較**
   - 分散が **小さい** → クラスタリングは妥当、cycle gap の原因は別 (例: SimPoint がクラスタ重心とは少し離れた点を選んでしまう、Sniper config の何か、Full-run のオーバーヘッド)
   - 分散が **大きい** → 代表点 410 が偶然 low-miss 寄りを引き当てただけで、SimPoint 標準手法の限界が cycle 推定で露呈している

## 7. まとめ

- 20M warmup → 50M warmup と 2.5× に伸ばしたが cycle 変化は +1.05% → +1.13% で頭打ち
- 仮説 A (warmup 量不足) は事実上棄却
- DRAM access は確実に増えるが、1 access あたり 9 cycle 相当でしか効かない (MLP / 計算ヘビーな性質)
- 仮説 C (simpoint の working set がコンパクトすぎる) の傍証を得た
- 次は仮説 B (クラスタリングバイアス) を検証する
  - SimPoint を `-saveLabels` 付きで再実行
  - simpoint 410 のクラスタに属する非代表 interval を実走
  - 代表点との分散を見て、SimPoint 標準手法の限界を切り分ける

ここまでの試行を振り返ると、cold-cache 仮説は方向性としては正しく作用している (DRAM access は確かに増える) が、絶対量が cycle gap を説明できるレベルにない、ということが明確になってきた。
本質的な原因は「**SimPoint が選んだ代表 simpoint そのものが Full-run の挙動を代表していない**」可能性が高く、この検証には warmup ではなくクラスタ内の他 interval の挙動を直接見る必要がある。

仮説生存検査のたびに残された候補が絞り込まれていくので、次の検証 (仮説 B) で結論が出ると期待している。
