#!/usr/bin/env python3
"""
「区間ごとの L2 ミスのばらつきを、BBV によるクラスタリングがどれだけ説明できているか」を測る。

  R2 = 1 - (クラスタ内分散の重み付き平均) / (全区間の分散)
       1.0 に近い = 同じクラスタの区間は L2 ミスも揃っている(BBV が memory 挙動を捉えている)
       0 に近い   = クラスタ内でも L2 ミスがばらばら(BBV では捉えられていない)

  rep_dev = |L2[rep_c] - mean(L2 in c)| / mean(L2 in c) をサイズ加重平均したもの
       代表点がクラスタの平均からどれだけ外れているか。

CV が高くても R2 が高ければ gap は出にくく、CV が高くて R2 が低いと代表がずれる、という切り分けに使う。

Usage: cluster_quality.py <bench> [<bench> ...]
"""
import sys, os, statistics as st

ROOT = "/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work"

def load(bench):
    tb = f"{ROOT}/train_bridge/{bench}"
    l2 = {}
    with open(f"{tb}/cachevec_train.csv") as f:
        next(f)
        for ln in f:
            p = ln.split(",")
            l2[int(p[0])] = float(p[6])
    labs = [int(float(x.split()[0])) for x in open(f"{tb}/wb/w0.lb") if x.strip()]
    rep = {}
    for ln in open(f"{tb}/wb/w0.sp"):
        a = ln.split()
        if len(a) >= 2: rep[int(a[1])] = int(a[0])
    return l2, labs, rep

print(f"{'bench':14} {'N':>4} {'K':>3} {'CV':>6} {'R2':>6} {'rep_dev':>8} {'worst cluster (size, 誤差寄与)':>30}")
for b in sys.argv[1:]:
    try: l2, labs, rep = load(b)
    except Exception as e: print(f"{b:14} skip ({e})"); continue
    N = len(labs)
    vals = [l2[i] for i in range(N)]
    tot, mean = sum(vals), sum(vals)/N
    var_tot = st.pvariance(vals)
    members = {}
    for i, c in enumerate(labs): members.setdefault(c, []).append(i)
    within = 0.0; repdev = 0.0; worst = None
    for c, idxs in members.items():
        xs = [l2[i] for i in idxs]
        m = sum(xs)/len(xs)
        within += st.pvariance(xs) * len(idxs) / N
        if c in rep and m > 0:
            repdev += abs(l2[rep[c]] - m)/m * len(idxs)/N
            err = (len(idxs)*l2[rep[c]] - sum(xs))/tot     # このクラスタの符号付き誤差寄与
            if worst is None or abs(err) > abs(worst[1]): worst = (c, err, len(idxs))
    r2 = 1 - within/var_tot if var_tot else float("nan")
    w = f"c{worst[0]} (n={worst[2]}, {worst[1]*100:+.1f}%)" if worst else "-"
    print(f"{b:14} {N:4d} {len(rep):3d} {st.stdev(vals)/mean:6.2f} {r2:6.3f} {repdev:8.3f} {w:>30}")
