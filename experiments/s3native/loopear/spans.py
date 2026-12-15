"""Word frame spans for the in-flow word loss: CTC forced alignment with a trained teacher (firstaid2m).

    PYTHONPATH=pipeline/speech:experiments/s3native python -m loopear.spans --teacher firstaid2m \
        --manifest $W/scen/scenarios.jsonl --manifest $SP/me_dev/train.jsonl --out $W/spans.jsonl

Spans are in Ear frames (20 ms), the same clock as the student. Clips that fail to align are skipped.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import torch

from fasr.data import G2P

from framework.ear import word_spans
from framework.pc_ear import load_wav
from .model import make_model

WORK = Path(os.environ.get("WORK", "/mnt/data/first-aid-gpu"))


def main(argv=None):
    ap = argparse.ArgumentParser(prog="loopear.spans")
    ap.add_argument("--teacher", default="firstaid2m")
    ap.add_argument("--manifest", type=Path, action="append", required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--cpu", action="store_true")
    a = ap.parse_args(argv)
    dev = torch.device("cpu" if a.cpu or not torch.cuda.is_available() else "cuda")
    d = torch.load(WORK / "speech" / "runs" / a.teacher / "best.pt", map_location=dev)
    m = make_model(d.get("size", "s")); m.load_compat(d["model"]); m.to(dev).eval()
    from fasr.features import logmel_torch
    g2p = G2P()
    done = {json.loads(l)["wav"] for l in a.out.read_text().splitlines()} if a.out.exists() else set()
    n = bad = 0
    with a.out.open("a") as f:
        for man in a.manifest:
            for line in man.read_text().splitlines():
                if not line.strip():
                    continue
                r = json.loads(line)
                wav = Path(r["wav"]) if Path(r["wav"]).is_absolute() else man.parent / r["wav"]
                if str(wav) in done:
                    continue
                with torch.no_grad():
                    lp = m(logmel_torch(torch.from_numpy(load_wav(wav)).float()[None].to(dev)))[0].cpu().numpy()
                sp = word_spans(lp, r["text"], g2p)
                if not sp:
                    bad += 1; continue
                f.write(json.dumps({"wav": str(wav), "spans": sp}) + "\n"); n += 1
    print(f"spans: {n} new clips, {bad} failed to align -> {a.out}")


if __name__ == "__main__":
    main()
