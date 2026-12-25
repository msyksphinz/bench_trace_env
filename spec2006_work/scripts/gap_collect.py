#!/usr/bin/env python3
"""
これまで測った全セル(SPEC + GAP 各入力)を 1 つの表に集約する。
指標: 命令数 / L2-MPKI / CV(区間ごとの L2 ミスのばらつき) / K / bias_cv / abs_err / gap / gap_norm

  bias_cv = Σ_c size_c*L2[rep_c] / Σ_{clustered} L2[i]   (総和の比、相殺あり)
  abs_err = Σ_c |size_c*L2[rep_c] − Σ_{i∈c}L2[i]| / ΣL2  (クラスタ単位の誤差、相殺なし)
  gap_norm = 命令数を揃えた gap (推定側 = クラスタ区間数 × 100M 命令)

Usage: gap_collect.py [--md]
"""
import os, re, sys, statistics as st

ROOT = "/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work"

GROUPS = [
    ("SPEC CINT2006 (train)", [
        ("400.perlbench", "perlbench"), ("401.bzip2", "bzip2"), ("429.mcf", "mcf"),
        ("445.gobmk", "gobmk"), ("456.hmmer", "hmmer"), ("462.libquantum", "libquantum"),
        ("464.h264ref", "h264ref"), ("471.omnetpp", "omnetpp"), ("473.astar", "astar"),
        ("483.xalancbmk", "xalancbmk")]),
    ("GAP kron scale20 (合成・一様)", [
        ("gapbfs", "bfs"), ("gapcc", "cc"), ("gapbc", "bc"),
        ("gapsssp", "sssp"), ("gappr", "pr"), ("gaptc", "tc (scale18)")]),
    ("GAP urand scale20 (合成・一様ランダム)", [
        ("gapurbfs", "bfs"), ("gapurcc", "cc"), ("gapurbc", "bc"),
        ("gapursssp", "sssp"), ("gapurpr", "pr"), ("gapurtc", "tc (scale18)")]),
    ("GAP road FLA (実・フロリダ道路網, 2.69M 辺)", [
        ("gaproadbfs", "bfs"), ("gaproadcc", "cc"), ("gaproadbc", "bc"),
        ("gaproadsssp", "sssp"), ("gaproadpr", "pr"), ("gaproadtc", "tc")]),
    ("GAP road USA (公式・全米道路網, 57.7M 辺)", [
        ("gapusabfs", "bfs"), ("gapusacc", "cc"), ("gapusabc", "bc"),
        ("gapusasssp", "sssp"), ("gapusapr", "pr"), ("gapusatc", "tc")]),
    ("GAP twitter (公式, 1.468B 辺)", [
        ("gaptwbfs", "bfs"), ("gaptwcc", "cc")]),
    ("GAP web sk-2005 (公式, 1.949B 辺)", [
        ("gapwebbfs", "bfs"), ("gapwebcc", "cc")]),
]

def stat_of(p, key):
    if not os.path.exists(p): return None
    for ln in open(p, errors="ignore"):
        m = re.match(r"\s*%s\s*\|\s*(\d+)" % key, ln)
        if m: return int(m.group(1))
    return None

def collect(bench):
    tb = f"{ROOT}/train_bridge/{bench}"
    row = {"bench": bench}
    cvf = f"{tb}/cachevec_train.csv"
    if not os.path.exists(cvf): return None
    l2 = {}
    with open(cvf) as f:
        next(f)
        for ln in f:
            p = ln.split(",")
            l2[int(p[0])] = float(p[6])
    sp, lb = f"{tb}/wb/w0.sp", f"{tb}/wb/w0.lb"
    if not (os.path.exists(sp) and os.path.exists(lb)):
        row["state"] = "func のみ"; return row
    labs = [int(float(x.split()[0])) for x in open(lb) if x.strip()]
    rep = {}
    for ln in open(sp):
        a = ln.split()
        if len(a) >= 2: rep[int(a[1])] = int(a[0])
    N = len(labs)
    vals = [l2[i] for i in range(N) if i in l2]
    tot = sum(vals)
    size, true_c = {}, {}
    for i, c in enumerate(labs):
        size[c] = size.get(c, 0) + 1
        true_c[c] = true_c.get(c, 0.0) + l2.get(i, 0.0)
    est_l2 = sum(size.get(c, 0) * l2.get(rep[c], 0.0) for c in rep)
    abs_err = sum(abs(size.get(c, 0)*l2.get(rep[c], 0.0) - true_c.get(c, 0.0)) for c in rep)
    row.update(N=N, K=len(rep),
               cv=st.stdev(vals)/(tot/N) if N > 1 and tot else float("nan"),
               bias=est_l2/tot if tot else float("nan"),
               abserr=abs_err/tot if tot else float("nan"))
    fi = stat_of(f"{tb}/fullrun/sim.out", "Instructions")
    fc = stat_of(f"{tb}/fullrun/sim.out", "Cycles")
    row["mpki"] = tot/(N*1e5)
    if fi:
        row["instr"] = fi; row["ipc"] = fi/fc
        est = 0; missing = 0
        for c, iv in rep.items():
            rc = stat_of(f"{tb}/reps/simpoint_{iv}/sim.out", "Cycles")
            if rc is None: missing += 1
            else: est += size.get(c, 0)*rc
        if not missing:
            cover = N*1e8/fi
            row["gap"] = (est-fc)/fc*100
            row["gapn"] = (est/cover-fc)/fc*100
        else:
            row["state"] = f"reps {missing} 本欠"
    else:
        row["state"] = "full run 未"
    return row

md = "--md" in sys.argv
out = []
hdr = f"{'bench':14} {'N':>4} {'instr':>8} {'MPKI':>7} {'CV':>5} {'K':>3} {'bias_cv':>8} {'abs_err':>8} {'gap':>8} {'gap_norm':>9}"
for title, benches in GROUPS:
    out.append("")
    out.append(f"### {title}" if md else f"== {title}")
    if md:
        out.append("| bench | 区間 | 命令数 | L2-MPKI | CV | K | bias_cv | abs_err | gap | gap_norm |")
        out.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    else:
        out.append(hdr)
    for b, label in benches:
        r = collect(b)
        if r is None:
            out.append(f"| {label} | 未測定 |" if md else f"{label:14} 未測定"); continue
        if "gap" not in r:
            note = r.get("state", "?")
            if md:
                out.append(f"| {label} | {r.get('N','-')} | - | {r.get('mpki',float('nan')):.1f} | "
                           f"{r.get('cv',float('nan')):.2f} | {r.get('K','-')} | {r.get('bias',float('nan')):.3f} | "
                           f"{r.get('abserr',float('nan')):.3f} | {note} | |")
            else:
                out.append(f"{label:14} {r.get('N','-'):>4} {'-':>8} {r.get('mpki',0):7.1f} "
                           f"{r.get('cv',0):5.2f} {r.get('K','-'):>3} {r.get('bias',0):8.3f} "
                           f"{r.get('abserr',0):8.3f} {note:>8}")
            continue
        if md:
            out.append(f"| {label} | {r['N']} | {r['instr']/1e9:.2f}B | {r['mpki']:.1f} | {r['cv']:.2f} | "
                       f"{r['K']} | {r['bias']:.3f} | {r['abserr']:.3f} | {r['gap']:+.2f}% | {r['gapn']:+.2f}% |")
        else:
            out.append(f"{label:14} {r['N']:4d} {r['instr']/1e9:7.2f}B {r['mpki']:7.1f} {r['cv']:5.2f} "
                       f"{r['K']:3d} {r['bias']:8.3f} {r['abserr']:8.3f} {r['gap']:+7.2f}% {r['gapn']:+8.2f}%")
print("\n".join(out))
