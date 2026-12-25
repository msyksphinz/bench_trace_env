#!/usr/bin/env python3
"""
Build combined BBV(+cachevec L2) frequency-vector files for ALL CINT2006 subcmds
that have both a BBV (.0.bb) and a cachevec CSV. Writes w0 (BBV only) and w0.3
(BBV + L2 weighted so L2 occupies ~w of the L1-normalized row mass) to
work_bias/<bench>/bbv_<sub>_w{0.0,0.3}.bb, plus a manifest.
"""
import os, statistics, glob, re

ROOT = "/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work"
BBV = f"{ROOT}/bbv_results"
CV = f"{ROOT}/cachevec_results"
OUT = f"{ROOT}/work_bias"
WEIGHTS = [0.0, 0.3]

# CINT2006 benchmark:subcmd_count (403.gcc included; it has bbv+cachevec too)
BENCH = {"400.perlbench":3,"401.bzip2":6,"403.gcc":9,"429.mcf":1,"445.gobmk":5,
         "456.hmmer":2,"458.sjeng":1,"462.libquantum":1,"464.h264ref":3,
         "471.omnetpp":1,"473.astar":2,"483.xalancbmk":1}

def read_bb(path):
    lines=[]; rowsum=[]; mx=0
    for line in open(path):
        line=line.rstrip("\n")
        if not line or line[0]!="T": continue
        parts=[p for p in line[1:].split(":") if p!=""]
        s=0.0
        for i in range(0,len(parts)-1,2):
            d=int(parts[i]); c=float(parts[i+1]); s+=c
            if d>mx: mx=d
        lines.append(line); rowsum.append(s)
    return lines,rowsum,mx

def read_l2(path,n):
    l2=[0.0]*n
    with open(path) as f:
        next(f)
        for ln in f:
            p=ln.split(",")
            if len(p)>=7:
                i=int(p[0])
                if i<n: l2[i]=float(p[6])
    return l2

os.makedirs(OUT,exist_ok=True)
man=open(f"{OUT}/manifest.txt","w")
built=0
for bench,ncmd in BENCH.items():
    for sub in range(1,ncmd+1):
        bbf=f"{BBV}/{bench}/bbv_{sub}.out.0.bb"
        cvf=f"{CV}/{bench}/subcmd_{sub}.csv"
        if not (os.path.exists(bbf) and os.path.exists(cvf)):
            continue
        lines,rowsum,mx=read_bb(bbf); N=len(lines)
        l2=read_l2(cvf,N)
        Ldim=mx+1
        ratios=[rowsum[i]/l2[i] for i in range(N) if l2[i]>0]
        med=statistics.median(ratios) if ratios else 0.0
        od=f"{OUT}/{bench}"; os.makedirs(od,exist_ok=True)
        for w in WEIGHTS:
            p=f"{od}/bbv_{sub}_w{w}.bb"
            if w==0:
                open(p,"w").write("\n".join(lines)+"\n")
            else:
                C=(w/(1-w))*med
                with open(p,"w") as f:
                    for i,ln in enumerate(lines):
                        v=int(round(C*l2[i]))
                        f.write(f"{ln} :{Ldim}:{v}\n" if v>0 else ln+"\n")
        man.write(f"{bench} {sub} N={N} maxdim={mx} medT/l2={med:.1f}\n"); built+=1
man.close()
print(f"built {built} subcmds")
print(open(f"{OUT}/manifest.txt").read())
