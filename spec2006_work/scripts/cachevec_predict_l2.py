#!/usr/bin/env python3
"""
Does cachevec (cheap functional cache sim over ALL intervals) reproduce the
SimPoint L2 under-representation that we measured in Sniper?

For each completed subcmd:
  cachevec_true_total_L2   = sum over all intervals of l2_miss        (ground truth)
  cachevec_simpoint_est_L2 = N_intervals * sum_c(w_c * l2_miss[rep_c]) (BBV-rep extrapolation)
  bias_cachevec = est / true
Compare bias_cachevec to bias_sniper = (SimPoint weighted L2 misses) / (full-run L2 misses).
If they match, cachevec reproduces the bias and can drive a correction.
"""
import os, glob, csv, re

ROOT = "/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work"
SP = f"{ROOT}/simpoint_results/403.gcc"
SIMF = f"{ROOT}/sniper_results_fixed/403.gcc"
FULL = f"{ROOT}/fullrun_results_fixed/403.gcc/full_run"
CV = f"{ROOT}/cachevec_results/403.gcc"

def load_cachevec(sub):
    """interval_idx -> (l2_miss, l1d_miss, l2_acc)"""
    d = {}
    with open(f"{CV}/subcmd_{sub}.csv") as f:
        r = csv.reader(f); next(r)
        for p in r:
            if len(p) >= 7:
                d[int(p[0])] = (int(p[6]), int(p[4]), int(p[5]))
    return d

def load_pair(sub):
    w = {}  # cluster -> weight
    for line in open(f"{SP}/bbv_{sub}.out.0.weights"):
        a = line.split()
        if len(a) >= 2: w[int(a[1])] = float(a[0])
    rep = {}  # cluster -> representative interval idx
    for line in open(f"{SP}/bbv_{sub}.out.0.simpoints"):
        a = line.split()
        if len(a) >= 2: rep[int(a[1])] = int(a[0])
    return w, rep

def full_l2(sub):
    ds = sorted(glob.glob(f"{FULL}/subcmd_{sub}_run*"))
    for d in reversed(ds):
        p = f"{d}/sim.out"
        if not os.path.exists(p): continue
        sec=None; miss=acc=instr=None
        for line in open(p, errors="ignore"):
            if "|" not in line: continue
            lab=line.split("|")[0].strip(); val=line.split("|")[1].strip()
            if lab.startswith("Cache L2"): sec="l2"
            elif lab.startswith("Cache") or lab.startswith("DRAM") or lab.startswith("Coherency"): sec=None
            if lab=="Instructions" and instr is None: instr=int(re.sub(r"\D","",val) or 0)
            if sec=="l2" and lab=="num cache misses": miss=int(re.sub(r"\D","",val) or 0)
            if sec=="l2" and lab=="num cache accesses": acc=int(re.sub(r"\D","",val) or 0)
        return miss, acc, instr
    return None

def sniper_rep_l2(sub, rep_interval):
    """SimPoint Sniper L2 misses for the representative interval (idx = interval id)."""
    p = f"{SIMF}/subcmd_{sub}/simpoint_{rep_interval}/sim.out"
    if not os.path.exists(p): return None
    sec=None; miss=instr=None
    for line in open(p, errors="ignore"):
        if "|" not in line: continue
        lab=line.split("|")[0].strip(); val=line.split("|")[1].strip()
        if lab.startswith("Cache L2"): sec="l2"
        elif lab.startswith("Cache") or lab.startswith("DRAM") or lab.startswith("Coherency"): sec=None
        if lab=="Instructions" and instr is None: instr=int(re.sub(r"\D","",val) or 0)
        if sec=="l2" and lab=="num cache misses": miss=int(re.sub(r"\D","",val) or 0)
    return miss, instr

print(f"{'sub':>3} | {'cachevec true L2':>16} {'cv SimPoint est':>16} {'bias_cv':>8} | "
      f"{'sniper full L2':>15} {'sniper SP L2':>13} {'bias_snp':>8}")
print("-"*100)
for sub in (1, 9):
    cv = load_cachevec(sub)
    w, rep = load_pair(sub)
    N = len(cv)
    wsum = sum(w.values())
    # cachevec ground truth + BBV-representative extrapolation
    true_l2 = sum(v[0] for v in cv.values())
    avg = sum(w[c]*cv[rep[c]][0] for c in w if rep.get(c) in cv) / wsum
    est_l2 = N * avg
    bias_cv = est_l2/true_l2
    # sniper side: full vs SimPoint-weighted (extrapolated the same way)
    fm = full_l2(sub)
    full_miss = fm[0] if fm else None
    # sniper SimPoint-extrapolated L2 misses = N * sum_c(w_c * rep_sniper_l2_c)/wsum
    sn_avg = 0.0; ok=True
    for c in w:
        r = sniper_rep_l2(sub, rep.get(c, -1))
        if not r or r[0] is None: ok=False; break
        sn_avg += w[c]*r[0]
    sn_est = N*sn_avg/wsum if ok else None
    bias_snp = (sn_est/full_miss) if (sn_est and full_miss) else None
    print(f"{sub:>3} | {true_l2:>16,} {est_l2:>16,.0f} {bias_cv:>8.3f} | "
          f"{(full_miss or 0):>15,} {(sn_est or 0):>13,.0f} {(bias_snp or 0):>8.3f}")
