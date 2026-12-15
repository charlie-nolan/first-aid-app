"""Audio Ears for the harness (PC): a trained fasr / loopear run as the F2 stand-in.

    --ear run:firstaid2m     today's m model (M3 stand-in)
    --ear run:s3n-loop256x2x7  the looped Ear (M6)

The 64-value projection is fitted once on train clips (PCA of trunk frames) and cached next to the run
(<run>/s3n_proj.npz), so the Ear id, and therefore the bank, stays fixed across harness runs.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np

REPO = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO / "pipeline" / "speech"))
sys.path.insert(0, str(REPO / "experiments" / "s3native"))
WORK = Path(os.environ.get("WORK", "/mnt/data/first-aid-gpu"))


def load_wav(path) -> np.ndarray:
    import soundfile as sf
    x, sr = sf.read(str(path), dtype="float32")
    assert sr == 16000, (path, sr)
    return x if x.ndim == 1 else x.mean(1)


def make(run: str, train_wavs: list, n_fit: int = 300):
    import torch
    from fasr.data import G2P
    from loopear.model import make_model
    from .ear import TorchEar, fit_projection
    d = torch.load(WORK / "speech" / "runs" / run / "best.pt", map_location="cpu")
    m = make_model(d.get("size", "s")); m.load_compat(d["model"]); m.eval()
    cache = WORK / "speech" / "runs" / run / "s3n_proj.npz"
    if hasattr(m, "emb"):                     # the looped Ear already outputs 64 values: no projection
        return TorchEar(m, np.eye(64, dtype=np.float32), 1.0, G2P())
    if cache.exists():
        z = np.load(cache); proj, scale = z["proj"], float(z["scale"])
    else:
        tmp = TorchEar(m, np.eye(m.head.in_channels if hasattr(m.head, "in_channels") else 256, 64), 1.0)
        hs = [tmp.hidden(load_wav(w))[0] for w in train_wavs[:n_fit]]
        proj, scale = fit_projection(hs)
        np.savez(cache, proj=proj, scale=scale)
    return TorchEar(m, proj, scale, G2P())
