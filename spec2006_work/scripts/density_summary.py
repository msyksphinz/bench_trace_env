import subprocess, glob, re, os, sys

ROOT = "/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work"
DUMP = ROOT + "/snipersim/sift/siftdump"
SAMPLES = int(sys.argv[1]) if len(sys.argv) > 1 else 3  # simpoints sampled per subcmd

def load_cachevec_l1dacc(sub):
    # cachevec CSV: interval_idx,l1i_acc,l1i_miss,l1d_acc,l1d_miss,l2_acc,l2_miss
    d = {}
    path = f"{ROOT}/cachevec_results/403.gcc/subcmd_{sub}.csv"
    if not os.path.exists(path):
        return d
    with open(path) as f:
        next(f)
        for line in f:
            p = line.split(",")
            if len(p) >= 4:
                d[int(p[0])] = int(p[3])
    return d

def sift_density(sift):
    p = subprocess.Popen([DUMP, sift], stdout=subprocess.PIPE,
                         stderr=subprocess.DEVNULL, text=True, bufsize=1 << 20)
    a = 0; i = 0
    for line in p.stdout:
        if line.startswith("                 -- addr"):
            a += 1
        elif len(line) > 16 and line[0] in "0123456789abcdef" and line[15] in "0123456789abcdef":
            i += 1
    p.wait()
    return i, a

print(f"{'sub':>3} {'sampled':>7} {'新SIFT密度(平均)':>16} {'cachevec密度(平均)':>18} {'判定':>6}")
for sub in range(1, 10):
    cv = load_cachevec_l1dacc(sub)
    sifts = sorted(glob.glob(f"{ROOT}/sift_results/403.gcc/subcmd_{sub}/simpoint_*.sift"))
    sifts = [s for s in sifts if "response" not in s and os.path.getsize(s) > 1024]
    if not sifts:
        print(f"{sub:>3}   (no sift)")
        continue
    # evenly sample
    step = max(1, len(sifts) // SAMPLES)
    pick = sifts[::step][:SAMPLES]
    new_ds = []; cv_ds = []
    for s in pick:
        m = re.search(r"simpoint_(\d+)\.sift", s)
        sp = int(m.group(1))
        i, a = sift_density(s)
        nd = a / i if i else 0
        new_ds.append(nd)
        if sp in cv:
            cv_ds.append(cv[sp] / 1e8)
    navg = sum(new_ds) / len(new_ds) if new_ds else 0
    cavg = sum(cv_ds) / len(cv_ds) if cv_ds else 0
    verdict = "OK" if (cavg > 0 and abs(navg - cavg) / cavg < 0.25) else ("?" if cavg > 0 else "-")
    print(f"{sub:>3} {len(pick):>7} {navg:>16.3f} {cavg:>18.3f} {verdict:>6}")
print()
print("新SIFT密度=addr/命令。cachevec密度=L1Dアクセス/1e8(参照=あるべき値)。両者一致(OK)なら全アクセス回収成功。")
