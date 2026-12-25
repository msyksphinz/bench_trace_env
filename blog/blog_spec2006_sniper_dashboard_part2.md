前編（ダッシュボードの構成）は `blog_spec2006_sniper_dashboard_part1.md` に分けた。ここではInteractive実行で出てきた結果（`sniper_results/` の `sim.out` をSimPoint weightで重み付けして再集計したもの）を眺める。

この手の話は「最速はどれ」よりも「遅い理由が何か」を掴む方が価値がある。今回の結果は、ベンチごとにDRAM / LLC / 分岐が綺麗に分かれた。

## まずはIPCの全体像

![](blog_assets/spec2006_dashboard/03_ipc_overview.png)

今回のIPC（重み付き平均）はだいたいこんな感じ。

- 速い側: `400.perlbench`(IPC=1.306), `458.sjeng`(IPC=1.170), `456.hmmer`(IPC=1.087)
- 死: `462.libquantum`(IPC=0.282), `471.omnetpp`(IPC=0.276), `429.mcf`(IPC=0.115)

速い遅いが分かったら、次は「どこが悪いか」をMPKIで殴る。

## MPKIで殴る（階層別比較）

![](blog_assets/spec2006_dashboard/04_mpki_comparison.png)

ログスケールなので、突出がそのまま浮く。`429.mcf` は見た瞬間に「メモリだな」で終わる。

## ヒートマップ（正規化、IPC反転）

![](blog_assets/spec2006_dashboard/05_bottleneck_heatmap.png)

この図の良いところは、指標を列ごとに正規化しているので「値の単位が違う問題」を消している点。IPCを反転して赤=悪いに揃えているのも地味に効く。

## DRAM MPKI vs IPC（バブル=L2 MPKI）

![](blog_assets/spec2006_dashboard/07_dram_mpki_vs_ipc.png)

だいたい「DRAM MPKIが増えるほどIPCが死ぬ」がそのまま出る。さらにバブルサイズ=L2 MPKIなので、LLC側の圧も同時に見える。

## 429.mcf がやばい（DRAM + TLB）

`429.mcf` はDRAM MPKI=163.6と突出している。さらに

- L2 MPKI=81.8
- DTLB MPKI=107.2
- L2TLB MPKI=52.5

で、メモリ階層だけではなくTLB側まで壊れている。これはもう「キャッシュが効かない」＋「ページウォークまで走る」という、メモリシステムの悪いところ全部セットみたいな挙動。

この状態でIPC=0.115はむしろ納得で、コア幅やROBをいじるより先に、TLB/ページサイズ/局所性/プリフェッチ/DRAMレイテンシ、みたいな話になる。

## 分岐律速（gobmk / sjeng）

- `445.gobmk`: Branch MPKI=18.8 / IPC=0.986
- `458.sjeng`: Branch MPKI=13.7 / IPC=1.170

この2つはDRAM/L2が綺麗なので「分岐予測を良くすると効く」タイプ。逆に言うと、メモリ側をいじっても効きにくい。

## 積み上げで見る（L1D/L2/DRAM）

![](blog_assets/spec2006_dashboard/10_stacked_miss_pressure.png)

この図は「どこで落ちているか」の雰囲気が一番早い。DRAMまで落ちているベンチは、まあ遅い。

## SimPoint分布（mcfの中身）

![](blog_assets/spec2006_dashboard/08_simpoint_distribution_429.mcf.png)

SimPointは平均だけ見ていると事故るので、上位weightのsimpointを並べて「偏り」を見る。`mcf` はだいたいどのsimpointも死んでいて、逆に言うと改善は素直に効くはず（改善できれば、だが）。

## 画像生成のやり方（ブログ添付用）

このブログに貼った画像は、以下のスクリプトで `sniper_results/` から自動生成した。

`spec2006_work/scripts/export_dashboard_figures.py`

PNG生成のために（Plotly+KaleidoがChromeを要求するので）Chromeを作業ディレクトリ配下に入れている。

```bash
python3 -m pip install -U kaleido "plotly>=6.1.1"
kaleido_get_chrome --path blog_assets/kaleido_chrome
python3 spec2006_work/scripts/export_dashboard_figures.py \
  --results spec2006_work/sniper_results \
  --out blog_assets/spec2006_dashboard \
  --target-bench 429.mcf
```

## おわり

今回の結果は綺麗に分かれていて、`mcf` のような「メモリ+TLBで死ぬやつ」と、`gobmk/sjeng` のような「分岐で死ぬやつ」が同じスイートに並んでいるのが面白い。

次は `sim.cfg` のいじり方（TLB、LLC、プリフェッチ、DRAMレイテンシ）をパラメータ掃き出しして、ダッシュボードで差分比較できるようにしていく。

