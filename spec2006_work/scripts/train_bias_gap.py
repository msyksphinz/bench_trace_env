#!/usr/bin/env python3
"""
Compute bias_cv and (if reps + full_run present) the SimPoint gap for one
train-bridge benchmark, for both w0 (BBV-only) and w03 (BBV+L2) clusterings.

  bias_cv(w) = sum_c size_c * L2[rep_c] / sum_{i in clustered} L2[i]
             ( >1 = reps over-represent L2 misses, <1 = under-represent )
  est_cycles(w) = sum_c size_c * rep_cycles_c      (each interval = 100M instr)
  gap(w) = (est_cycles - full_cycles) / full_cycles
  gap_norm(w) = (est_cycles/cover - full_cycles) / full_cycles

分母をクラスタ済み区間に揃える理由: cachevec は BBV より区間を 1 つ多く出す
(最後の端数区間)。クラスタリングは BBV 側の区間数で行われるので、分子(代表点の
重み付き和)に入らない端数区間を分母だけに入れると bias_cv が過小に出る。区間数の
少ない GAP では 0.985 -> 1.032 のように無視できない差になる。

cover を割る理由: 推定側は「クラスタ区間数 x 100M 命令」に対応するのに対し、
full run は実際の総命令数である。区間数の少ないベンチマークでは両者が 1〜2% ずれる。
gap_norm は命令数を揃えた上での比較(平均 CPI どうしの比較と等価)。

Usage: train_bias_gap.py <bench>
"""
import sys, os, glob, re

ROOT = "/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work"

def read_l2(path):
    l2 = {}
    with open(path) as f:
        next(f)
        for ln in f:
            p = ln.split(",")
            l2[int(p[0])] = float(p[6])
    return l2

def read_labels(path):
    labs = []
    for ln in open(path):
        ln = ln.strip()
        if ln:
            labs.append(int(float(ln.split()[0])))
    return labs

def read_sp(path):
    rep = {}
    for ln in open(path):
        a = ln.split()
        if len(a) >= 2:
            rep[int(a[1])] = int(a[0])   # cluster_id -> rep interval
    return rep

def stat_of(simout, key="Cycles"):
    if not os.path.exists(simout):
        return None
    for ln in open(simout, errors="ignore"):
        m = re.match(r"\s*%s\s*\|\s*(\d+)" % key, ln)
        if m:
            return int(m.group(1))
    return None

def cycles_of(simout):
    return stat_of(simout, "Cycles")

def main():
    bench = sys.argv[1]
    tb = f"{ROOT}/train_bridge/{bench}"
    l2 = read_l2(f"{tb}/cachevec_train.csv")
    full_cyc = cycles_of(f"{tb}/fullrun/sim.out")
    full_instr = stat_of(f"{tb}/fullrun/sim.out", "Instructions")
    print(f"== {bench} ==  full_cycles={full_cyc}  full_instr={full_instr}  N_cv={len(l2)}")
    for tag in ("w0", "w03"):
        sp = f"{tb}/wb/{tag}.sp"; lb = f"{tb}/wb/{tag}.lb"
        if not (os.path.exists(sp) and os.path.exists(lb)):
            print(f"  {tag}: missing sp/lb"); continue
        rep = read_sp(sp); labs = read_labels(lb)
        size = {c: labs.count(c) for c in set(labs)}
        K = len(rep)
        # bias_cv: 分母はクラスタ済み区間(= ラベル数)だけに揃える
        n_clustered = len(labs)
        total_l2 = sum(l2[i] for i in range(n_clustered) if i in l2)
        bias_num = sum(size.get(c, 0) * l2.get(rep[c], 0.0) for c in rep)
        bias = bias_num / total_l2 if total_l2 else float("nan")
        # cover = 推定側が対応する命令数 / full run の実命令数
        cover = (n_clustered * 1e8 / full_instr) if full_instr else None
        # gap (needs rep sim.outs + full)
        est = 0; missing = []
        for c, iv in rep.items():
            rc = cycles_of(f"{tb}/reps/simpoint_{iv}/sim.out")
            if rc is None:
                missing.append(iv)
            else:
                est += size.get(c, 0) * rc
        gap = ((est - full_cyc) / full_cyc) if (full_cyc and not missing) else None
        if gap is not None:
            gapn = (est / cover - full_cyc) / full_cyc
            gaps = f"gap={gap*100:+.2f}% gap_norm={gapn*100:+.2f}% cover={cover:.4f}"
        else:
            gaps = f"gap=pending(reps missing {len(missing)})" if full_cyc else "gap=pending(no full)"
        print(f"  {tag}: K={K} bias_cv={bias:.3f} est_cyc={est if not missing else '-'} {gaps}")

if __name__ == "__main__":
    main()
