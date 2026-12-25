# Sniper の roi-icount で「指定した命令数より 1M 命令ぶん少なく ROI が取れる」問題を追う

## はじめに

SPEC CPU 2006 を SimPoint + Sniper で回すとき、`SIMPOINT_INTERVAL` を 20M / 100M に振った結果を素朴に突き合わせると、
**全ベンチマークで一律 +4.21% の命令数オフセット** が観測される、という現象に遭遇した。

この値があまりにきれいに固定されているので「集計式の差か、SimPoint 重みの正規化のせいかな」と最初は思っていたのだが、
細かく調べていくと **Sniper の `roi-icount` スクリプトが warmup_length=0 で起動したときに、
ROI の開始が 1,000,000 命令ぶん遅れる** という挙動が原因だった。

修正自体は `core/hook_periodic_ins/ins_global` を縮めるだけなのだが、
原因を追っていく過程で「`roi-icount.py` の早期 return を消す」という素朴なパッチが
実は ROB-timer の状態遷移を壊してしまうこともわかったので、調査の経緯ごとまとめておく。

使ったベンチマーク環境は [bench_trace_env](https://github.com/msyksphinz-self/bench_trace_env)、シミュレータは Sniper の rob_timer モード。

## 1. 現象: subcmd によらない +4.21% の固定オフセット

`SIMPOINT_INTERVAL` を 20M と 100M で振って、subcmd 単位で `total_intervals × avg_inst_per_interval` を比較すると、
**35 subcmd 全てで Δi% が +4.18 〜 +4.21% にきれいに揃う**。
SimPoint クラスタリングは間隔ごとにゼロから走るはずなので、こんなにきれいに固定値が出るのは怪しい。

実測した「1 interval あたりの命令数」を CSV から逆算すると、

- **20M 設定**: 1 interval ≈ **18,999,944 命令** (公称 20M との差 = **1,000,056 命令**)
- **100M 設定**: 1 interval ≈ **98,999,946 命令** (公称 100M との差 = **1,000,054 命令**)

35 subcmd 全体で見ても欠落量は 1,000,036 〜 1,000,099 命令の範囲に収まっており、
**インターバル長によらず ~1M 命令ぶん一定で欠落** している。

この一定欠落量が比率に効いて、

```
20M 推定値  = (20M − 1M) / 20M × T_real = 0.95 × T_real
100M 推定値 = (100M − 1M) / 100M × T_real = 0.99 × T_real
比 (100M / 20M) = 0.99 / 0.95 = 1.0421  →  +4.21%
```

という固定オフセットが効いている、というのが算出の構造。

## 2. SIFT は完全に取れている

最初は QEMU 側のインターバル境界処理を疑った。
`SIFT_DIR` の中身を見れば実態がわかると思って、まずは simpoint の `sim.out` を 1 つ覗く。

```
Instructions                       |   18999953
Cycles                             |   15252391
IPC                                |        1.25
Time (ns)                          |    7626196
```

`Instructions = 18,999,953` で、20M に対してきっちり ~1M 短い。
ところが SIFT トレース自体のサイズや内部のレコード数を見ると、こちらは **20M 命令ぶんちゃんと書き出されている**。
つまり問題は「SIFT 取得がそこで終わっている」ではなく、
**Sniper 側で sim.out にカウントされる ROI 区間が 1M 命令ぶん削られている** ということになる。

## 3. roi-icount.py を読む

ROI を駆動しているのは `snipersim/scripts/roi-icount.py`。
`run_sniper_simpoint_*.sh` で渡している引数は `roi-icount:0:0:20000000` (init=0, warmup=0, detailed=20M)。
中の `periodic_ins` コールバックを抜粋する。

```python
def periodic_ins(self, icount, icount_delta):
    if self.state == 'done': return
    if self.state == 'preroi': return

    if self.state == 'detailed' and icount >= self.offset + self.init_length + self.warmup_length + self.detailed_length:
        print('[ROI-ICOUNT] Icount = %d: ending ROI' % icount)
        sim.control.set_roi(False)
        self.state = 'done'

    # Process WARMUP transition before ROI transition so that
    # set_instrumentation_mode(WARMUP) breaks out of fast-forward batch mode
    # before set_roi(True) is called (required when warmup_length == 0).
    if self.state == 'init' and icount >= self.offset + self.init_length:
        print('[ROI-ICOUNT] Icount = %d: going to WARMUP' % icount)
        sim.control.set_instrumentation_mode(sim.control.WARMUP)
        self.state = 'warmup'
        if self.warmup_length == 0:
            # Defer ROI start to the next periodic callback so the mode switch
            # takes effect before transitioning to detailed simulation.
            return                  # ← ここ

    if self.state in ('init', 'warmup') and icount >= self.offset + self.init_length + self.warmup_length:
        print('[ROI-ICOUNT] Icount = %d: beginning ROI' % icount)
        sim.control.set_roi(True)
        self.state = 'detailed'
```

`roi-icount:0:0:20000000` で起動した場合の動作を icount を進めながら追うとこうなる。

1. `hook_sim_start` から `periodic_ins(0, 0)` が呼ばれる
2. `state == 'init'` かつ `icount(0) >= offset+init_length(0)` で WARMUP モードに切替、`state = 'warmup'`
3. ここで `warmup_length == 0` なので **早期 return**。同じコールバック内では `set_roi(True)` まで進まない
4. 次の `periodic_ins` は `core/hook_periodic_ins/ins_global` 命令ぶん経過してから発火する
5. `base.cfg:209` で **`ins_global = 1000000` (1M) がハードコード**されている
6. 1M 命令経過した時点で 2 度目の `periodic_ins(1000000, ...)` が呼ばれて、ようやく `set_roi(True)`
7. ROI の終了条件は `icount >= 0 + 0 + 0 + 20M = 20M` のままなので、ROI 区間は **icount = 1M 〜 20M = 19M 命令ぶん**

つまり、

- **SIFT トレース**: 20M (or 100M) 命令ぶん完全に書き出されている
- **sim.out の `Instructions`**: ROI 区間しかカウントしないので 19M (or 99M)
- 1M の欠落量は `ins_global` のハードコード値に等しいので、**インターバル長によらず一定**

ということで、+4.21% の正体は **Sniper の ROI 開始が 1M 命令ぶん遅れる仕様** にあった。
QEMU プラグインの BB 丸めや SimPoint クラスタリングの精度はまったく関係ない。

実機ログにもしっかり

```
[ROI-ICOUNT] Icount = 0: going to WARMUP
[ROI-ICOUNT] Icount = 1000000: beginning ROI
```

と出ている。WARMUP に入ってから ROI が始まるまで ちょうど 1M 命令経過している。

## 4. 早期 return を消すパッチを試す → 失敗

原因がわかったので、最も素直なパッチとして「`warmup_length == 0` のときの早期 return を消す」 を試した。
これなら同じコールバック内で WARMUP → ROI まで一気に進めるはず。

```diff
     if self.state == 'init' and icount >= self.offset + self.init_length:
       print('[ROI-ICOUNT] Icount = %d: going to WARMUP' % icount)
       sim.control.set_instrumentation_mode(sim.control.WARMUP)
       self.state = 'warmup'
-      if self.warmup_length == 0:
-        # Defer ROI start to the next periodic callback so the mode switch
-        # takes effect before transitioning to detailed simulation.
-        return

     if self.state in ('init', 'warmup') and icount >= self.offset + self.init_length + self.warmup_length:
       print('[ROI-ICOUNT] Icount = %d: beginning ROI' % icount)
       sim.control.set_roi(True)
       self.state = 'detailed'
```

実際に同じ simpoint で再シミュレーションしてみる。

```
Instructions                       |   19999985   ← 20M 復活!
Cycles                             |   19999834
IPC                                |        1.00   ← !?
```

命令数は確かに 20M 近くまで戻ったのだが、**IPC が 1.00 ぴったり、Cycles ≈ Instructions の 1:1**。
これは ROB-timer ではなく FAST_FORWARD モードで流れたときの典型的な見た目。
sim.out の他のフィールドを見ると、

- Branch predictor: `num correct = 0`、`num incorrect = 0`
- L1-D cache: `num cache accesses = 0` (`miss rate = inf%`)
- L2 cache、TLB すべてゼロ

つまり **詳細モデルが一度も動いていない**。

これは元のコメントが警告していた挙動そのもので、

> # before set_roi(True) is called (required when warmup_length == 0).

というのが効いていた。具体的には、

- `set_instrumentation_mode(WARMUP)` を呼んでも、Sniper 内部では「次の BB 処理から WARMUP 扱い」になる遅延切替
- その**直後**に同じコールバック内で `set_roi(True)` を呼ぶと、ROI 開始時点ではまだ FAST_FORWARD のまま
- FAST_FORWARD 中の命令は ROB を通らないので、20M 命令ぶんの ROI が空回りする

意図的な早期 return は「instrumentation mode の切替を確実に発効させてから ROI を有効化する」という安全策になっていた。
コメント大事。

## 5. ins_global を縮めるアプローチ

早期 return の意図を残したまま 1M ロスを減らすには、
**「次の periodic_ins コールバックまでの間隔そのもの」を縮めてしまえばよい**。
それが `core/hook_periodic_ins/ins_global` の役割。

`ins_global` は HOOK_PERIODIC_INS が発火する命令間隔を決めていて、`base.cfg` でデフォルト 1M。
これを 10K に下げれば、ROI 開始の遅延が 1M → 10K (= 0.05%) に縮む。

`snipersim/config/` を直接いじると `make build_sniper` でき consistency が崩れるので、
SPEC 用の override cfg を新たに用意した。

```
spec2006_work/sniper_configs/spec.cfg:

[core/hook_periodic_ins]
ins_global = 10000
ins_per_core = 100
```

これを `run-sniper` に `-c riscv.cfg -c spec.cfg` のように二段重ねで渡す。

副作用としては:

- HOOK_PERIODIC_INS フックが 100 倍の頻度で発火する (= Python コールバック呼出しのオーバーヘッド)
- ROB-timer モードでは 1 命令あたりの処理が重いので、フック発火頻度の増加は実時間でみると誤差レベル
- 進捗ログ系のスクリプト (`progresstrace.py` など) も解像度が上がるが、害はない

実機で同じ simpoint を再シミュレーションすると、

```
Instructions  |  19989956   ← 20M に対し -10K 命令
Cycles        |  15771986
IPC           |       1.27   ← 元の 1.25 とほぼ一致
num correct                        |    3172241   ← branch predictor 動いている
num cache accesses (L1-D)          |    3227200
```

命令数ロスは 1M → 10K (5% → 0.05%)、IPC は元と整合、cache/branch predictor も正常に出る。
ROB-timer も問題なく動作しているし、シミュレーション時間は 26s → 33s と少し伸びるだけで実用上問題ない。

ROB モードで HPI フックが本当に発火するのかは Sniper のソース (`common/core/core.cc:countInstructions`) を読めば確認できて、

```cpp
bool Core::countInstructions(IntPtr address, UInt32 count) {
    m_instructions += count;
    ...
    hookPeriodicInsCheck();   // ← FAST_FORWARD / CACHE_ONLY / DETAILED の判定より前
    return ...;
}
```

`countInstructions` は instrumentation mode の switch より上で呼ばれるので、
DETAILED (= ROB-timer) でも他のモードと同じ頻度で HPI フックが発火する。
ということで `ins_global` のチューニングは ROB モードでも有効。

## 6. 検証: +4.21% オフセットの消失

20M / 100M の両方に spec.cfg を適用して **全 12 ベンチマーク × 全 simpoint** を再シミュレーションし、
ipc_summary.csv を生成しなおして比較した。

### 1 interval あたり実測命令数

| 設定 | 修正前 | 修正後 |
|---|---:|---:|
| 20M | 18,999,944 (公称 -1,000,056) | **19,989,944 (公称 -10,056)** |
| 100M | 98,999,946 (公称 -1,000,054) | **99,989,946 (公称 -10,054)** |

両側とも欠落量が 1M → 10K に短縮した。

### 命令数オフセットの変遷

| 比較 | 平均 Δi% (subcmd 単位) |
|---|---:|
| 20M-old vs 100M-old | **+4.20%** (調査前の元の状態) |
| 20M-new vs 100M-old | -0.96% (20M 側だけ修正) |
| **20M-new vs 100M-new** | **+0.017%** (両側修正) |

両側修正後は **35 subcmd の Δi% が ±0.04% 以内** に収まり、
+4.21% の固定オフセットは完全に消失した。

### 総合値

| 指標 | 20M-old vs 100M-old | 20M-new vs 100M-new |
|---|---:|---:|
| Total instructions Δ | +4.20% | **+0.032%** |
| Total cycles Δ | +2.21% | **-0.86%** |

## 7. 真の SimPoint interval 感度が見えるようになった

オフセットが消えたので、残る Δc% は **本物の SimPoint interval 長感度** とみなせる。
前に書いた [interval 比較記事](./2026-05-10-simpoint-interval-20m-vs-100m.md) では
「Δc から命令数オフセット ~+4.2% を引いた値が真のずれ」という表現になっていたが、
今回の修正でその下駄が物理的になくなったので、観測値をそのまま読めばよい。

5% を超える Δc% が残るのは以下の subcmd:

| ベンチマーク | sub | Δc% |
|---|---:|---:|
| **429.mcf** | 1 | **+11.17%** |
| 403.gcc | 3 | -8.41% |
| **483.xalancbmk** | 1 | **-8.31%** |
| 403.gcc | 7 | -6.40% |
| 403.gcc | 8 | +6.30% |
| 464.h264ref | 2 | -5.56% |
| 464.h264ref | 3 | -5.27% |
| 403.gcc | 6 | +5.39% |
| 403.gcc | 5 | +5.09% |

429.mcf と 483.xalancbmk は元から「SimPoint interval を伸ばすと精度が落ちやすい」と言われていたベンチマークで、
今回ピュアな比較になったことで、**それらの感度が定量化できた**形になる。
逆にいえば、それ以外の大半のベンチは ±5% 以内で interval 長変更に対して頑健。

## 8. まとめ

- SimPoint interval 20M / 100M の比較で見えていた **+4.21% の固定オフセットは Sniper 側に原因があった**
- 具体的には `roi-icount.py` の `warmup_length==0` 時の早期 return + `core/hook_periodic_ins/ins_global = 1M` のハードコードによる、ROI 開始の 1M 命令遅延
- SIFT 取得や QEMU 側、SimPoint クラスタリング自体には責任はない
- 早期 return をパッチで消す素朴な修正は、`set_instrumentation_mode(WARMUP)` の発効を待たずに `set_roi(True)` を呼んでしまうため、ROB-timer が動かず IPC=1.00 で空回りする (元のコメントが警告していた通り)
- 採用解は **`ins_global = 10000` (+ `ins_per_core = 100`)** を SPEC 用 cfg にまとめて override する方法。元のスクリプトロジックはそのまま、命令ロスを 1M → 10K に短縮できる
- 20M / 100M の両側に適用すると、+4.21% は **+0.017%** まで縮み、Δc% も「本物の SimPoint interval 感度」だけが残るクリーンな比較になる
- 修正後の比較で残る外れ値 (mcf, xalancbmk) は SimPoint 自体の interval 長感度であり、warmup 量探索など別軸の検証対象になる

「SPEC 評価環境で interval を変えたときに Δi% がきれいに揃う」というのは一見すると「集計式の差かな」と片付けてしまいそうな現象だが、
ハードコードされた 1M がきっちり噛み合って出ている挙動だった。
似たような環境で SimPoint × Sniper を回している人が引っかかる可能性もあるので、メモとして残しておく。
