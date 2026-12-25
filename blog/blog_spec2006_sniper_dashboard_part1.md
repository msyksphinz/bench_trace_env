SPEC CPU2006(SPECint2006)をSniperで回して、SimPointで重み付き集計して、ボトルネックを眺めるためのダッシュボードを作った。AIに書かせたダッシュボード(`spec2006_work/notebooks/dashboard.py`)が結構よくできていて、まずは「ダッシュボード自体の構成」を前編としてメモしておく。

後編（結果の読み解きと考察）は `blog_spec2006_sniper_dashboard_part2.md` に分けた。

## ダッシュボードの狙い

- Sniperの `sim.out` から IPC / MPKI / DRAM帯域 / レイテンシ / TLB を拾う
- SimPoint weightで重み付き平均を取り、ベンチごとの代表値にする
- MPKI閾値でざっくり分類して「何が悪いのか」を早く掴む
- 表・棒・散布図・ヒートマップ・レーダーで、視点を変えつつ収束させる

## ダッシュボードの構成(`spec2006_work/notebooks/dashboard.py`)

VS CodeのPython Interactiveで動かす前提で、セルを順に実行していく。大きくは「設定表示」「データ集計」「可視化」「スコア表」の流れになっている。

### 0. Setup

`sniper_results/` の場所をいくつか候補から見つけて、見つからなければassertで止める。

### 1. Simulation Configuration

`sniper_results/**/sim.cfg` を一つ拾ってきて、CPU/ROB/分岐予測/L1/L2/TLB/DRAM/モードなどを `configparser` で抜く。

- 1a. Styled Table: パラメータ表をカテゴリ色分けで表示
- 1b. Block Diagram: matplotlibで「それっぽい構成図」を描く

ブロック図はブログにも貼れる（貼った）。

![](blog_assets/spec2006_dashboard/01_arch_block_diagram.png)

### 2. Data Collection

ここがコア。

- `sim.out` を行ベースでパースして、IPC/Branch MPKI/DTLB MPKI/L2 MPKI/DRAM MPKI/DRAM BW%…を取る
- `ipc_estimation.csv` から (subcmd, simpoint)->weight を読み、weightで重み付き平均
- ベンチマーク単位の `df` と、simpoint単位の `df_sp` を作る

「L2 miss rateは高いのにMPKIが低い」みたいなケースは頻出で、そこを誤読しないためにMPKIを主信号にする、という設計になっているのは良い。

### 2. Bottleneck Classification

分類ルールはMPKI閾値で6分類。

- DRAM-bound: DRAM MPKI > 50 もしくは DRAM BW > 50%
- LLC+DRAM: L2 MPKI > 15 かつ DRAM MPKI > 15
- LLC-bound: L2 MPKI > 5 かつ DRAM MPKI > 5
- TLB-bound: DTLB MPKI > 50 もしくは L2-TLB MPKI > 20
- Branch-bound: Branch MPKI > 10
- Compute-bound: それ以外

### 3〜12. 可視化とテーブル群

可視化は多いが、基本的には以下を押さえれば十分。

- IPC Overview: まず状況把握（分類色付き）
- MPKI比較: どの階層が刺さっているか（ログスケール）
- ヒートマップ: 指標を正規化して「赤=悪い」に統一
- 散布図: DRAM MPKI vs IPC（バブルサイズ=L2 MPKI）
- SimPoint分布: 平均の裏にあるばらつき確認
- SPECスコア表: `ipc_summary.csv` から ratio とgeomean

後編では、この可視化を実際の値に当てて読んでいく。

