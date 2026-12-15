"""F2 Ear stand-ins: anything that turns an utterance into int8[T, EAR_DIM] frames (+ word spans).

The flow only ever sees `Ear.frames(...)` -> (frames int8[T, 64], spans [(word, t0, t1)]), so the real
looped Ear drops in later without touching F3-F9.

* TextEar  - no audio. Builds frames from the words of a sentence: each word is a run of frames whose
             vectors are sums of letter-bigram vectors, so words that share letters sound alike
             (burn / burned, cut / gut). Noise and silence frames on top. For plumbing and logic tests.
* TorchEar - a trained fasr / loopear run (today's m model = the stand-in for M3). Frames = the trunk's
             hidden state projected to 64 values by a fixed matrix (PCA fitted on train frames) and
             quantized to int8. Word spans come from CTC forced alignment of the known words.
"""
from __future__ import annotations

import hashlib
import zlib

import numpy as np

from .spec import EAR_DIM, EAR_NORM


def ear_id(blob: bytes) -> int:
    return zlib.crc32(blob) & 0xFFFFFFFF


def quantize(x: np.ndarray, scale: float | None = None) -> np.ndarray:
    """Ear output contract: each frame scaled to L2 norm EAR_NORM, then int8 (scale is ignored, kept for API)."""
    n = np.linalg.norm(x, axis=-1, keepdims=True) + 1e-9
    return np.clip(np.round(x / n * EAR_NORM), -127, 127).astype(np.int8)


class TextEar:
    """Deterministic, audio-free stand-in. `noise` = std of per-frame noise relative to a word vector."""

    def __init__(self, noise: float = 0.35, frames_per_char: float = 1.0, seed: int = 0):
        self.noise, self.fpc, self.seed = noise, frames_per_char, seed
        self.id = ear_id(f"text:{noise}:{frames_per_char}:{seed}".encode())
        self._cache: dict[str, np.ndarray] = {}

    def _vec(self, key: str) -> np.ndarray:
        if key not in self._cache:
            h = int.from_bytes(hashlib.sha256(f"{self.seed}:{key}".encode()).digest()[:8], "little")
            self._cache[key] = np.random.default_rng(h).standard_normal(EAR_DIM)
        return self._cache[key]

    def word_vec(self, w: str) -> np.ndarray:
        g = f"^{w}$"
        v = sum(self._vec(g[i:i + 2]) for i in range(len(g) - 1))
        return v / np.linalg.norm(v)

    def frames(self, text: str, seed: int = 0):
        rng = np.random.default_rng(seed)
        out, spans, t = [], [], 0
        sil = lambda n: [rng.standard_normal(EAR_DIM) * self.noise * 0.5 for _ in range(n)]
        out += sil(3); t += 3
        for w in text.lower().split():
            n = max(3, int(round(len(w) * self.fpc)) + int(rng.integers(0, 3)))
            base = self.word_vec(w)
            for _ in range(n):
                out.append(base + rng.standard_normal(EAR_DIM) * self.noise / np.sqrt(EAR_DIM) * 4)
            spans.append((w, t, t + n)); t += n
            k = int(rng.integers(1, 3)); out += sil(k); t += k
        out += sil(3)
        x = np.stack(out)
        return quantize(x, 1.0 / 48), spans


class TorchEar:
    """A trained fasr / loopear run. `proj` [C, 64] and `scale` are fitted once (fit_projection) and saved."""

    def __init__(self, model, proj: np.ndarray, scale: float, g2p=None):
        import torch
        self.torch, self.m, self.proj, self.scale, self.g2p = torch, model.eval(), proj.astype(np.float32), scale, g2p
        self.id = ear_id(proj.tobytes() + np.float32(scale).tobytes() +
                         b"".join(p.detach().cpu().numpy().tobytes() for p in model.parameters()))

    def hidden(self, wav: np.ndarray):
        from fasr.features import logmel_torch
        t = self.torch
        with t.no_grad():
            f = logmel_torch(t.from_numpy(wav).float()[None])
            x = self.m.features(f)                     # [1, C, T] trunk output (fasr and loopear alike)
            lp = self.m.logp(x) if hasattr(self.m, "emb") else self.m(f)   # [1, T, tokens] (CTC head)
            h = self.m.embed(x) if hasattr(self.m, "emb") else x          # looped Ear: its own 64-value output
        h = h[0].cpu().numpy()                          # [C, T] channel-major
        return h.T, lp[0].cpu().numpy()                 # [T, C], [T, tokens]

    def frames(self, wav: np.ndarray, text: str | None = None, seed: int = 0):
        h, lp = self.hidden(wav)
        x = quantize(h @ self.proj, self.scale)
        spans = word_spans(lp, text, self.g2p) if text and self.g2p else []
        return x, spans


def fit_projection(hiddens: list[np.ndarray], dim: int = EAR_DIM):
    """PCA of trunk frames -> proj [C, dim] and an int8 scale covering 99.9% of values."""
    H = np.concatenate(hiddens)
    mu = H.mean(0)
    _, _, vt = np.linalg.svd(H - mu, full_matrices=False)
    proj = vt[:dim].T
    y = (H - mu) @ proj
    scale = float(np.quantile(np.abs(y), 0.999) / 127)
    return proj, scale


def word_spans(logp: np.ndarray, text: str, g2p):
    """Word frame spans from CTC forced alignment (fasr.adapt.ctc_align); SEP tokens split the words."""
    from fasr.adapt import ctc_align
    from fasr.phones import BLANK, SEP
    words = text.lower().split()
    y = g2p.targets(text)
    if not y:
        return []
    path = ctc_align(logp, y)
    if path is None:
        return []
    spans, wi, t0, inword = [], 0, None, False
    for t, tok in enumerate(path):
        if tok == SEP:
            if inword and wi < len(words):
                spans.append((words[wi], t0, t)); wi += 1
            inword = False
        elif tok != BLANK and not inword:
            inword, t0 = True, t
    if inword and wi < len(words):
        spans.append((words[wi], t0, len(path)))
    return spans
