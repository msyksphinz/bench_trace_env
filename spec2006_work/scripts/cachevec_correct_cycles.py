#!/usr/bin/env python3
"""
A) cachevec post-hoc correction of the SimPoint cycle estimate.

Idea: the SimPoint estimate under-counts L2 misses (representatives are too
cache-friendly). cachevec gives the true per-cluster L2 miss profile cheaply,
so we recover the missed L2 misses and convert them to stall cycles via k
(cycles per L2 miss), calibrated from the representatives alone (no full run).

  k                 : weighted LS slope of cycles_rep ~ a + k*L2miss_rep (per interval)
  bias_cv           : cachevec SimPoint-extrapolated L2 / cachevec true L2
  SP_L2 (sniper)    : N * sum(w*l2_rep)/sum(w)
  corrected_L2      : SP_L2 / bias_cv      (recovered true L2, no full run)
  corrected_cycles  : simpoint_cycles + k * (corrected_L2 - SP_L2)

Validated against full_run for completed subcmds.
"""
import os, glob, csv, re

ROOT = "/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work"
SP = f"{ROOT}/simpoint_results/403.gcc"
SIMF = f"{ROOT}/sniper_results_fixed/403.gcc"
FULL = f"{ROOT}/fullrun_results_fixed/403.gcc/full_run"
CV = f"{ROOT}/cachevec_results/403.gcc"

def parse(path, want):
    """Parse sim.out; want=set of keys. Returns dict."""
    d = {}; sec = None
    for line in open(path, errors="ignore"):
        if "|" not in line: continue
        lab = line.split("|")[0].strip(); val = line.split("|")[1].strip()
        if lab.startswith("Cache L2"): sec = "l2"
        elif lab.startswith("Cache L1") or lab.startswith("DRAM") or lab.startswith("Coherency") or lab.startswith("Branch"): sec = None
        n = lambda: int(re.sub(r"\D", "", val) or 0)
        if lab == "Instructions": d["instr"] = n()
        elif lab == "Cycles": d["cycles"] = n()
        elif sec == "l2" and lab == "num cache misses": d["l2"] = n()
        elif lab == "num dram accesses": d["dram"] = n()
    return d

def load_pair(sub):
    w = {}; rep = {}
    for line in open(f"{SP}/bbv_{sub}.out.0.weights"):
        a = line.split()
        if len(a) >= 2: w[int(a[1])] = float(a[0])
    for line in open(f"{SP}/bbv_{sub}.out.0.simpoints"):
        a = line.split()
        if len(a) >= 2: rep[int(a[1])] = int(a[0])
    return w, rep

def cachevec_bias(sub, w, rep):
    cv = {}
    with open(f"{CV}/subcmd_{sub}.csv") as f:
        r = csv.reader(f); next(r)
        for p in r:
            if len(p) >= 7: cv[int(p[0])] = int(p[6])  # l2_miss
    N = len(cv); wsum = sum(w.values())
    true_l2 = sum(cv.values())
    est = N * sum(w[c]*cv[rep[c]] for c in w if rep.get(c) in cv) / wsum
    return est/true_l2, N, wsum

def wls_slope(xs, ys, ws):
    """weighted least squares slope+intercept of y = a + k x."""
    W = sum(ws); mx = sum(wi*xi for wi,xi in zip(ws,xs))/W; my = sum(wi*yi for wi,yi in zip(ws,ys))/W
    sxx = sum(wi*(xi-mx)**2 for wi,xi in zip(ws,xs))
    sxy = sum(wi*(xi-mx)*(yi-my) for wi,xi,yi in zip(ws,xs,ys))
    k = sxy/sxx if sxx else 0
    return k, my - k*mx

def full_cyc(sub):
    for d in reversed(sorted(glob.glob(f"{FULL}/subcmd_{sub}_run*"))):
        if os.path.exists(f"{d}/sim.out"):
            return parse(f"{d}/sim.out", None)
    return None

print(f"{'sub':>3} {'k(cyc/L2)':>9} {'bias_cv':>7} | {'SP cyc':>10} {'corrected':>10} {'full cyc':>10} | {'gap raw':>8} {'gap corr':>8}")
print("-"*88)
for sub in (1, 9):
    w, rep = load_pair(sub)
    # per-rep arrays for regression + extrapolation
    xs=[]; ys=[]; ws=[]; l2s=[]
    for c, wi in w.items():
        p = f"{SIMF}/subcmd_{sub}/simpoint_{rep[c]}/sim.out"
        if not os.path.exists(p): continue
        d = parse(p, None)
        xs.append(d["l2"]); ys.append(d["cycles"]); ws.append(wi); l2s.append((wi,d["l2"],d["cycles"]))
    k, a = wls_slope(xs, ys, ws)
    bias, N, wsum = cachevec_bias(sub, w, rep)
    sp_cyc = N * sum(wi*cy for wi,_,cy in l2s)/wsum
    sp_l2  = N * sum(wi*l2 for wi,l2,_ in l2s)/wsum
    corr_l2 = sp_l2 / bias
    corr_cyc = sp_cyc + k*(corr_l2 - sp_l2)
    f = full_cyc(sub); fc = f["cycles"]
    graw = (sp_cyc-fc)/fc*100; gcorr = (corr_cyc-fc)/fc*100
    print(f"{sub:>3} {k:>9.1f} {bias:>7.3f} | {sp_cyc/1e9:>9.2f}B {corr_cyc/1e9:>9.2f}B {fc/1e9:>9.2f}B | {graw:>7.2f}% {gcorr:>7.2f}%")
