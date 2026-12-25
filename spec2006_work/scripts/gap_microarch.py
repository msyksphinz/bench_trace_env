#!/usr/bin/env python3
"""
Per-subcmd SimPoint-vs-Full gap micro-architecture dissection (403.gcc).

For each completed subcmd (full_run sim.out present), compare the full-run
measured micro-arch metrics against the SimPoint weighted-mean of the same
metrics (over the cluster representatives). The cycle gap (SimPoint under-
estimates full) must show up as SimPoint under-counting some stall driver
(cache/branch/TLB MPKI). This locates which one.

SimPoint extrapolation rule (estimate_ipc.py):
  aggregate_X = sum_c (w_c * X_rep_c)            (per-interval counter X)
  aggregate_MPKI = sum_c(w_c*miss_c) / sum_c(w_c*instr_c) * 1000
  aggregate_IPC  = sum_c(w_c*instr_c) / sum_c(w_c*cycles_c)
"""
import os, re, glob, sys

ROOT = "/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work"
SP_DIR = f"{ROOT}/simpoint_results/403.gcc"
SIM_DIR = f"{ROOT}/sniper_results_fixed/403.gcc"
FULL_DIR = f"{ROOT}/fullrun_results_fixed/403.gcc/full_run"

# Section header -> key prefix used while scanning sim.out
SECTIONS = {
    "Branch predictor stats": "branch",
    "I-TLB": "itlb", "D-TLB": "dtlb", "L2 TLB": "l2tlb",
    "Cache L1-I": "l1i", "Cache L1-D": "l1d", "Cache L2": "l2",
    "DRAM summary": "dram",
}

def parse_simout(path):
    """Return dict of raw counters from a Sniper sim.out (single core)."""
    d = {"instr": 0, "cycles": 0}
    sec = None
    if not os.path.exists(path):
        return None
    for line in open(path, errors="ignore"):
        if "|" not in line:
            continue
        label = line.split("|")[0].strip()
        val = line.split("|")[1].strip()
        # detect section headers (label present, value column blank)
        for hdr, key in SECTIONS.items():
            if label.startswith(hdr):
                sec = key
        # top-level counters
        if label == "Instructions":
            d["instr"] = int(re.sub(r"\D", "", val) or 0)
        elif label == "Cycles":
            d["cycles"] = int(re.sub(r"\D", "", val) or 0)
        # section counters
        def num():
            return int(re.sub(r"\D", "", val) or 0)
        if sec == "branch" and label == "num incorrect":
            d["br_miss"] = num()
        elif sec == "branch" and label == "num correct":
            d["br_ok"] = num()
        elif sec == "l1i" and label == "num cache accesses":
            d["l1i_acc"] = num()
        elif sec == "l1i" and label == "num cache misses":
            d["l1i_miss"] = num()
        elif sec == "l1d" and label == "num cache accesses":
            d["l1d_acc"] = num()
        elif sec == "l1d" and label == "num cache misses":
            d["l1d_miss"] = num()
        elif sec == "l2" and label == "num cache accesses":
            d["l2_acc"] = num()
        elif sec == "l2" and label == "num cache misses":
            d["l2_miss"] = num()
        elif sec == "dtlb" and label == "num misses":
            d["dtlb_miss"] = num()
        elif sec == "dram" and label == "num dram accesses":
            d["dram_acc"] = num()
    return d

def load_map(path, swap=False):
    """weights: 'weight cluster' ; simpoints: 'simpoint cluster'. Return cluster->val."""
    out = {}
    for line in open(path):
        p = line.split()
        if len(p) >= 2:
            a, b = p[0], p[1]
            cluster = int(b)
            out[cluster] = float(a) if not swap else int(a)
    return out

def simpoint_weighted(subcmd):
    wfile = f"{SP_DIR}/bbv_{subcmd}.out.0.weights"
    sfile = f"{SP_DIR}/bbv_{subcmd}.out.0.simpoints"
    if not (os.path.exists(wfile) and os.path.exists(sfile)):
        return None
    weights = load_map(wfile)                 # cluster -> weight
    reps = {c: int(v) for c, v in load_map(sfile, swap=True).items()}  # cluster -> simpoint idx
    acc = {}
    wsum = 0.0
    for c, w in weights.items():
        idx = reps.get(c)
        if idx is None:
            continue
        rep = parse_simout(f"{SIM_DIR}/subcmd_{subcmd}/simpoint_{idx}/sim.out")
        if not rep or rep["instr"] == 0:
            continue
        wsum += w
        for k, v in rep.items():
            acc[k] = acc.get(k, 0.0) + w * v
    return acc, wsum

def mpki(d, miss_key, instr=None):
    instr = instr if instr is not None else d["instr"]
    return d.get(miss_key, 0) / instr * 1000 if instr else 0.0

def metrics(d):
    instr = d["instr"]
    return {
        "IPC": instr / d["cycles"] if d["cycles"] else 0,
        "br_MPKI": mpki(d, "br_miss", instr),
        "L1I_MPKI": mpki(d, "l1i_miss", instr),
        "L1D_MPKI": mpki(d, "l1d_miss", instr),
        "L2_MPKI": mpki(d, "l2_miss", instr),
        "DRAM_APKI": mpki(d, "dram_acc", instr),
        "DTLB_MPKI": mpki(d, "dtlb_miss", instr),
        "L2_missrate%": (d.get("l2_miss", 0) / d["l2_acc"] * 100) if d.get("l2_acc") else 0,
    }

def find_full(subcmd):
    ds = sorted(glob.glob(f"{FULL_DIR}/subcmd_{subcmd}_run*"))
    for d in reversed(ds):
        if os.path.exists(f"{d}/sim.out"):
            return f"{d}/sim.out"
    return None

subs = [int(x) for x in sys.argv[1:]] if len(sys.argv) > 1 else range(1, 10)
for s in subs:
    full_path = find_full(s)
    if not full_path:
        continue
    full = parse_simout(full_path)
    sp = simpoint_weighted(s)
    if not sp:
        continue
    spacc, wsum = sp
    # build a pseudo-counter dict for simpoint (weighted sums; ratios are scale-free)
    spd = {k: v for k, v in spacc.items()}
    fm, sm = metrics(full), metrics(spd)
    fi, fc = full["instr"], full["cycles"]
    print(f"\n================ subcmd {s} ================")
    print(f"  full : instr={fi/1e9:.2f}B cycles={fc/1e9:.2f}B IPC={fi/fc:.4f}")
    spi = spd["instr"]; spc = spd["cycles"]
    print(f"  simp : IPC(weighted)={spi/spc:.4f}  (cycle gap vs full = {(spc_est:=spi/spc and 0) or ''}", end="")
    # cycle gap computed from estimate_ipc summary externally; here show IPC gap
    print(f"IPC simp/full = {(spi/spc)/(fi/fc):.4f})")
    print(f"  {'metric':<12}{'full':>12}{'simpoint':>12}{'simp/full':>11}")
    for k in ["IPC", "br_MPKI", "L1I_MPKI", "L1D_MPKI", "L2_MPKI", "DRAM_APKI", "DTLB_MPKI", "L2_missrate%"]:
        fv, sv = fm[k], sm[k]
        ratio = sv / fv if fv else 0
        print(f"  {k:<12}{fv:>12.3f}{sv:>12.3f}{ratio:>11.3f}")
