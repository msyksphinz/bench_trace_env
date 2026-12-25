#!/usr/bin/env python3
"""
bias_cv(総和の比)だけでは「代表がうまい」のか「そもそもばらつきが無くて当たり前」なのか、
「クラスタごとの誤差が相殺して 1.0 に見えている」のかを区別できない。3つ並べて分解する。

  CV        = stdev(L2[i]) / mean(L2[i])            区間ごとの L2 ミスのばらつき(変動係数)
  bias_cv   = Σ_c size_c*L2[rep_c] / Σ_i L2[i]      総和の比(符号付き, 相殺あり)
  abs_err   = Σ_c |size_c*L2[rep_c] − Σ_{i∈c} L2[i]| / Σ_i L2[i]
              クラスタごとの誤差を絶対値で足したもの(相殺なし)。
              bias_cv≈1 でも abs_err が大きければ、誤差が相殺しているだけ。

Usage: bias_decompose.py <bench> [<bench> ...]
"""
import sys, os, statistics as st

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
    return [int(float(ln.split()[0])) for ln in open(path) if ln.strip()]

def read_sp(path):
    rep = {}
    for ln in open(path):
        a = ln.split()
        if len(a) >= 2:
            rep[int(a[1])] = int(a[0])
    return rep

print(f"{'bench':16} {'N':>5} {'MPKI':>7} {'CV':>6} {'K':>3} {'bias_cv':>8} {'abs_err':>8}")
for bench in sys.argv[1:]:
    tb = f"{ROOT}/train_bridge/{bench}"
    try:
        l2 = read_l2(f"{tb}/cachevec_train.csv")
    except Exception:
        print(f"{bench:16} (no cachevec)"); continue
    sp, lb = f"{tb}/wb/w0.sp", f"{tb}/wb/w0.lb"
    if not (os.path.exists(sp) and os.path.exists(lb)):
        print(f"{bench:16} (no clustering)"); continue
    vals = list(l2.values())
    tot = sum(vals)
    mean = tot / len(vals)
    cv = st.stdev(vals) / mean if len(vals) > 1 and mean else float("nan")
    mpki = tot / (len(vals) * 1e5)          # 1区間 = 100M 命令
    rep, labs = read_sp(sp), read_labels(lb)
    # クラスタごとの真の合計と、代表点×サイズによる推定
    true_c, size_c = {}, {}
    for i, c in enumerate(labs):
        true_c[c] = true_c.get(c, 0.0) + l2.get(i, 0.0)
        size_c[c] = size_c.get(c, 0) + 1
    est = sum(size_c.get(c, 0) * l2.get(rep[c], 0.0) for c in rep)
    abs_err = sum(abs(size_c.get(c, 0) * l2.get(rep[c], 0.0) - true_c.get(c, 0.0)) for c in rep)
    print(f"{bench:16} {len(vals):5d} {mpki:7.2f} {cv:6.2f} {len(rep):3d} "
          f"{est/tot:8.3f} {abs_err/tot:8.3f}")
