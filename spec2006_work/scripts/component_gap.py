#!/usr/bin/env python3
"""
SimPoint 推定(代表点の重み付き和)と full run を、Sniper の CPI スタック成分ごとに突き合わせる。
どのコンポーネント(base / dram / l1d / branch / rs_full ...)が何サイクルずれているかを出す。

  est[comp]  = Σ_c size_c × rep_cycles[comp]_c
  full[comp] = full run の同成分
  寄与        = (est[comp] - full[comp]) / full_total_cycles

寄与を全成分で足すと全体の gap になる。命令数を揃えた版(cover 補正)も併記する。

Usage: component_gap.py <bench> [<bench> ...]
"""
import sys, os
sys.path.insert(0, "/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work/snipersim/tools")
import cpistack_data

ROOT = "/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work"

def stack(d):
    """resultsdir の CPI スタックを {成分: サイクル} で返す"""
    cd = cpistack_data.CpiData(resultsdir=d)
    return dict(cd.data[0]), cd.instrs[0]

for bench in sys.argv[1:]:
    tb = f"{ROOT}/train_bridge/{bench}"
    labs = [int(float(x.split()[0])) for x in open(f"{tb}/wb/w0.lb") if x.strip()]
    rep = {}
    for ln in open(f"{tb}/wb/w0.sp"):
        a = ln.split()
        if len(a) >= 2: rep[int(a[1])] = int(a[0])
    size = {}
    for c in labs: size[c] = size.get(c, 0) + 1

    full, full_instr = stack(f"{tb}/fullrun")
    full_tot = sum(full.values())
    est = {}
    for c, iv in rep.items():
        s, _ = stack(f"{tb}/reps/simpoint_{iv}")
        for k, v in s.items():
            est[k] = est.get(k, 0.0) + size.get(c, 0) * v
    est_tot = sum(est.values())
    cover = len(labs) * 1e8 / full_instr

    print(f"\n===== {bench}")
    print(f"  full: {full_tot/1e9:.3f}G cyc / {full_instr/1e9:.3f}G instr, "
          f"est: {est_tot/1e9:.3f}G cyc, cover={cover:.4f}")
    print(f"  gap = {(est_tot-full_tot)/full_tot*100:+.2f}%  "
          f"gap_norm = {(est_tot/cover-full_tot)/full_tot*100:+.2f}%")
    print(f"  {'成分':<16}{'full(Gcyc)':>12}{'est(Gcyc)':>12}{'差(Gcyc)':>12}{'寄与':>9}{'成分内%':>9}")
    keys = sorted(set(list(full.keys()) + list(est.keys())),
                  key=lambda k: -abs(est.get(k, 0) - full.get(k, 0)))
    for k in keys:
        f_, e_ = full.get(k, 0.0), est.get(k, 0.0)
        if abs(f_) < 1e6 and abs(e_) < 1e6: continue
        contrib = (e_ - f_) / full_tot * 100
        within = (e_ - f_) / f_ * 100 if f_ else float("nan")
        print(f"  {k:<16}{f_/1e9:12.3f}{e_/1e9:12.3f}{(e_-f_)/1e9:12.3f}{contrib:+8.2f}%{within:+8.1f}%")
