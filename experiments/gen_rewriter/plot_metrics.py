"""Metrics-only PNG for a run (no source text): blend sweep + test results.

  python3 plot_metrics.py out/public_S ../../docs/gen_rewriter/2026-12-11_gen-rewriter-public-S_run1_test1.png "public S"
"""
import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

out, png, title = sys.argv[1], sys.argv[2], sys.argv[3]
m = json.load(open(os.path.join(out, "metrics.json")))
if "t1b_pass" in m["test_fenced"]:   # mixed run: plot the body-part-only scores
    for blk in [m["test_fenced"], m["test_unfenced"], m["test_sft_fenced"]] + list(m["sweep"].values()):
        blk["t1_pass"], blk["t2_pass"] = blk.get("t1b_pass", 0), blk.get("t2b_pass", 0)
    title += " (body-part rewrites)"
ws = sorted(m["sweep"], key=float)
fig, ax = plt.subplots(1, 3, figsize=(15, 4.6))

a = ax[0]
for k, c in (("t1_pass", "#2a6fdb"), ("t2_pass", "#e07b00")):
    a.plot([float(w) for w in ws], [m["sweep"][w].get(k, 0) for w in ws], "o-", color=c,
           label={"t1_pass": "tier 1 (swaps + grammar)", "t2_pass": "tier 2 (+ reorder)"}[k])
a.axvline(m["best_blend_dpo_weight"], color="#888", ls="--", lw=1)
a.set_xlabel("DPO weight in blend (0 = SFT only)")
a.set_ylabel("verifier pass rate (val)")
a.set_ylim(0, 1.02)
a.set_title("Blend sweep")
a.legend(loc="lower left", fontsize=8)

a = ax[1]
rows = [("SFT, fenced", m["test_sft_fenced"]), ("best blend, fenced", m["test_fenced"]),
        ("best blend, NO fence", m["test_unfenced"])]
x = range(len(rows))
for off, k, c in ((-0.2, "t1_pass", "#2a6fdb"), (0.2, "t2_pass", "#e07b00")):
    vals = [r[1].get(k, 0) for r in rows]
    a.bar([i + off for i in x], vals, 0.38, color=c, label=k.replace("_pass", ""))
    for i, v in zip(x, vals):
        a.text(i + off, v + 0.01, f"{v:.0%}", ha="center", fontsize=8)
a.set_xticks(list(x))
a.set_xticklabels([r[0] for r in rows], fontsize=8)
a.set_ylim(0, 1.08)
a.set_title("Held-out test: verifier pass")
a.legend(fontsize=8)

a = ax[2]
ks = sorted(set(m["pref_acc_sft"]) | set(m["pref_acc_final"]))
x = range(len(ks))
a.bar([i - 0.2 for i in x], [m["pref_acc_sft"].get(k, 0) for k in ks], 0.38, color="#999", label="SFT")
a.bar([i + 0.2 for i in x], [m["pref_acc_final"].get(k, 0) for k in ks], 0.38, color="#2a9d55", label="best blend")
a.set_xticks(list(x))
a.set_xticklabels(ks, rotation=30, ha="right", fontsize=8)
a.set_ylim(0, 1.05)
a.set_title("Prefers faithful over corrupted")
a.legend(fontsize=8)

fig.suptitle(f"Generative step rewriter, {title}: {m['active_params']/1e6:.2f}M params "
             f"(~{m['int8_mb']} MB int8), best DPO weight {m['best_blend_dpo_weight']}", fontsize=11)
fig.tight_layout()
os.makedirs(os.path.dirname(png), exist_ok=True)
fig.savefig(png, dpi=110)
print(png)
