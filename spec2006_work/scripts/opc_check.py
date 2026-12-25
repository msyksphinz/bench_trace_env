import subprocess, sys
from collections import defaultdict
DUMP = "/home/kimura/work/bench_trace/bench_trace_env_100M/spec2006_work/snipersim/sift/siftdump"
SIFT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/vn.sift"
LIMIT = int(sys.argv[2]) if len(sys.argv) > 2 else 3000000

def cls(b0, b1):
    if (b0 & 3) == 3:
        return {0x03:"LOAD",0x23:"STORE",0x07:"FLOAD",0x27:"FSTORE",0x2f:"AMO"}.get(b0 & 0x7f, "other32")
    q = b0 & 3
    f3 = (b1 >> 5) & 7
    if q == 0:
        return {2:"C.LW",3:"C.LD",6:"C.SW",7:"C.SD",1:"C.FLD",5:"C.FSD"}.get(f3, "otherC0")
    if q == 2:
        return {2:"C.LWSP",3:"C.LDSP",6:"C.SWSP",7:"C.SDSP",1:"C.FLDSP",5:"C.FSDSP"}.get(f3, "otherC2")
    return "otherC1"

p = subprocess.Popen([DUMP, SIFT], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, bufsize=1 << 20)
has = defaultdict(int); no = defaultdict(int); cur = None; n = 0
for line in p.stdout:
    if line.startswith("                 -- addr"):
        if cur: has[cur] += 1; cur = None
        continue
    parts = line.split()
    if parts and len(parts[0]) == 16 and all(c in "0123456789abcdef" for c in parts[0]):
        if cur is not None: no[cur] += 1
        bts = [x for x in parts[1:] if len(x) == 2 and all(c in "0123456789abcdef" for c in x)]
        cur = cls(int(bts[0], 16), int(bts[1], 16)) if len(bts) >= 2 else "?"
        n += 1
        if n >= LIMIT: break
    elif line.startswith("                 --"):
        pass
if cur is not None: no[cur] += 1
p.terminate()
hdr = "opcode".rjust(8) + "addr_yes".rjust(10) + "addr_no".rjust(10) + "rate".rjust(7)
print(hdr)
for k in sorted(set(list(has) + list(no)), key=lambda k: -(has[k] + no[k]))[:12]:
    t = has[k] + no[k]
    rate = (100.0 * has[k] / t) if t else 0.0
    print(k.rjust(8) + str(has[k]).rjust(10) + str(no[k]).rjust(10) + (("%.1f%%" % rate)).rjust(7))
