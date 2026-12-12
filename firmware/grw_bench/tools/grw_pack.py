# Packs model.grw + parity.bin into one "GRWB" blob for the bench: header "GRWB", u32 model_off, model_len,
# parity_off, parity_len (offsets from the blob start, 64-byte aligned).  python3 grw_pack.py model.grw parity.bin out.bin
import struct, sys
m = open(sys.argv[1], "rb").read(); p = open(sys.argv[2], "rb").read()
al = lambda n: (n + 63) & ~63
mo = 64; po = al(mo + len(m))
out = bytearray(po + len(p))
out[0:20] = b"GRWB" + struct.pack("<4I", mo, len(m), po, len(p))
out[mo:mo + len(m)] = m; out[po:] = p
open(sys.argv[3], "wb").write(out)
print(f"{sys.argv[3]}: {len(out)} bytes (model {len(m)}, parity {len(p)})")
