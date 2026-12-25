#!/usr/bin/env python3
"""
Build combined BBV+cachevec-L2 frequency-vector files for SimPoint.

SimPoint L1-normalizes each row (val/sumVector). To give the L2 feature a
controllable weight w (= fraction of post-append row mass it occupies on the
median interval), append one extra dimension with value v_i = C * l2_i where
  C = w/(1-w) * median(T_bbv_i / l2_i)
w=0 writes the original BBV unchanged (baseline).

Usage: build_combined_bb.py <outdir> <w1> [w2 ...]
Writes <outdir>/bbv_<sub>_w<w>.bb for sub=1..9 and a manifest.
"""
import sys, os, statistics

ROOT = "/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work"
BBV = f"{ROOT}/bbv_results/403.gcc"
CV = f"{ROOT}/cachevec_results/403.gcc"

def read_bb(sub):
    """Return (lines, rowsum[], maxdim). lines kept raw for w=0 passthrough."""
    lines = []; rowsum = []; maxdim = 0
    for line in open(f"{BBV}/bbv_{sub}.out.0.bb"):
        line = line.rstrip("\n")
        if not line or line[0] != "T":
            continue
        parts = [p for p in line[1:].split(":") if p != ""]
        s = 0.0
        for i in range(0, len(parts)-1, 2):
            d = int(parts[i]); c = float(parts[i+1])
            s += c
            if d > maxdim: maxdim = d
        lines.append(line); rowsum.append(s)
    return lines, rowsum, maxdim

def read_l2(sub, n):
    l2 = [0.0]*n
    with open(f"{CV}/subcmd_{sub}.csv") as f:
        next(f)
        for ln in f:
            p = ln.split(",")
            i = int(p[0])
            if i < n: l2[i] = float(p[6])
    return l2

def main():
    outdir = sys.argv[1]; weights = [float(x) for x in sys.argv[2:]]
    os.makedirs(outdir, exist_ok=True)
    man = open(f"{outdir}/manifest.txt", "w")
    for sub in range(1, 10):
        lines, rowsum, maxdim = read_bb(sub)
        N = len(lines)
        l2 = read_l2(sub, N)
        Ldim = maxdim + 1
        ratios = [rowsum[i]/l2[i] for i in range(N) if l2[i] > 0]
        med = statistics.median(ratios) if ratios else 0.0
        for w in weights:
            path = f"{outdir}/bbv_{sub}_w{w}.bb"
            if w == 0:
                with open(path, "w") as f:
                    f.write("\n".join(lines) + "\n")
            else:
                C = (w/(1-w))*med
                with open(path, "w") as f:
                    for i, ln in enumerate(lines):
                        v = int(round(C*l2[i]))
                        if v > 0:
                            f.write(f"{ln} :{Ldim}:{v}\n")
                        else:
                            f.write(ln + "\n")
            man.write(f"{sub} {w} {path} N={N} maxdim={maxdim} medT/l2={med:.1f}\n")
    man.close()
    print(open(f"{outdir}/manifest.txt").read())

if __name__ == "__main__":
    main()
