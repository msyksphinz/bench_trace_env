# Sniper シミュレータのフロントエンド構造を調査した (後編) — SIFT フォーマットとシミュレーションコア

前編では Sniper のフロントエンドが Pin / QEMU / DynamoRIO の3種類あること、x86 は Pin で ELF を直接実行できるのに対して RISC-V は QEMU 経由で SIFT トレースファイルを生成する必要があること、を整理した。後編では SIFT フォーマットの内部構造と、Sniper がそれをどうシミュレーションコアに繋いでいるかを掘り下げる。

---

## SIFT フォーマットの構造

SIFT は Sniper 独自のバイナリ命令トレースフォーマットだ。`sift/sift_format.h` を見ると構造がわかる。

```cpp
// sift_format.h:24-45
const uint32_t MagicNumber = 0x54464953;  // "SIFT" (リトルエンディアン)
const uint64_t PAGE_SIZE_SIFT = 4096;
const uint32_t ICACHE_SIZE   = 0x1000;

typedef struct {
   uint32_t magic;    // 0x54464953
   uint32_t size;
   uint64_t options;
   uint8_t  reserved[];
} __attribute__ ((__packed__)) Header;
```

各レコードは「命令レコード」と「その他レコード」の2種類に分かれている。命令レコードには命令サイズ・メモリアクセス数・分岐情報がビットフィールドで詰め込まれており、非常にコンパクトな設計になっている。

```cpp
typedef union {
   struct {
      uint8_t  size:4;           // 命令バイト数
      uint8_t  num_addresses:2;  // メモリアクセス数 (0〜3)
      uint8_t  is_branch:1;      // 分岐命令か
      uint8_t  taken:1;          // 分岐成立か
      uint64_t addresses[];      // メモリアクセスアドレス (可変長)
   } __attribute__ ((__packed__)) Instruction;
   ...
} Record;
```

### その他レコード: ISA セマンティクスを伝える

「その他レコード」にはシステムコール、スレッド生成、VA→PA マッピングなど、命令ストリームだけでは表現できないアーキテクチャのセマンティクスが含まれている。

```cpp
typedef enum {
   RecOtherIcache,           // 命令バイト列のキャッシュ (デコード用)
   RecOtherOutput,           // stdout/stderr の出力
   RecOtherSyscallRequest,   // システムコール要求
   RecOtherSyscallResponse,  // システムコール応答
   RecOtherNewThread,        // スレッド生成
   RecOtherMemoryRequest,    // メモリリクエスト
   RecOtherLogical2Physical, // VA→PA マッピング
   RecOtherMagicInstruction, // ROI マーカーなど
   RecOtherEmu,              // エミュレーション要求
   RecOtherEnd = 0xff        // トレース終了
} RecOtherType;
```

x86 の Pin 方式では、システムコールは Pin がインターセプトして本物の Linux syscall を呼ぶ。一方 RISC-V の SIFT 方式では、`RecOtherSyscallRequest` / `RecOtherSyscallResponse` のペアで syscall の引数と戻り値をトレースに記録しておき、Sniper 側でそれを再生する。このレコード構造のおかげで、**SIFT を生成したアーキテクチャ（RISC-V でも ARM でも）と Sniper が動くホスト（x86）は完全に分離**されている。

---

## Sift::Reader — コールバック駆動のトレース読み込み

Sniper 側で SIFT を読み込むのは `Sift::Reader` クラス (`sift/sift_reader.h`) だ。

```cpp
// sift_reader.h:41-60
class Reader
{
   private:
      vistream *input;
      std::unordered_map<uint64_t, const uint8_t*>           icache;  // 命令バイト列キャッシュ
      std::unordered_map<uint64_t, const StaticInstruction*> scache;  // 静的命令情報キャッシュ
      std::unordered_map<uint64_t, uint64_t>                 vcache;  // VA→PA 変換テーブル

      HandleInstructionCountFunc handleInstructionCountFunc;
      HandleCacheOnlyFunc        handleCacheOnlyFunc;
      HandleSyscallFunc          handleSyscallFunc;
      HandleNewThreadFunc        handleNewThreadFunc;
      HandleEmuFunc              handleEmuFunc;

   public:
      bool Read(Instruction&);
};
```

コールバック駆動の設計になっていて、レコードの種類に応じて適切なハンドラが呼ばれる。命令バイト列はキャッシュ (`icache`) に保持するので、同じアドレスの命令が繰り返し登場しても `RecOtherIcache` レコードは初回のみ送ればよい。これがトレースファイルのサイズ削減に効いている。

---

## TraceThread — SIFT からシミュレーションコアへ

`common/trace_frontend/trace_thread.cc` が `Sift::Reader` を使い、読み込んだ命令をシミュレーションコアに渡す部分だ。

```cpp
// trace_thread.cc:419-437
Sift::Mode TraceThread::handleInstructionCountFunc(uint32_t icount)
{
   Core *core = m_thread->getCore();

   // 命令数をコアに報告（IPC 計算の基礎）
   core->countInstructions(0, icount);

   // 現在のシミュレーションモードに応じて次のモードを決定
   switch(Sim()->getInstrumentationMode())
   {
      case InstMode::FAST_FORWARD:  return Sift::ModeIcount;   // 命令カウントのみ
      case InstMode::CACHE_ONLY:    return Sift::ModeMemory;   // キャッシュシミュレーション
      case InstMode::DETAILED:      return Sift::ModeDetailed; // サイクル精度シミュレーション
   }
}
```

`FAST_FORWARD` → `CACHE_ONLY` → `DETAILED` という3段階のモード切り替えが、SimPoint のウォームアップ区間 (20%) と詳細シミュレーション区間 (80%) に対応している。`ModeIcount` を返すと SIFT 生成側は命令カウントのみ送り、`ModeDetailed` を返すとメモリアクセス情報も含めた詳細なレコードを送るようになる。フロントエンドとバックエンドがプロトコル上で動的にモードを切り替えられる設計だ。

---

## シミュレーションコアへの接続

最終的に命令が流れ込むのは `Core` クラス (`common/core/core.h`) だ。

```cpp
// core.h:32-98
class Core
{
   public:
      bool countInstructions(IntPtr address, UInt32 count);
      MemoryResult accessMemory(lock_signal_t lock_signal, mem_op_t mem_op_type,
                                IntPtr d_addr, char* data_buffer, UInt32 data_size,
                                MemModeled modeled = MEM_MODELED_NONE,
                                IntPtr eip = 0);
      bool accessBranchPredictor(IntPtr eip, bool taken, bool indirect, IntPtr target);

   private:
      UInt64 m_instructions;
      PerformanceModel *m_performance_model;
};
```

`PerformanceModel` は `rob` (Reorder Buffer モデル)、`oneipc`、`interval` などの実装を持ち、設定ファイルで切り替える。今回の RISC-V シミュレーション向け `config/riscv.cfg` では ROB モデルを使っている。

```ini
[general]
arch = riscv

[perf_model/core]
type = rob
frequency = 2           # 2 GHz
commit_width = 128
outstanding_loads = 48
outstanding_stores = 32
```

Pin 方式・SIFT 方式のどちらのフロントエンドを使っても、最終的に `core->countInstructions()` / `core->accessMemory()` / `core->accessBranchPredictor()` という同じ API が叩かれる。フロントエンドの差異はシミュレーションコアに一切露出しない。

---

## FIFO を使ったリアルタイムパイプ

`run-sniper` を見ると、スタンドアロンモード (SIFT 経由) でも FIFO (名前付きパイプ) を作成している。

```python
# run-sniper:633-638
for r in range(tracegen['num_apps']):
   for f in ('', '_response'):
      filename = '%s%s.app%d.th%d.sift' % (traceprefix, f, r, 0)
      os.mkfifo(filename)
```

QEMU フロントエンドと Sniper をパイプで繋ぐことで、ディスクに `.sift` ファイルを書き出さずにリアルタイムでシミュレーションを流すことも本来はできる設計だ。ただし今回の SimPoint 運用では、各 SimPoint を独立して並列実行したいので、一度ディスクに `.sift` ファイルを書き出す2段階方式にしている。SimPoint の simpoint 数 × ベンチマーク数の並列度でジョブを投げるには、トレース生成とシミュレーションを分離する必要があるためだ。

---

## まとめ

| | x86 (Pin 方式) | RISC-V (SIFT 方式) |
|--|---------------|-------------------|
| **命令供給** | Pin が ELF を動的計装して直接供給 | QEMU がエミュレーションしながら SIFT を生成 |
| **ホスト要件** | x86 ホスト上で x86 バイナリを直接実行 | x86 ホスト上で RISC-V をクロスエミュレーション |
| **トレースファイル** | 不要（動的計装でリアルタイム供給） | 必要（.sift ファイルを介してデカップリング） |
| **システムコール** | Pin がインターセプトして本物の syscall を呼ぶ | SIFT の `RecOtherSyscall*` レコードで伝達 |
| **SimPoint 対応** | fast-forward/detailed の切り替えが動的 | SIFT 生成時に fast-forward 区間をスキップ済み |
| **シミュレーションコア** | `Core::countInstructions()` / `accessMemory()` | 同じ API（フロントエンド非依存） |

Pin が使えない ISA では、エミュレータ (QEMU) を挟んで SIFT トレースを生成し、それを Sniper に食わせる2段構成が必要になる。SIFT フォーマットが ISA 非依存に設計されているのは、まさにこのマルチアーキテクチャ対応を見越したものだ。フロントエンドを差し替えるだけで、シミュレーションコア側は変更なしに RISC-V も ARM も扱えるのは、なかなかうまい設計だと思う。
