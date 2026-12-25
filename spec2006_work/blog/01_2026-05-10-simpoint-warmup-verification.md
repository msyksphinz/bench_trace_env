# SimPoint の cold-cache 仮説を検証する (01. warmup 付き SIFT)

## はじめに

[前回の記事](00_2026-05-10-simpoint-vs-full-run.md) で、SPEC CPU 2006 / 403.gcc を SimPoint (100M interval) と Full-run の 2 通りで比較したところ、

- 命令数: −1.1% で実質一致
- サイクル数: −8〜−13% で SimPoint が過小評価
- DRAM アクセス回数: −15〜−26% で SimPoint が過小評価

という結果になった。
そして「**SIFT ファイルにキャッシュウォームアップ領域がなく、Sniper が `--no-cache-warming` + `roi-icount:0:0:100M` で起動しているため、cold cache で simpoint を実行していること**」が最も整合する仮説、と書いた。

ただしそこでも書いたとおり、これは相関ベースの仮説に過ぎない。
今回は SIFT 生成側に手を入れて 20M 命令の warmup 領域を含めた状態で Sniper を回し直し、
仮説が支持されるか (cycle 過小評価が解消するか) を実験で確かめてみた。

## 1. 検証実験の設計

### 1.1 改修ポイント

QEMU 側 (SIFT 生成) と Sniper 側 (実行時) の 2 か所をいじる必要がある。

**QEMU 側**: simpoint の 20M 命令手前から SIFT に書き出すように変える。

```bash
# 現状
fast_forward_target=$((simpoint * interval))   # = simpoint × 100M
detailed_target="${interval}"                   # = 100M

# 変更後
warmup=20000000
fast_forward_target=$((simpoint * interval - warmup))   # 20M 早めに切り上げる
detailed_target=$((warmup + interval))                  # 20M warmup + 100M simpoint = 120M
```

**Sniper 側**: warmup 区間を cache-only モードで処理し、続く 100M を detailed モードで計測する。

```bash
# 現状
"${RUN_SNIPER}" --roi-script --no-cache-warming -s "roi-icount:0:0:100000000" ...

# 変更後
"${RUN_SNIPER}" --roi-script -s "roi-icount:0:20000000:100000000" ...
# --no-cache-warming は外す
```

これで「simpoint 直前 20M 命令ぶんのキャッシュ汚染を経験した状態」で detailed 区間に入ることになる。

### 1.2 実験対象

403.gcc subcmd 1 の 15 個の simpoint のうち、重みの大きい 3 つ (合計 52%) で先行検証する。

| simpoint | weight | cold-cache での IPC |
|---:|---:|---:|
| 243 | 0.120 | 0.62 |
| 410 | 0.186 | 1.81 |
| 359 | 0.213 | 0.87 |

特に simpoint 410 (重み 19%、IPC 1.81、DRAM access 数も極端に少ない) は「cold-cache の恩恵で楽観的すぎる cycle が出ている疑惑がある代表点」として、warmup を入れたら cycle が大きく増えるはず…と仮説では予測される。

## 2. 事前確認: sim.out の Instructions フィールドは ROI 区間か全区間か

warmup を入れた瞬間に sim.out の `Instructions` が「100M (= ROI のみ)」を返すのか「120M (= warmup + detailed)」を返すのかが Sniper のバージョン依存で挙動が変わる可能性がある。
ここを確認しないと `extract_ipc.py` 側で命令数が二重カウントされて推定値が破綻するので、まずここから片付ける。

既存の SIFT (100M 命令) を流用して Sniper 引数だけ `roi-icount:0:20M:80M` に変えれば、SIFT 生成までやらずにこの 1 点だけ確認できる。
simpoint 243 で実走したところ、

| | warmup なし `0:0:100M` | warmup あり `0:20M:80M` |
|---|---:|---:|
| `Instructions` | 98,999,968 | 79,999,969 |
| `Cycles` | 158,538,115 | 127,884,040 |

`Instructions` フィールドは detailed 区間ぴったりの値 (80M) を返してきた。
つまり **`Instructions` = ROI bound** で、warmup を入れても本物の 100M detailed 実走では `Instructions = 100M` が返ってくる、と判断できる。
[`extract_cycles_time_from_simout`](../scripts/estimate_ipc.py) は無修正で OK。

副次的な確認: Sniper のサマリ行 `Simulated 80.0M instructions, 201.1M cycles, 0.40 IPC` も detailed 区間ぶんを表示しており一貫している。

## 3. 本実験: simpoint 直前 20M 命令を SIFT に含めて再シミュレーション

### 3.1 SIFT 生成

QEMU プラグインの引数だけ変えた一発スクリプトで simpoint 243 / 410 / 359 を生成する。

```bash
SIMPOINT=410
WARMUP=20000000
ff_target=$(( SIMPOINT * 100000000 - WARMUP ))
det_target=$(( WARMUP + 100000000 ))
qemu-riscv64 -L /riscv-linux/sysroot \
  -plugin libqemu-frontend.so,fast_forward_target=${ff_target},detailed_target=${det_target},output_file=... \
  ../run_base_ref_gcc.0000/gcc_base.gcc 166.i -o 166.s
```

3 つともエラーなく完了。SIFT ファイルサイズの増加は元比 +15〜20% でほぼ命令数に比例。

### 3.2 Sniper 実行

```bash
run-sniper -c riscv.cfg --roi-script \
  -s "roi-icount:0:20000000:100000000" \
  --traces=simpoint_${SIMPOINT}_w20000000.sift
```

ログに `[ROI-ICOUNT] Warmup for 20000000 instructions` / `Detailed region of 100000000 instructions` が出ており、意図どおり動いていることを確認。

## 4. 結果: cycle はほぼ変わらず

3 simpoint の cold-cache 版と warmup 20M 版を並べる。

### simpoint 243 (weight 0.12)

| | cold | +20M warmup | Δ |
|---|---:|---:|---:|
| Instructions | 98,999,968 | 99,999,970 | +1.0M (= +1.0%) |
| Cycles | 158,538,115 | 160,146,277 | **+1.0%** |
| IPC | 0.62 | 0.62 | 0 |
| DRAM accesses | 44,213 | 49,152 | +11% |

### simpoint 410 (weight 0.19) — 仮説で「最も影響が出るはず」だった代表点

| | cold | +20M warmup | Δ |
|---|---:|---:|---:|
| Instructions | 98,999,946 | 99,999,937 | +1.0M (= +1.0%) |
| Cycles | 54,778,515 | 55,353,755 | **+1.0%** |
| IPC | 1.81 | 1.81 | 0 |
| DRAM accesses | 18,804 | 21,749 | +16% |

### simpoint 359 (weight 0.21) — 中程度のキャッシュミス挙動

| | cold | +20M warmup | Δ |
|---|---:|---:|---:|
| Instructions | 98,999,963 | 99,999,990 | +1.0M (= +1.0%) |
| Cycles | 113,757,346 | 113,830,759 | **+0.06%** |
| IPC | 0.87 | 0.88 | 〜0 |
| DRAM accesses | 196,724 | 206,998 | +5% |

### サマリ

3 simpoint 合計で重み 52% を占めるにもかかわらず、cycle 変化は +0.06〜+1.0%。
仮説どおりなら少なくとも +5〜+10% は cycle が増えてほしかったが、ほぼゼロ。

**仮説 (warmup なしによる cold cache が cycle 過小評価の主因) は、20M warmup レベルでは支持されない。**

### 補足: DRAM access は増えたのに IPC が動かない理由

ここで一点補足しておく。
`sim.out` に出ている `num dram accesses` は **ROI (= detailed 区間) のみをカウント** する Sniper の標準挙動なので、上の表の数字は

- warmup 20M (cache-only モード) で起きた DRAM access は計上されない
- どちらの行も同じ「100M 命令の detailed 区間」で発生した DRAM access 数

を比較していることになる。

つまり今回の +5〜+16% という DRAM access 増は **「detailed 区間に入る瞬間のキャッシュ状態の差 (空 vs 直前 20M ぶん) が、detailed 区間内の cache miss にどれだけ波及したか」** を見ていることになる。
仮説が予想したメカニズム (warmup → detail で realistic な miss → cycle 増) **の方向性としては効いている** わけだ。

ただ問題は絶対量で、simpoint 410 の場合:

```
extra DRAM accesses     : 21,749 − 18,804 = 2,945
推定 extra cycles       : 2,945 × ~100 (MLP 込みの実効レイテンシ)
                        ≈ 295,000 cycles
実際の cycles 増        : 55.4M − 54.8M = 575,000 cycles
total cycles            : ~55M
```

「DRAM access が +16% 増える」は確かに発生しているのだが、**1 simpoint 100M 命令ぶんに対して絶対数が 3,000 アクセス程度** しかなく、サイクル換算で 30 万 cycles。total 55M cycles の中ではノイズと変わらないレベルでしか動かない。

この simpoint の DRAM access density は warmup 後でも **0.22 / Kinstr**。
これに対し Full-run subcmd 1 全体は **17 / Kinstr**。
**80× の隔たり** が依然として残っており、20M warmup では「detailed 区間のキャッシュ状態を Full-run 並みに realistic にする」レベルには到達できていない、というのが正しい解釈になる。

「DRAM access が +5〜16% 動いた」という結果は、仮説のメカニズムが正しい方向に効いていることの**弱い証拠**にはなるが、cycle gap (−13%) を埋めるためには **絶対量で 1〜2 桁足りない**。

これが「20M ではダメで 200M なら埋まる」(= 仮説生存) のか、それとも「どれだけ warmup を伸ばしても simpoint 自身の working set がコンパクトな限り埋まらない」(= 仮説死亡、別原因) なのかが、次の検証実験で見極めるべきポイントになる。

## 5. なぜ仮説が外れたか

20M warmup では cycle が増えなかった理由として、いくつかの可能性がある。

### 5.1 20M は単純に短すぎる

Full-run の simpoint 410 到達時点では、それまでに **41B 命令** が実行されている。
それに対して 20M は 41B の 0.05% でしかない。
Full-run の「実際にそこまでに育ってきたキャッシュ汚染状態」を再現するには圧倒的に短い、という説。

ただこれだと「100M detailed 実走そのもの」のうち最初の数 M で cold→warm に遷移するというモデルとも矛盾していて (Full-run のキャッシュ状態はずっと汚染されたまま 100M 走っている)、
warmup が短いことで失われるサイクル数の見積もりは難しい。

### 5.2 simpoint の working set がそもそもコンパクト

simpoint 410 の DRAM access 数は warmup を入れても 22K (per 100M instr)。
これに対し Full-run subcmd 1 全体での DRAM access レートは ~17 / Kinstr (= 1.7M per 100M instr)。
**80× の差** がある。
仮に warmup を無限に長くしてキャッシュをすべて埋めても、simpoint 410 の 100M 命令がアクセスするキャッシュラインがそもそも L2 に収まる量しかない場合、ミス率はそれ以上増えない。

つまり「**simpoint 410 が表す BBV パターンは本質的にキャッシュフレンドリーで、Full-run の平均的な振る舞いを代表していない**」可能性。

### 5.3 SimPoint クラスタリングのバイアス

SimPoint は BBV (basic block vector) のユークリッド距離で intervals をクラスタリングする。
BBV が似ている = 実行されているコード経路が似ている、という前提で。
ただ 「BBV が似ている」 と 「ランタイムのキャッシュミス挙動が似ている」 は別物で、

- BBV が似ていてもアクセスするデータレイアウトが異なる intervals
- BBV が似ていても先行コードによる cache pollution が大きく異なる intervals

がクラスタ内に混在しうる。
クラスタ代表 simpoint がたまたま「BBV 中心 かつ キャッシュ動作的にやさしい点」を選んだ場合、
クラスタ内の非代表 interval (= Full-run で実際に走る分の大半) はもっと miss が多いことになる。
これだと warmup 量を変えても何も解決しない。

## 6. 次の検証アプローチ

仮説の生死を完全に決着させるためには、次のどれかが要る。

| 案 | 内容 | コスト | 得られる情報 |
|---|---|---|---|
| A | warmup を 100M / 200M まで伸ばす | 各 simpoint で SIFT 再生成、Sniper 再実行 | 「cold cache 仮説」を完全に殺せるか |
| B | クラスタ内の非代表 interval を実走 | BBV ファイルから各クラスタ内のメンバー interval を抽出して Sniper 実走、代表 simpoint と比較 | クラスタリングバイアスの定量化 |
| C | Full-run の per-100M-interval cycle 分布を可視化 | Sniper の sim.stats を 100M ごとに区切るカスタム計測が要る | SimPoint 推定値が分布のどこに位置するかの俯瞰 |

個人的には **B が最も情報量が大きい** と考えている。
A は「仮説をどこまで延命させるか」のチューニングに過ぎず、結局棄却される可能性が高い。
C は Sniper を改修して 100M ごとに stats をスナップショットする必要があり、実装コストが高い。
B なら BBV ファイルとクラスタリング結果 (`bbv_*.simpoints` / `bbv_*.weights`) から「クラスタ k に属する全 interval」のリストが取れるので、その中からランダムに 5〜10 interval 選んで実走するだけ。

クラスタ内の cycle 分散が小さければ「クラスタリングは妥当、cold cache 含む別要因」、
分散が大きければ「クラスタリングそのものが cycle 推定には不十分」と切り分けられる。

## 7. まとめ

- 前回立てた cold-cache 仮説を、20M warmup を SIFT 先頭に追加した実験で検証した
- 高重み 3 simpoint (合計重み 52%) で cycle 変化は +0.06〜+1.0%、ほぼゼロ
- **20M warmup レベルでは仮説は支持されない**
- DRAM access 数は確かに +5〜+16% 増えたが、絶対数は Full-run 平均の 80× 少ないままで、cold cache だけでは説明しきれない
- 次は (A) より長い warmup で完全に cold-cache を殺すか、(B) クラスタ内の非代表 interval を実走してクラスタリングバイアスを切り分けるかのどちらか

「観測 → 仮説 → 検証 → 棄却」というプロセスを回せたこと自体は良かった。
仮説が一発で当たらないのが研究的には正しい姿で、ここから先は前回より粒度の細かい仮説を立てなおす段階に入る。

副産物として、SIFT 生成時に warmup 領域を含める仕組みは「動くこと」が確認できたので、
仮にこの仮説が他の原因と複合している場合でも、warmup 機能を本実装に取り込んで損はない。
ただし `make estimate_ipc` 側のロジックは今回の sim.out 確認のおかげで無修正で済むことも分かったので、
本実装の作業範囲は SIFT 生成スクリプトと Sniper 起動スクリプトの 2 か所で済む見込み。

次回はおそらく (B) の「クラスタ内分散」を回す予定。
