"""The harness: run scenarios through the whole flow, log every stage, score it, draw the scoreboard.

    PYTHONPATH=experiments/s3native python -m framework.harness --ear text --out /tmp/s3n_m1

Scenarios are JSON lines {id, card, text, blanks:{name: word}, split, wav?}. `--scenarios` reads a
file (the scenario factory, M2, writes them); without it a toy template set is generated so the flow
can be exercised end to end anywhere. The same code scores the stand-in Ear (M3), the real Ear (M6)
and the 120 held-out clips (test split only, never counted or tuned on).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np

from . import spec as S
from .bank import Bank
from .count import build, load_conditions
from .ear import TextEar
from .flow import Flow, Params

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
CONDITIONS = HERE / "data" / "conditions_public.yaml"
SECTIONS = REPO / "pipeline/plb/build/extract/ATP4-02.11/sections.json"

FILLERS = ["i think", "help", "oh no", "um", "please", "i", "my friend", "we", "he", "she", "it", "really", "so"]


def toy_scenarios(conds: list[dict], n: int = 40, seed: int = 0) -> list[dict]:
    """Placeholder for the M2 factory: random mixes of a card's words, blank values and fillers."""
    rng = random.Random(seed)
    out = []
    for c in conds:
        for k in range(n):
            words = rng.sample(c["words"], k=min(len(c["words"]), rng.randint(2, 4)))
            blanks = {b: rng.choice(v) for b, v in c.get("blanks", {}).items() if rng.random() < 0.7}
            toks = words + list(blanks.values()) + rng.sample(FILLERS, 2)
            rng.shuffle(toks)
            split = "train" if k < n * 0.6 else ("dev" if k < n * 0.8 else "test")
            out.append({"id": f"toy-{c['id']}-{k}", "card": c["id"], "text": " ".join(toks), "blanks": blanks, "split": split})
    return out


def score(runs: list[dict], conds: list[dict]) -> dict:
    life_ids = {c["id"] for c in conds if c.get("life")}
    n = len(runs)
    if not n:
        return {}
    top1 = sum(r["judge"][0][0] == r["card"] for r in runs) / n
    top3 = sum(r["card"] in [c for c, _ in r["judge"]] for r in runs) / n
    in8 = sum(r["card"] in [c for c, _ in r["top8"]] for r in runs) / n
    opened = [r for r in runs if r["action"] in ("open", "life", "ask")]
    wrong_open = sum(r["opened"] != r["card"] for r in opened) / n
    life_runs = [r for r in runs if r["card"] in life_ids]
    life_ok = sum(r["action"] in ("life", "open") and r["opened"] == r["card"] for r in life_runs) / max(1, len(life_runs))
    life_false = sum(r["action"] == "life" for r in runs if r["card"] not in life_ids) / max(1, n - len(life_runs))
    bl_tot = sum(len(r["truth_blanks"]) for r in runs if r["opened"] == r["card"])
    bl_ok = sum(sum(r["blanks"].get(str(k), r["blanks"].get(k)) == v for k, v in r["truth_blanks_ids"].items())
                for r in runs if r["opened"] == r["card"])
    acts = {a: sum(r["action"] == a for r in runs) / n for a in ("life", "open", "ask", "tiles")}
    cost = {}
    for r in runs:
        for st, m, b in r["cost"]:
            cost.setdefault(st, []).append(m)
    return {"n": n, "top1": top1, "top3": top3, "right_in_top8": in8, "wrong_open": wrong_open,
            "life_on_sentence1": life_ok, "life_false_alarm": life_false,
            "blank_acc": bl_ok / bl_tot if bl_tot else None, "actions": acts,
            "macs_per_utt": {k: int(np.mean(v)) for k, v in cost.items()}}


def draw(board: dict, out: Path, title: str):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    rows = [("Life card on sentence 1", "life_on_sentence1", "100%"), ("Right card top 1", "top1", "70-80%"),
            ("Right card in top 3", "top3", ">= Pass 1"), ("Right card in top 8 (index)", "right_in_top8", ">= 98%"),
            ("Wrong card opened", "wrong_open", "~0"), ("Life false alarm", "life_false_alarm", "low"),
            ("Blank fill accuracy", "blank_acc", "report")]
    fig, ax = plt.subplots(figsize=(8, 4.2), dpi=150)
    ax.axis("off")
    ax.set_title(title, loc="left", fontsize=11, fontweight="bold")
    cells = []
    for split, b in board.items():
        if not b:
            continue
        for label, k, tgt in rows:
            v = b.get(k)
            cells.append([split, label, "-" if v is None else f"{100 * v:.1f}%", tgt])
    t = ax.table(cellText=cells, colLabels=["split", "measure", "value", "target"], loc="upper left",
                 colWidths=[0.1, 0.45, 0.15, 0.15])
    t.auto_set_font_size(False); t.set_fontsize(8); t.scale(1, 1.15)
    fig.tight_layout()
    fig.savefig(out); plt.close(fig)


def run(ear, scenarios: list[dict], conds: list[dict], params: Params, out: Path, label: str, bank_path: Path | None = None):
    out.mkdir(parents=True, exist_ok=True)
    utts = []
    for s in scenarios:
        if isinstance(ear, TextEar):
            x, spans = ear.frames(s["text"], seed=int(hashlib.sha1(s["id"].encode()).hexdigest()[:4], 16))
        else:
            from .pc_ear import load_wav
            x, spans = ear.frames(load_wav(s["wav"]), s["text"])
            if s["split"] == "train" and not spans:
                continue                                   # alignment failed: can't count this clip
        utts.append({**s, "frames": x, "spans": spans})
    train = [u for u in utts if u["split"] == "train"]
    t0 = time.time()
    bank = build(conds, train, ear.id, SECTIONS if SECTIONS.exists() else None)
    blob = bank.to_bytes()
    bank = Bank.from_bytes(blob)                      # the flow always runs on what was written to flash
    (out / "bank.s3nb").write_bytes(blob)
    flow = Flow(bank, params)
    names = {c["id"]: c["name"] for c in conds}
    bid = {"body_part": 1, "side": 2, "situation": 3}
    logs, board = [], {}
    with open(out / "runs.jsonl", "w") as f:
        for u in utts:
            if u["split"] == "train":
                continue
            r = flow.run(u["frames"])
            row = {"clip": u["id"], "split": u["split"], "card": u["card"], "truth_blanks": u.get("blanks", {}),
                   "truth_blanks_ids": {bid[k]: v for k, v in u.get("blanks", {}).items() if k in bid},
                   "ear_frames": len(u["frames"]), **asdict(r)}
            row.pop("sound_ids")
            f.write(json.dumps(row) + "\n")
            logs.append(row)
    for split in ("dev", "test"):
        board[split] = score([r for r in logs if r["split"] == split], conds)
    budget = {"bank_bytes": len(blob), "index_sram_b": len(bank.cards) * S.INDEX_ENTRY.size,
              "codebook_b": S.CODEBOOK_K * S.EAR_DIM, "ring_b": S.RING_FRAMES * S.EAR_DIM,
              "record_bytes_max": max(len(bank._record(c, {w: i for i, w in enumerate(bank.word_table())})) for c in bank.cards),
              "build_s": round(time.time() - t0, 2)}
    res = {"label": label, "ear_id": ear.id, "params": asdict(params), "board": board, "budget": budget,
           "cards": names}
    (out / "scoreboard.json").write_text(json.dumps(res, indent=1))
    draw(board, out / f"{time.strftime('%Y-%m-%d')}_s3n-flow_{label}.png", f"S3-native flow scoreboard: {label}")
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(prog="framework.harness")
    ap.add_argument("--ear", default="text", help="text | run:<fasr or loopear run> (PC)")
    ap.add_argument("--scenarios", type=Path)
    ap.add_argument("--conditions", type=Path, default=CONDITIONS)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--label", default="run1_test1")
    ap.add_argument("--noise", type=float, default=0.35)
    ap.add_argument("--params", help="JSON of Params overrides")
    a = ap.parse_args(argv)
    conds = load_conditions(a.conditions)
    sc = [json.loads(l) for l in a.scenarios.read_text().splitlines() if l.strip()] if a.scenarios else toy_scenarios(conds)
    if a.ear == "text":
        ear = TextEar(noise=a.noise)
    else:
        from .pc_ear import make
        ear = make(a.ear.split(":", 1)[1], [s["wav"] for s in sc if s["split"] == "train"])
    p = Params(**json.loads(a.params)) if a.params else Params()
    res = run(ear, sc, conds, p, a.out, a.label)
    print(json.dumps({k: res[k] for k in ("board", "budget")}, indent=1))


if __name__ == "__main__":
    main()
