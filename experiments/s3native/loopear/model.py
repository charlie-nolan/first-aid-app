"""Looped (weight-tied) Ear: the S3-native step-1 experiment.

Same job and same interface as fasr.model.AcousticModel (log-mel in, 41-token CTC log-probs
out, causal, 20 ms frames), but the trunk is a few unique blocks run in a loop:

    stem -> [block_0 .. block_{U-1}] x L loops -> head

so the depth (and receptive field) matches m (14 block applications) while only U blocks
of weights exist. The point: all weights fit in the S3's internal SRAM (~3.8 GB/s) instead
of streaming ~1 MB from flash (~32 MB/s) every frame.

Each application of a shared block keeps its OWN BatchNorm (per-loop scale/shift + stats).
After BN folding that is only a per-channel requant scale and bias per loop (~2 KB per
application), while the big conv weights stay shared. This is the usual trick that lets
looped nets learn "where in the loop am I".

Early exit: the head can read the trunk after any full loop. Training adds a small CTC loss
at a few earlier exits, so the device can stop looping when the answer is already clear.

Size names: "loop<C>x<U>x<L>", e.g. "loop256x2x7" = 256 channels, 2 unique blocks, 7 loops.
"""
from __future__ import annotations

import re

import torch
import torch.nn as nn
import torch.nn.functional as F

from fasr.features import NMEL
from fasr.model import CausalConv
from fasr.phones import N_TOKENS

KERNEL = 15
EAR_OUT = 64


def parse_size(size: str) -> tuple[int, int, int]:
    m = re.fullmatch(r"loop(\d+)x(\d+)x(\d+)", size)
    if not m:
        raise ValueError(f"not a looped size: {size!r} (want loop<C>x<U>x<L>)")
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def is_looped(size: str) -> bool:
    return bool(re.fullmatch(r"loop\d+x\d+x\d+", size or ""))


class SharedBlock(nn.Module):
    """Weights of one block: depthwise (time) conv + pointwise conv. No BN here."""

    def __init__(self, c, k):
        super().__init__()
        self.dw = CausalConv(c, c, k, groups=c)
        self.pw = nn.Conv1d(c, c, 1, bias=False)


class LoopBN(nn.Module):
    """The per-application part of a block: its two BatchNorms."""

    def __init__(self, c):
        super().__init__()
        self.bn1 = nn.BatchNorm1d(c)
        self.bn2 = nn.BatchNorm1d(c)


class LoopedEar(nn.Module):
    """(B, T, 40) log-mel -> (B, T/2, 41) log-probs, like AcousticModel."""

    def __init__(self, size: str = "loop256x2x7", drop: float = 0.1):
        super().__init__()
        c, u, n_loops = parse_size(size)
        self.size, self.c, self.u, self.n_loops = size, c, u, n_loops
        self.register_buffer("mu", torch.zeros(NMEL))
        self.register_buffer("sd", torch.ones(NMEL))
        self.stem = CausalConv(NMEL, c, 5, stride=2)
        self.bn0 = nn.BatchNorm1d(c)
        self.shared = nn.ModuleList([SharedBlock(c, KERNEL) for _ in range(u)])
        self.norms = nn.ModuleList([LoopBN(c) for _ in range(u * n_loops)])
        self.drop = nn.Dropout(drop)
        self.head = nn.Conv1d(c, N_TOKENS, 1)
        self.emb = nn.Conv1d(c, EAR_OUT, 1)   # S3-native Ear output: 64 values per frame (F2 contract)
        n_apps = u * n_loops
        # same adaptation slots as AcousticModel (one per block application), identity by default
        self.register_buffer("film", torch.zeros(n_apps + 1, 2, c))
        self.register_buffer("head_bias", torch.zeros(N_TOKENS))
        self.exit_at = n_loops   # loops actually run at inference (early exit sets this lower)

    # --- trunk -----------------------------------------------------------------------------
    def _film(self, x, k):
        f = self.film[k]
        return x * (1 + f[0])[None, :, None] + f[1][None, :, None]

    def _block(self, x, app):
        blk, bn = self.shared[app % self.u], self.norms[app]
        y = F.relu(bn.bn1(blk.dw(x)))
        y = self.drop(bn.bn2(blk.pw(y)))
        return F.relu(x + y)

    def trunk(self, feats, user_mu=None, user_sd=None, exits=()):
        """Returns the final trunk output and {loop: output} for every loop number in exits."""
        mu = self.mu if user_mu is None else user_mu
        sd = self.sd if user_sd is None else user_sd
        x = ((feats - mu) / sd).transpose(1, 2)
        x = self._film(F.relu(self.bn0(self.stem(x))), 0)
        taps = {}
        app = 0
        for loop in range(1, self.exit_at + 1):
            for _ in range(self.u):
                x = self._film(self._block(x, app), app + 1)
                app += 1
            if loop in exits:
                taps[loop] = x
        return x, taps

    def features(self, feats, user_mu=None, user_sd=None):
        return self.trunk(feats, user_mu, user_sd)[0]

    def logp(self, x):
        y = self.head(x) + self.head_bias[None, :, None]
        return y.transpose(1, 2).log_softmax(-1)

    def forward(self, feats, user_mu=None, user_sd=None):
        return self.logp(self.features(feats, user_mu, user_sd))

    def embed(self, x):
        """Trunk output -> unit-norm 64-value frames [B, 64, T] (the device scales by EAR_NORM and rounds to int8)."""
        return F.normalize(self.emb(x), dim=1)

    def forward_exits(self, feats, exits):
        """Final log-probs plus log-probs at each earlier exit (training: auxiliary CTC)."""
        x, taps = self.trunk(feats, exits=tuple(exits))
        return self.logp(x), {k: self.logp(v) for k, v in taps.items()}

    # --- same helpers as AcousticModel -------------------------------------------------------
    def load_compat(self, state: dict):
        missing, unexpected = self.load_state_dict(state, strict=False)
        bad = [k for k in missing if k not in ("film", "head_bias", "word_table") and not k.startswith("emb.")]
        unexpected = [k for k in unexpected if k != "word_table"]   # training-only word table (train --spans)
        if bad or unexpected:
            raise RuntimeError(f"checkpoint mismatch: missing {bad}, unexpected {unexpected}")

    @staticmethod
    def out_len(n_frames):
        return (n_frames - 2) // 2 + 1

    def n_params(self):
        return sum(p.numel() for p in self.parameters())

    def budget(self) -> dict:
        """What the S3 would hold and do per 20 ms output frame (int8 weights, BN folded)."""
        c, u, n = self.c, self.u, self.n_loops
        stem_w = NMEL * c * 5
        blk_w = c * KERNEL + c * c
        head_w = c * EAR_OUT          # on the device only the 64-value output head runs (the CTC head is training-only)
        weights = stem_w + u * blk_w + head_w
        side = u * n * 2 * c * 4 + (c + EAR_OUT) * 4
        macs = stem_w + u * n * blk_w + head_w
        return {"weight_bytes_int8": weights, "per_loop_side_bytes": side, "sram_bytes": weights + side,
                "macs_per_frame": macs, "block_apps": u * n}


def make_model(size: str):
    """AcousticModel for the classic sizes, LoopedEar for loop sizes."""
    if is_looped(size):
        return LoopedEar(size)
    from fasr.model import AcousticModel
    return AcousticModel(size)
