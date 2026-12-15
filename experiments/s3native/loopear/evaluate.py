"""Score looped Ears with the exact same `fasr evaluate` as the baseline m model.

    PYTHONPATH=pipeline/speech:experiments/s3native python -m loopear.evaluate --run s3n-loop256x2x7 \
        [--exit 5] --set $WORK/speech/me_dev/eval.jsonl --set $WORK/speech/tts/eval.jsonl

--exit K stops the loop after K loops (early exit). Results go to runs/<run>@exitK/eval.json,
so every exit depth keeps its own report. Without --exit the full loop count is used and the
report is runs/<run>/eval.json, exactly where fasr evaluate puts the baseline's.
"""
from __future__ import annotations

import argparse
import shutil
import sys

import torch

import fasr.evaluate as fe

from .model import LoopedEar, make_model


def main(argv=None):
    ap = argparse.ArgumentParser(prog="loopear.evaluate", add_help=False)
    ap.add_argument("--run", required=True)
    ap.add_argument("--exit", type=int, default=0)
    a, rest = ap.parse_known_args(argv)
    run = a.run
    if a.exit:
        src, dst = fe.WORK / "speech" / "runs" / a.run, fe.WORK / "speech" / "runs" / f"{a.run}@exit{a.exit}"
        dst.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / "best.pt", dst / "best.pt")
        run = dst.name

    def load_model(run_name: str, which: str = "best.pt"):
        d = torch.load(fe.WORK / "speech" / "runs" / run_name / which, map_location="cpu")
        m = make_model(d.get("size", "s"))
        m.load_compat(d["model"])
        if a.exit and isinstance(m, LoopedEar):
            m.exit_at = a.exit
        return m.eval()

    fe.load_model = load_model
    return fe.main(["--run", run] + rest)


if __name__ == "__main__":
    sys.exit(main())
