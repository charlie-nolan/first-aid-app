"""M3: tune the flow on DEV with a frozen Ear. Ear frames are computed once and cached; each config
recounts the bank (cheap) and reruns the flow. The best config on dev is then scored ONCE on test.

    python -m framework.sweep --ear run:firstaid2m --scenarios $W/scen/scenarios.jsonl --out $W/s3n/m3

Objective (dev): life card on sentence 1 first (it must not drop), then top 1, then top 3, minus
2 x wrong-card opens. Life false alarms are reported, not optimized away (life words stay sensitive).
"""
from __future__ import annotations

import argparse
import itertools
import json
import time
from dataclasses import asdict, replace
from pathlib import Path

import numpy as np

from .bank import Bank
from .count import build, load_conditions
from .flow import Flow, Params
from .harness import CONDITIONS, SECTIONS, draw, score, toy_scenarios

GRID = {
    "count.protos_per_word": [1, 2, 4],
    "count.n_repel": [0, 4, 8],
    "flow.topk_frames": [1, 3, 6],
    "flow.use_vq": [False, True],
    "flow.word_margin": [-800, 0, 800],
    "flow.repel_weight": [0.0, 0.5, 1.0],
    "flow.open_margin": [0.15, 0.25, 0.4],
}


def objective(b: dict) -> tuple:
    return (round(b["life_on_sentence1"], 3), b["top1"] + 0.5 * b["top3"] - 2 * b["wrong_open"])


def frames_for(ear, scen: list[dict], cache: Path) -> list[dict]:
    if cache.exists():
        z = np.load(cache, allow_pickle=True)
        return list(z["utts"])
    from .ear import TextEar
    utts = []
    for s in scen:
        if isinstance(ear, TextEar):
            import hashlib
            x, sp = ear.frames(s["text"], seed=int(hashlib.sha1(s["id"].encode()).hexdigest()[:4], 16))
        else:
            from .pc_ear import load_wav
            x, sp = ear.frames(load_wav(s["wav"]), s["text"])
        if s["split"] == "train" and not sp:
            continue
        utts.append({**s, "frames": x, "spans": sp})
    np.savez_compressed(cache, utts=np.array(utts, dtype=object), ear_id=ear.id)
    return utts


def evaluate(conds, utts, ear_id, cp: dict, fp: Params, split: str):
    train = [u for u in utts if u["split"] == "train"]
    bank = Bank.from_bytes(build(conds, train, ear_id, SECTIONS if SECTIONS.exists() else None, **cp).to_bytes())
    f = Flow(bank, fp)
    bid = {"body_part": 1, "side": 2, "situation": 3}
    rows = []
    for u in utts:
        if u["split"] != split:
            continue
        r = asdict(f.run(u["frames"]))
        r.update(card=u["card"], truth_blanks=u.get("blanks", {}),
                 truth_blanks_ids={bid[k]: v for k, v in u.get("blanks", {}).items() if k in bid})
        rows.append(r)
    return score(rows, conds)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="framework.sweep")
    ap.add_argument("--ear", default="text")
    ap.add_argument("--scenarios", type=Path)
    ap.add_argument("--conditions", type=Path, default=CONDITIONS)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--max-configs", type=int, default=300, help="random subset of the grid")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args(argv)
    a.out.mkdir(parents=True, exist_ok=True)
    conds = load_conditions(a.conditions)
    scen = [json.loads(l) for l in a.scenarios.read_text().splitlines() if l.strip()] if a.scenarios else toy_scenarios(conds)
    if a.ear == "text":
        from .ear import TextEar
        ear = TextEar()
    else:
        from .pc_ear import make
        ear = make(a.ear.split(":", 1)[1], [s["wav"] for s in scen if s["split"] == "train"])
    utts = frames_for(ear, scen, a.out / f"frames_{ear.id:08x}.npz")
    keys = list(GRID)
    combos = list(itertools.product(*GRID.values()))
    rng = np.random.default_rng(a.seed)
    if len(combos) > a.max_configs:
        combos = [combos[i] for i in rng.choice(len(combos), a.max_configs, replace=False)]
    results = []
    t0 = time.time()
    for i, vals in enumerate(combos):
        cfg = dict(zip(keys, vals))
        cp = {k.split(".", 1)[1]: v for k, v in cfg.items() if k.startswith("count.")}
        fp = replace(Params(), **{k.split(".", 1)[1]: v for k, v in cfg.items() if k.startswith("flow.")})
        b = evaluate(conds, utts, ear.id, cp, fp, "dev")
        results.append({"cfg": cfg, "dev": b})
        if i % 20 == 0:
            print(f"{i}/{len(combos)} {time.time() - t0:.0f}s best so far {max(objective(r['dev']) for r in results)}", flush=True)
    results.sort(key=lambda r: objective(r["dev"]), reverse=True)
    best = results[0]
    cp = {k.split(".", 1)[1]: v for k, v in best["cfg"].items() if k.startswith("count.")}
    fp = replace(Params(), **{k.split(".", 1)[1]: v for k, v in best["cfg"].items() if k.startswith("flow.")})
    base = evaluate(conds, utts, ear.id, {}, Params(), "dev")
    test = evaluate(conds, utts, ear.id, cp, fp, "test")       # scored once, after picking on dev
    out = {"ear": a.ear, "ear_id": ear.id, "n_configs": len(results), "default_dev": base, "best": best,
           "best_test": test, "top10": results[:10]}
    (a.out / "sweep.json").write_text(json.dumps(out, indent=1))
    label = f"m3-{a.ear.replace(':', '-')}_run1_test1"
    draw({"dev (default)": base, "dev (best)": best["dev"], "test (best)": test}, a.out / f"{time.strftime('%Y-%m-%d')}_s3n-sweep_{label}.png",
         f"S3-native flow sweep: {a.ear}, {len(results)} configs")
    print(json.dumps({"best_cfg": best["cfg"], "dev": best["dev"], "test": test}, indent=1))


if __name__ == "__main__":
    main()
