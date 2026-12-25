# bench_trace_env

RISC-V 向け SPEC CPU / GAP ベンチマークを QEMU 9.2.4 (SIFT フロントエンド) と Sniper で
シミュレーションし、SimPoint による推定と full run の差を調べた環境。
**2026-12-25 に開発を終了した。** 測定ログとトレースは残しておらず、再現には再測定が必要。

## 結果

- [GAP 6 カーネル × 5 入力 + SPEC CINT2006 の全測定表](spec2006_work/gap_work/gap_matrix.md)
- [レポート](spec2006_work/REPORT_simpoint_vs_fullrun.md) / [進捗まとめ](spec2006_work/CONFLUENCE_progress.md)(GAP 5 入力の測定より前の内容)
- [spec2006_work/blog/](spec2006_work/blog/): 検証記録の下書き
- [blog/](blog/): 環境構築・Sniper フロントエンド・ダッシュボードの記事下書き
- [spec2006_work/docs/](spec2006_work/docs/): 設計メモ
- [spec2006_work/result_summaries/](spec2006_work/result_summaries/): SPEC の IPC 集計

## 再現に必要なもの

- SPEC CPU2006 v1.1 の ISO (`SPECCPU_2006_v1.1.iso` をルートに置く。リポジトリには含まない)
- Sniper: https://github.com/msyksphinz/snipersim の `msyksphinz/riscv` ブランチ (`33ec58d` 以降)。
  圧縮命令などのメモリアドレスが SIFT から欠落する問題の修正を含む。
- cachevec プラグイン: QEMU 9.2.4 のソースに次を適用してからビルドする。
  `patch -p1 < patches/qemu-9.2.4-cachevec-plugin.patch`
- GAP: https://github.com/sbeamer/gapbs (`2972aeb`、serial ビルド)

## 注意

- 検証は 100M 命令区間で行った。`simpoint_config.mk` の既定値は 20M なので
  `SIMPOINT_INTERVAL=100000000` を指定する。
- `spec2006_work/scripts/` の解析・測定スクリプトには作業時の絶対パスが残っている。
  別の環境では `ROOT` などを書き換える。
