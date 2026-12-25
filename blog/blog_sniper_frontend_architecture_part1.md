# Sniper シミュレータのフロントエンド構造を調査した (前編) — Pin による x86 直接実行と RISC-V の経路

最近、SPEC CPU2006 の SimPoint サンプリングを Sniper で回している。RISC-V バイナリのシミュレーションでは QEMU で SIFT トレースファイルを生成し、それを Sniper に食わせる構成を使っているのだが、ふと「x86 はトレースファイルなしで ELF を直接シミュレーションできるんじゃないか？」という疑問が生まれた。調べてみたら、Sniper の内部構造がかなりよくできていたので記録しておく。後編では SIFT フォーマットの内部構造とシミュレーションコアへの接続を扱う。

---

## Sniper のフロントエンドは複数ある

Sniper のソースツリーを見ると `frontend/` 以下に次の3つが存在している。

```
frontend/
├── pin-frontend/      # Intel PIN ベース (x86 ELF 直接実行)
├── qemu-frontend/     # QEMU プラグイン (RISC-V / ARM / x86)
└── dr-frontend/       # DynamoRIO ベース
```

また `common/trace_frontend/` に、SIFT トレースファイルを読み込む「トレースフロントエンド」が存在する。

つまり Sniper には大きく分けて2系統の命令供給経路がある。

| 経路 | 方式 | 対象 ISA |
|------|------|---------|
| **動的バイナリ計装** | Pin / QEMU / DynamoRIO | x86 (Pin/QEMU)、RISC-V / ARM (QEMU) |
| **SIFT トレース再生** | `trace_frontend` | ISA 非依存 (トレース生成時のアーキテクチャを問わない) |

今回の RISC-V シミュレーションでは「QEMU フロントエンドで SIFT トレースを生成 → Sniper のトレースフロントエンドで再生」という2段構成になっている。

---

## x86 直接実行: Pin フロントエンドの仕組み

`frontend/pin-frontend/pin_frontend.cc` が x86 ELF を直接実行しながらシミュレーションする部分だ。Intel PIN は動的バイナリ計装 (DBI) フレームワークで、プログラムを実行しながら任意のコールバックを各命令・基本ブロックに挿入できる。

初期化は以下のようになっている。

```cpp
// pin_frontend.cc:111
this->parsing_error = PIN_Init(argc, const_cast<char**>(argv));
PIN_InitSymbols();
```

Pin で対象プログラムを起動すると、各 Trace (基本ブロックの集まり) に対してコールバックが走り、命令アドレス・メモリアクセスアドレスなどがシミュレーションコアに渡される。メモリアドレスの取得は `IARG_MEMORYOP_EA` という Pin API を使う。

この方式の特徴は **「実行しながらシミュレーションする」** 点にある。プログラムを実際に動かすので、システムコールも本物が呼ばれる。その分、高速なフルスピード実行 (fast-forward) とサイクル精度シミュレーション (detailed) の切り替えが自然に行える。

### run-sniper が Pin を起動する流れ

`run-sniper` (Python3, 964行) を見ると、非スタンドアロンモードでは次のように Pin を起動している。

```python
# run-sniper:759-765
pintool = 'pin_sim'
cmd = '%(pin_home)s/intel64/bin/pinbin %(pinoptions)s \
    -t %(sim_root)s/lib/%(pintool)s' \
    + optcmd + ' -- ' + ' '.join(cmdline)
```

`pin_sim` が Sniper の Pin ツール本体で、`lib/` 以下にコンパイル済みの共有ライブラリとして置かれている。Pin が `cmdline` (対象の ELF) を起動し、計装された命令ストリームが Sniper のシミュレーションコアに直接流れ込む。

---

## RISC-V の場合: なぜトレースファイルが必要なのか

Pin は x86 バイナリ専用のフレームワークだ。RISC-V バイナリを Linux/x86 ホスト上で直接 Pin に食わせることはできない。

RISC-V の場合は以下の経路を使う。

```
RISC-V ELF バイナリ
    │
    ▼
QEMU (ユーザランドエミュレーション)
    │  QEMU プラグイン API 経由で命令をキャプチャ
    ▼
QEMU フロントエンドプラグイン (qemu_frontend.cc)
    │  SIFT フォーマットでトレースを書き出し
    ▼
.sift ファイル (ディスクまたは FIFO)
    │
    ▼
Sniper トレースフロントエンド (trace_thread.cc)
    │  Sift::Reader でトレースを読み込む
    ▼
シミュレーションコア (core.h / performance_model/)
```

`frontend/qemu-frontend/qemu_frontend.cc` は QEMU のプラグイン API を使い、Translate Block (TB) ごとに命令をデコードして SIFT フォーマットで書き出す。

```cpp
// qemu_frontend.cc:30-40
std::unique_ptr<dl::DecodedInst> decode(const void* data, size_t size, uint64_t addr)
{
   std::unique_ptr<dl::DecodedInst> decoded(
      m_decoder_factory.CreateInstruction(
         m_decoder.get(), static_cast<const uint8_t*>(data), size, addr));
   m_decoder->decode(decoded.get());
   return decoded;
}
```

RISC-V 命令のデコードは `decoder_lib/riscv_decoder.h` が担当しており、x86 の `x86_decoder.h` と同じ抽象インタフェース (`dl_arch`, `dl_isa`) で統一されている。

```cpp
// decoder.h:10-45
typedef enum dl_arch {
  DL_ARCH_INTEL,
  DL_ARCH_RISCV,
  DL_ARCH_ARMv7,
  DL_ARCH_ARMv8
} dl_arch;
```

この抽象化によって、フロントエンド (QEMU) がどの ISA の命令をデコードしても、Sniper のシミュレーションコア側には統一されたインタフェースで命令情報が渡される。

---

## x86 と RISC-V の経路の比較 (前編まとめ)

| | x86 (Pin 方式) | RISC-V (SIFT 方式) |
|--|---------------|-------------------|
| **命令供給** | Pin が ELF を動的計装して直接供給 | QEMU がエミュレーションしながら SIFT を生成 |
| **ホスト要件** | x86 ホスト上で x86 バイナリを直接実行 | x86 ホスト上で RISC-V をクロスエミュレーション |
| **トレースファイル** | 不要（動的計装でリアルタイム供給） | 必要（.sift ファイルを介してデカップリング） |
| **システムコール** | Pin がインターセプトして本物の syscall を呼ぶ | SIFT のレコードで伝達（後編で詳述） |

後編では SIFT フォーマットの詳細な構造、Sniper 側の `Sift::Reader`、シミュレーションコアへの接続、FIFO を使ったリアルタイムパイプについて掘り下げる。
