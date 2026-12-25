#!/usr/bin/env python3
"""
Build w0 (BBV-only) and w0.3 (BBV + cachevec-L2) frequency-vector files for one
train-bridge benchmark. Mirrors build_combined_bb.py but for a single workload.

L2 feature weight w = fraction of post-append row mass on the median interval:
  extra dim value v_i = C * l2_i, C = w/(1-w) * median(T_bbv_i / l2_i)

Usage: train_build_bb.py <bbv_file.0.bb> <cachevec.csv> <outdir> <w1> [w2 ...]
Writes <outdir>/w<w>.bb  (w=0 -> "w0.bb", w=0.3 -> "w03.bb")
"""
import sys, os, statistics

def read_bb(path):
    lines, rowsum, maxdim = [], [], 0
    for line in open(path):
        line = line.rstrip("\n")
        if not line or line[0] != "T":
            continue
        parts = [p for p in line[1:].split(":") if p != ""]
        s = 0.0
        for i in range(0, len(parts) - 1, 2):
            d = int(parts[i]); c = float(parts[i + 1])
            s += c
            if d > maxdim: maxdim = d
        lines.append(line); rowsum.append(s)
    return lines, rowsum, maxdim

def read_l2(path, n):
    l2 = [0.0] * n
    with open(path) as f:
        next(f)
        for ln in f:
            p = ln.split(",")
            i = int(p[0])
            if i < n: l2[i] = float(p[6])
    return l2

def wtag(w):
    return "w0" if w == 0 else "w" + ("%g" % w).replace(".", "")

def main():
    bbf, cvf, outdir = sys.argv[1], sys.argv[2], sys.argv[3]
    weights = [float(x) for x in sys.argv[4:]]
    os.makedirs(outdir, exist_ok=True)
    lines, rowsum, maxdim = read_bb(bbf)
    N = len(lines)
    l2 = read_l2(cvf, N)
    Ldim = maxdim + 1
    ratios = [rowsum[i] / l2[i] for i in range(N) if l2[i] > 0]
    med = statistics.median(ratios) if ratios else 0.0
    for w in weights:
        path = f"{outdir}/{wtag(w)}.bb"
        if w == 0:
            with open(path, "w") as f:
                f.write("\n".join(lines) + "\n")
        else:
            C = (w / (1 - w)) * med
            with open(path, "w") as f:
                for i, ln in enumerate(lines):
                    v = int(round(C * l2[i]))
                    f.write((f"{ln} :{Ldim}:{v}\n") if v > 0 else (ln + "\n"))
        print(f"{path} N={N} maxdim={maxdim} medT/l2={med:.1f} w={w}")

if __name__ == "__main__":
    main()
