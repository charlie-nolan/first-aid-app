# A random GRW1 model + prompts in the reference layout, to check the port against the reference decoder
# before the real model is here. python3 mkfake.py OUTDIR [nexp]
import struct, sys, random, os
random.seed(7); out = sys.argv[1]; nexp = int(sys.argv[2]) if len(sys.argv) > 2 else 0
V, d, L, H, ff, ctx, ffe = 400, 48, 2, 4, 96, 96, 32
buf = bytearray(b"GRW1" + struct.pack("<8I", V, d, L, H, ff, ctx, nexp, ffe))
def al(): buf.extend(b"\0" * ((-len(buf)) % 16))
def vec(n, lo=-0.1, hi=0.1, base=0.0): al(); buf.extend(struct.pack(f"<{n}f", *[base + random.uniform(lo, hi) for _ in range(n)]))
def mat(r, c, s=0.01): vec(r, 0.5 * s, 1.5 * s); al(); buf.extend(bytes((random.randint(-127, 127) & 255) for _ in range(r * c)))
al()
mat(V, d, 0.02); mat(ctx, d, 0.01)
for _ in range(L):
    vec(d, -0.1, 0.1, 1.0); vec(d); mat(3 * d, d); mat(d, d); vec(d, -0.1, 0.1, 1.0); vec(d); mat(ff, d); mat(d, ff)
    for _ in range(nexp): mat(ffe, d); mat(d, ffe)
vec(d, -0.1, 0.1, 1.0); vec(d); mat(d, d, 0.02); mat(d, d, 0.02); vec(d); vec(1); al()
open(os.path.join(out, "model.grw"), "wb").write(buf)
cases = []
for i in range(40):
    np_ = random.randint(10, 50); pr = [random.randint(13, V - 1) for _ in range(np_)]
    fence = sorted(set(pr + [random.randint(13, V - 1) for _ in range(20)]))
    cases.append((random.randint(0, max(nexp - 1, 0)), pr, fence))
w = struct.pack("<I", len(cases))
for t, pr, fe in cases: w += struct.pack(f"<II{len(pr)}I", t, len(pr), *pr) + struct.pack(f"<I{len(fe)}I", len(fe), *fe) + struct.pack("<I", 0)
open(os.path.join(out, "cases.bin"), "wb").write(w)
