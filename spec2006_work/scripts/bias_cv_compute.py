#!/usr/bin/env python3
"""
Compute bias_cv per (benchmark, subcmd) for w0 (BBV only) and w0.3 (BBV+L2),
from the SimPoint outputs in work_bias/ and the cachevec L2 CSVs.
  bias_cv = sum_c(size_c * l2[rep_c]) / sum_i l2[i]   (1.0 = reps represent L2 fully)
Prints per-subcmd and per-benchmark (interval-count-weighted) means.
"""
import os, glob
from collections import Counter

ROOT = "/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work"
WB = f"{ROOT}/work_bias"
CV = f"{ROOT}/cachevec_results"
BENCH = ["400.perlbench","401.bzip2","403.gcc","429.mcf","445.gobmk","456.hmmer",
         "458.sjeng","462.libquantum","464.h264ref","471.omnetpp","473.astar","483.xalancbmk"]

def l2arr(bench, sub, n):
    a=[0.0]*n
    p=f"{CV}/{bench}/subcmd_{sub}.csv"
    if not os.path.exists(p): return None
    with open(p) as f:
        next(f)
        for ln in f:
            q=ln.split(",")
            if len(q)>=7:
                i=int(q[0])
                if i<n: a[i]=float(q[6])
    return a

def bias(bench, sub, w):
    base=f"{WB}/{bench}/bbv_{sub}_w{w}"
    sp=f"{base}.sp"; lb=f"{base}.lb"
    if not (os.path.exists(sp) and os.path.exists(lb)): return None
    rep={int(l.split()[1]):int(l.split()[0]) for l in open(sp) if len(l.split())>=2}
    lab=[int(l.split()[0]) for l in open(lb) if l.strip()]
    n=len(lab); l2=l2arr(bench,sub,n)
    if not l2: return None
    size=Counter(lab); true=sum(l2)
    if true<=0: return None
    ext=sum(size[c]*l2[rep[c]] for c in rep if rep[c]<n)
    return ext/true, len(rep), n

print(f"{'benchmark':>14} {'sub':>3} {'K0':>4} {'bias w0':>8} {'K.3':>4} {'bias w0.3':>10}")
print("-"*52)
rows=[]
for b in BENCH:
    for sub in range(1,10):
        r0=bias(b,sub,'0.0'); r3=bias(b,sub,'0.3')
        if not r0 and not r3: continue
        bv0,k0,_ = r0 if r0 else (0,0,0)
        bv3,k3,n = r3 if r3 else (0,0,0)
        rows.append((b,sub,n,bv0,bv3))
        print(f"{b:>14} {sub:>3} {k0:>4} {bv0:>8.3f} {k3:>4} {bv3:>10.3f}")
# per-benchmark interval-weighted mean bias
print("\n== ベンチ別 加重平均 bias (区間数重み) ==")
print(f"{'benchmark':>14} {'w0':>8} {'w0.3':>8}")
from collections import defaultdict
agg=defaultdict(lambda:[0.0,0.0,0.0])
for b,sub,n,bv0,bv3 in rows:
    agg[b][0]+=n*bv0; agg[b][1]+=n*bv3; agg[b][2]+=n
for b in BENCH:
    if agg[b][2]>0:
        print(f"{b:>14} {agg[b][0]/agg[b][2]:>8.3f} {agg[b][1]/agg[b][2]:>8.3f}")
