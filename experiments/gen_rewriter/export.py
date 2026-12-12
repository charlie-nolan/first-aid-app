"""Export a trained model to GRW1 (int8 weights, per-row scales) for the C decoder,
and write a parity file the C reference must reproduce.

  python3 export.py out/public_S            -> out/public_S/model.grw, vocab.txt, parity.bin

GRW1 layout (little endian):
  char magic[4] = "GRW1"; u32 vocab, d, layers, heads, ff, ctx, n_exp, ff_exp
  then matrices as: f32 scale[rows]; i8 w[rows][cols]   (row = one output unit)
  and vectors as f32[n]. Every array starts on a 16-byte boundary (zero pad),
  so the S3 vector unit can read weights in place. Order:
    tok[V][d], pos[ctx][d]
    per layer: ln1.w, ln1.b, qkv[3d][d], proj[d][d], ln2.w, ln2.b, ff1[ff][d], ff2[d][ff],
               if n_exp: per expert e1t[ff_exp][d], e2t[d][ff_exp]
    lnf.w, lnf.b, cq[d][d], ck[d][d], gate.w[d], gate.b[1]   (copy head)
The embedding table can stay in flash: each token reads one tok row, and the
output layer only scores the fenced words (~30-80 rows), never all V.
"""
import json
import os
import struct
import sys

import torch
torch.set_num_threads(1)

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from train import load, load_build, TOPICS, encode_example  # noqa: E402
from fence import tokenize, allowed_set  # noqa: E402
from model import build_prompt, generate  # noqa: E402


def q8(w):
    w = w.float()
    s = w.abs().amax(1).clamp(min=1e-8) / 127.0
    q = torch.round(w / s[:, None]).clamp(-127, 127).to(torch.int8)
    return q, s


def pad16(f):
    n = (-f.tell()) % 16
    f.write(b"\0" * n)


def put_mat(f, w, sim):
    q, s = q8(w)
    f.write(s.numpy().astype("<f4").tobytes())
    pad16(f)
    f.write(q.numpy().tobytes())
    pad16(f)
    return (q.float() * s[:, None])


def put_vec(f, v):
    f.write(v.detach().float().numpy().astype("<f4").tobytes())
    pad16(f)


def export(out):
    m = load(os.path.join(out, "final.pt"))
    c = m.cfg
    sd = {k: v.detach().clone() for k, v in m.state_dict().items()}
    sim = {}
    with open(os.path.join(out, "model.grw"), "wb") as f:
        f.write(b"GRW1" + struct.pack("<8I", c["vocab_size"], c["d"], c["layers"], c["heads"], c["ff"],
                                      c["ctx"], c["n_exp"], c["ff_exp"]))
        pad16(f)
        sim["tok.weight"] = put_mat(f, sd["tok.weight"], sim)
        sim["pos.weight"] = put_mat(f, sd["pos.weight"], sim)
        for i in range(c["layers"]):
            p = f"blocks.{i}."
            put_vec(f, sd[p + "ln1.weight"]); put_vec(f, sd[p + "ln1.bias"])
            sim[p + "qkv.weight"] = put_mat(f, sd[p + "qkv.weight"], sim)
            sim[p + "proj.weight"] = put_mat(f, sd[p + "proj.weight"], sim)
            put_vec(f, sd[p + "ln2.weight"]); put_vec(f, sd[p + "ln2.bias"])
            sim[p + "ff1.weight"] = put_mat(f, sd[p + "ff1.weight"], sim)
            sim[p + "ff2.weight"] = put_mat(f, sd[p + "ff2.weight"], sim)
            if c["n_exp"]:
                e1s, e2s = [], []
                for e in range(c["n_exp"]):
                    e1s.append(put_mat(f, sd[p + "e1"][e].T, sim).T)
                    e2s.append(put_mat(f, sd[p + "e2"][e].T, sim).T)
                sim[p + "e1"] = torch.stack(e1s)
                sim[p + "e2"] = torch.stack(e2s)
        put_vec(f, sd["lnf.weight"]); put_vec(f, sd["lnf.bias"])
        sim["cq.weight"] = put_mat(f, sd["cq.weight"], sim)
        sim["ck.weight"] = put_mat(f, sd["ck.weight"], sim)
        put_vec(f, sd["gate.weight"][0]); put_vec(f, sd["gate.bias"])
    size = os.path.getsize(os.path.join(out, "model.grw"))
    # int8-simulated torch model (what the C decoder should reproduce)
    sd.update(sim)
    m.load_state_dict(sd)
    vocab, ex = load_build(type("A", (), {"out": out})())
    with open(os.path.join(out, "vocab.txt"), "w") as f:
        f.write("\n".join(vocab.itos) + "\n")
    test = [e for e in ex if e["split"] == "test"][:40]
    # parity.bin: u32 n; per case: u32 topic, u32 np, np*u32 prompt, u32 na, na*u32 allowed, u32 no, no*u32 expected
    with open(os.path.join(out, "parity.bin"), "wb") as f:
        f.write(struct.pack("<I", len(test)))
        for e in test:
            src = tokenize(e["src"])
            allowed = vocab.enc(sorted(allowed_set(src, e["slots"])))
            allowed = sorted(set(allowed) - {vocab.stoi["<unk>"]})
            p = build_prompt(vocab, src, e["slots"], e["tier"])
            t = TOPICS.index(e["topic"]) if e["topic"] in TOPICS else 0
            o = generate(m, vocab, p, allowed, t)
            for arr in ([t], [len(p)] + p, [len(allowed)] + allowed, [len(o)] + o):
                f.write(struct.pack(f"<{len(arr)}I", *arr))
    info = {"grw_bytes": size, "parity_cases": len(test)}
    print(json.dumps(info))
    return info


if __name__ == "__main__":
    export(sys.argv[1])
