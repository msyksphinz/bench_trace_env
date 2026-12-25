# CI パイプラインで断続的に発生する `Error 141` を調査した (SPEC CPU2006 / SimPoint / QEMU / Sniper)

最近、SPEC CPU2006 を SimPoint で代表区間サンプリングし、QEMU + Sniper でシミュレーションする自作 CI パイプラインを整備している。ある日、CI を回してみると Phase 2 (SIFT 生成 + Sniper シミュレーション) で断続的に失敗が発生するようになった。

```
[FAILED] 400.perlbench subcmd=1 simpoint=32546
[FAILED] 400.perlbench subcmd=2 simpoint=18621
[FAILED] 400.perlbench subcmd=2 simpoint=0
[FAILED] 403.gcc subcmd=2 simpoint=3713
[FAILED] 403.gcc subcmd=2 simpoint=4332
[FAILED] 403.gcc subcmd=3 simpoint=3201
[FAILED] 445.gobmk subcmd=1 simpoint=10297
[FAILED] 445.gobmk subcmd=1 simpoint=1701
[FAILED] 445.gobmk subcmd=2 simpoint=22299
```

全 12 ベンチマーク × 複数 SimPoint のうち 9 件が失敗している。しかも同じ SimPoint が次回の実行では成功することがある。典型的な「断続的失敗」だ。

---

## パイプラインの構成

まず、どういう処理をしているか整理する。CI の Phase 2 は以下の流れで動いている。

```
ci_pipeline.sh (Phase 2)
  └─ xargs -P $NPROC  (並列度 = nproc/2、CI 機では 16 以上)
       └─ make run_sift_{benchmark}_{subcmd}_{simpoint}
            └─ run_sift_single_simpoint.sh <benchmark> <subcmd> <simpoint> <interval>
```

`run_sift_single_simpoint.sh` は以下の処理を順番に行う。

1. `specinvoke -n` でベンチマークのサブコマンド一覧を取得
2. 対象 SimPoint のウェイトをファイルから検索
3. QEMU + SIFT プラグインで命令トレースを生成
4. Sniper でサイクル精度シミュレーション
5. SQLite の結果を JSON に変換

---

## エラーコードを読む

ログをよく見ると、make のエラーメッセージがある。

```
make[1]: *** [Makefile:356: run_sift_400.perlbench_1_32546] Error 141
```

`Error 141` だ。

`141 = 128 + 13` である。Unix では、シグナルで終了したプロセスの終了コードは `128 + シグナル番号` になる。シグナル 13 は `SIGPIPE` だ。

つまり、`run_sift_single_simpoint.sh` が **SIGPIPE を受け取って死んでいる**。

---

## どこで SIGPIPE が発生しているか

スクリプトは `set -euo pipefail` で始まっている。

```bash
#!/usr/bin/env bash
set -euo pipefail
```

`pipefail` オプションを有効にすると、パイプラインの途中のコマンドが非ゼロで終了した場合、そのパイプライン全体の終了コードがそのコマンドの終了コードになる。SIGPIPE で死んだプロセスの終了コードは 141 なので、パイプライン全体が 141 を返し、`set -e` でスクリプトが即終了する。

では、どのパイプラインが問題なのか。ログでは、スクリプト冒頭の「=== Generating SIFT ... ===」の出力 (35行目) の直後に `make` のエラーが来ている。つまり **その後の行、すなわちセットアップフェーズ (35〜75行目) で失敗している**ことになる。QEMU や Sniper のシミュレーション本体にはたどり着いていない。

この範囲に含まれるパイプラインを洗い出すと、以下の4つになる。

```bash
# 候補 1 (line 43): specinvoke のサブコマンド取得
subcmds="$(cd "${run_dir}" && "${SPECINVOKE}" -n 2>&1 \
  | grep -v "^#" | grep -v "^timer" | grep -v "^$")"

# 候補 2 (line 44): N番目のサブコマンドを取り出す
cmd_raw=$(printf '%s\n' "${subcmds}" \
  | awk -v n="${subcmd}" 'NR==n {print; exit}')

# 候補 3 (line 53): simpoints ファイルを1つ取得
simpoint_files=$(ls $simpoint_file 2>/dev/null | head -1)

# 候補 4 (line 54): weights ファイルを1つ取得
weights_files=$(ls $weights_file 2>/dev/null | head -1)
```

**候補 1** の `grep -v` は入力を最後まで読み切るので SIGPIPE は発生しない。

**候補 2** の `awk 'NR==n {print; exit}'` は、N 行目を見つけた瞬間に `exit` する。awk が stdin を閉じるので、まだデータを書き込もうとしている `printf` が **SIGPIPE** を受け取る。

**候補 3・4** の `head -1` は、1行読んだ時点で終了する。`ls` がまだ書き込み中なら、やはり **SIGPIPE** が発生する。

---

## なぜ断続的なのか

ローカル環境では `$(seq 100 | head -1)` のような短いパイプラインは問題なく動く。bash はコマンド置換の内部で SIGPIPE を適切に処理するからだ。では CI 環境だけで失敗するのはなぜか。

CI は Docker コンテナ内で `xargs -P 16` (以上) の並列度で実行している。つまり 16 個以上の QEMU プロセスが同時に起動・実行されている状態だ。この高負荷状態では、

- カーネルの pipe バッファの確保が遅延する
- `fork()` や `exec()` がリソース競合で遅くなる
- SIGPIPE の配送タイミングが変化する

といった条件が重なり、通常は bash が抑制するはずの SIGPIPE が `pipefail` を通じてスクリプトに伝播してしまう。失敗が断続的な (同じ SimPoint が次回は成功する) のもこのタイミング依存性で説明できる。

---

## 修正方針

**パイプの書き込み側が SIGPIPE を受け取らないよう、読み取り側が入力を最後まで消費するようにする。**

`awk 'NR==n {print; exit}'` のように途中で処理を打ち切るのではなく、全行を読み切ってから結果を返す書き方に変える。

**修正前:**
```bash
cmd_raw=$(printf '%s\n' "${subcmds}" | awk -v n="${subcmd}" 'NR==n {print; exit}')
```

**修正後:**
```bash
cmd_raw=$(printf '%s\n' "${subcmds}" | awk -v n="${subcmd}" 'NR==n{r=$0} END{print r}')
```

`END` ブロックで出力することで awk は入力を EOF まで読み切る。`printf` に SIGPIPE が届くことはない。

同様に `head -1` も `awk` に置き換える。

**修正前:**
```bash
simpoint_files=$(ls $simpoint_file 2>/dev/null | head -1)
weights_files=$(ls $weights_file  2>/dev/null | head -1)
```

**修正後:**
```bash
simpoint_files=$(ls $simpoint_file 2>/dev/null | awk 'NR==1{r=$0} END{print r}')
weights_files=$(ls $weights_file  2>/dev/null | awk 'NR==1{r=$0} END{print r}')
```

同じパターンが `ci_pipeline.sh` 側にもあったので、そちらも同時に修正した。

---

## まとめ

| 項目 | 内容 |
|------|------|
| 症状 | CI Phase 2 で断続的に `make: Error 141` |
| 原因 | `set -o pipefail` 環境下で、早期終了するパイプラインが高負荷時に SIGPIPE (141) を伝播させる |
| 問題箇所 | `awk 'NR==n{print;exit}'`、`head -1` などの「途中終了」パターン |
| 修正 | 入力を最後まで読み切る `awk 'NR==n{r=$0} END{print r}'` に置換 |

`set -euo pipefail` は便利だが、`head -1` や `awk` の `exit` 命令のような**早期終了する読み取り側コマンド**との組み合わせには注意が必要だ。特に並列度の高い環境では、ローカルでは再現しないタイミング依存の SIGPIPE が CI で初めて顕在化するケースがある。`grep | head`、`sort | head`、`find | head` など似たパターンはコードベース全体で見直しておくと良いと思う。
