#!/usr/bin/env python3
"""
B) Re-clustering feasibility (cheap, cachevec-only, no Sniper).

Question: if we add cachevec L2-miss as a clustering feature (weight alpha)
alongside the BBV (projected to 15D, as SimPoint does), do the chosen
representatives capture L2 better? Measured by bias_cv -> 1.

  features = [ z(randproj_15(BBV_freq)) , alpha * z(L2_miss) ]
  kmeans(K = original per-subcmd K), representative = interval nearest centroid
  bias_cv = sum_c(size_c * L2[rep_c]) / sum_i L2[i]     (1.0 = reps represent L2 perfectly)

alpha=0 reproduces BBV-only clustering (sanity vs the production SimPoint bias).
"""
import sys, gzip, numpy as np, csv
from sklearn.cluster import KMeans

ROOT = "/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work"
BBV = f"{ROOT}/bbv_results/403.gcc"
CV = f"{ROOT}/cachevec_results/403.gcc"
SP = f"{ROOT}/simpoint_results/403.gcc"
SEED = 1234

def load_bbv(sub):
    """Return dense freq matrix (N intervals x D dims), rows normalized to sum 1."""
    rows = []
    path = f"{BBV}/bbv_{sub}.out.0.bb"
    opn = gzip.open if path.endswith(".gz") else open
    maxdim = 0
    raw = []
    with opn(path, "rt") as f:
        for line in f:
            line = line.strip()
            if not line or line[0] != "T":
                continue
            d = {}
            for tok in line[1:].split(":"):
                pass
            # tokens are ':dim:count' -> split on ':' yields ['', dim, count, dim, count, ...]
            parts = [p for p in line[1:].split(":") if p != ""]
            for i in range(0, len(parts) - 1, 2):
                dim = int(parts[i]); cnt = float(parts[i+1])
                d[dim] = cnt; maxdim = max(maxdim, dim)
            raw.append(d)
    N = len(raw); D = maxdim + 1
    M = np.zeros((N, D), dtype=np.float32)
    for i, d in enumerate(raw):
        for k, v in d.items():
            M[i, k] = v
    s = M.sum(axis=1, keepdims=True); s[s == 0] = 1
    return M / s

def load_l2(sub, N):
    l2 = np.zeros(N)
    with open(f"{CV}/subcmd_{sub}.csv") as f:
        r = csv.reader(f); next(r)
        for p in r:
            i = int(p[0])
            if i < N: l2[i] = float(p[6])
    return l2

def Kof(sub):
    return sum(1 for _ in open(f"{SP}/bbv_{sub}.out.0.weights"))

def zscore(x):
    m, s = x.mean(0), x.std(0); s = np.where(s == 0, 1, s)
    return (x - m) / s

def bias_for_alpha(proj, l2z, l2raw, K, alpha):
    feat = np.hstack([proj, (alpha * l2z).reshape(-1, 1)])
    km = KMeans(n_clusters=K, random_state=SEED, n_init=10).fit(feat)
    lab = km.labels_
    true_l2 = l2raw.sum()
    ext = 0.0
    for c in range(K):
        idx = np.where(lab == c)[0]
        if len(idx) == 0: continue
        # representative = member nearest centroid in feature space
        cen = feat[idx].mean(0)
        rep = idx[np.argmin(((feat[idx] - cen) ** 2).sum(1))]
        ext += len(idx) * l2raw[rep]
    return ext / true_l2

subs = [int(x) for x in sys.argv[1:]] if len(sys.argv) > 1 else [2, 6, 9]
rng = np.random.default_rng(SEED)
print(f"{'sub':>3} {'K':>3} | " + " ".join(f"a={a:<4}" for a in [0,0.5,1,2,4,8,16]))
print("-"*70)
for sub in subs:
    M = load_bbv(sub); N = M.shape[0]
    R = rng.standard_normal((M.shape[1], 15)).astype(np.float32)
    proj = zscore(M @ R)
    l2 = load_l2(sub, N); l2z = zscore(l2)
    K = Kof(sub)
    out = []
    for a in [0, 0.5, 1, 2, 4, 8, 16]:
        out.append(bias_for_alpha(proj, l2z, l2, K, a))
    print(f"{sub:>3} {K:>3} | " + " ".join(f"{b:>6.3f}" for b in out))
print("\n(1.000 = 代表点が L2 を完全代表 / a=0 は BBV のみ)")
