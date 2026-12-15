"""ctypes binding of the C engine (engine/libs3n.so) so the harness and tests can run the device code."""
from __future__ import annotations

import ctypes as C
import subprocess
from pathlib import Path

import numpy as np

from . import spec as S
from .flow import Params

ENGINE = Path(__file__).resolve().parents[1] / "engine"
ACTIONS = {0: "tiles", 1: "open", 2: "ask", 3: "life"}
MAXP = S.TOPK_CARDS + 8


class CParams(C.Structure):
    _fields_ = [(n, C.c_int32) for n in ("life_margin", "topk_frames", "topk_cards", "use_vq", "word_margin")] + \
               [(n, C.c_double) for n in ("repel_weight", "hit_weight", "header_weight", "blank_bonus", "open_margin", "min_open", "temp")]


class CResult(C.Structure):
    _fields_ = [("life_hit", C.c_int32), ("life_frame", C.c_int32), ("life_card", C.c_int32),
                ("n_top", C.c_int32), ("top_card", C.c_int32 * S.TOPK_CARDS), ("top_score", C.c_int32 * S.TOPK_CARDS),
                ("n_pulled", C.c_int32), ("pull_card", C.c_int32 * MAXP), ("hit_score", C.c_int32 * MAXP), ("repel", C.c_int32 * MAXP),
                ("n_judge", C.c_int32), ("judge_card", C.c_int32 * 3), ("judge_pct", C.c_double * 3),
                ("action", C.c_int32), ("opened", C.c_int32), ("question", C.c_int32),
                ("n_blanks", C.c_int32), ("blank_id", C.c_int32 * 8), ("blank_word", C.c_int32 * 8),
                ("macs", C.c_int64 * 5)]


class CBank(C.Structure):
    _fields_ = [(n, C.c_void_p) for n in ("buf", "h", "idx", "codebook", "life", "life_ent", "life_protos")]


def build() -> Path:
    subprocess.run(["make", "-s", "-C", str(ENGINE)], check=True)
    return ENGINE / "libs3n.so"


class Engine:
    def __init__(self, blob: bytes, words: list[str]):
        self.lib = C.CDLL(str(build()))
        self.blob = C.create_string_buffer(blob, len(blob))
        self.bank = CBank()
        rc = self.lib.s3n_bank_open(C.byref(self.bank), self.blob, C.c_uint32(len(blob)))
        if rc:
            raise ValueError(f"s3n_bank_open: {rc}")
        self.words = words

    def run(self, frames: np.ndarray, p: Params) -> dict:
        cp = CParams(p.life_margin, p.topk_frames, p.topk_cards, int(p.use_vq), p.word_margin,
                     p.repel_weight, p.hit_weight, p.header_weight, p.blank_bonus, p.open_margin, p.min_open, p.temp)
        x = np.ascontiguousarray(frames, np.int8)
        scratch = (C.c_int32 * (2 * len(x) + 8))()
        r = CResult()
        self.lib.s3n_run(C.byref(self.bank), C.byref(cp), x.ctypes.data_as(C.c_void_p), C.c_int32(len(x)), scratch, C.byref(r))
        return {"life_hit": bool(r.life_hit), "life_frame": r.life_frame, "life_card": r.life_card,
                "top8": [(r.top_card[i], r.top_score[i]) for i in range(r.n_top)],
                "listener": [(r.pull_card[i], r.hit_score[i], r.repel[i]) for i in range(r.n_pulled)],
                "judge": [(r.judge_card[i], r.judge_pct[i]) for i in range(r.n_judge)],
                "action": ACTIONS[r.action], "opened": r.opened, "question": r.question,
                "blanks": {r.blank_id[i]: self.words[r.blank_word[i]] for i in range(r.n_blanks)},
                "macs": list(r.macs)}
