"""Reference flow F1-F7 (Python). Integer math only where the device does integer math, so the C
engine (M4) can be bit-exact with this file. Every stage reports its MACs and bytes touched; those,
not Python wall time, are what the budgets in the plan are checked against.

    run = Flow(bank, Params()).run(frames)      # frames: int8[T, EAR_DIM] from any Ear
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from . import spec as S
from .bank import Bank, Card


@dataclass
class Params:
    """Every knob M3 sweeps on dev. Defaults are starting points, not tuned values."""
    life_margin: int = 0          # added to the bank's life threshold (negative = more sensitive)
    topk_frames: int = 3          # header score = mean of the best k frame scores (max over time, not clip average)
    topk_cards: int = S.TOPK_CARDS
    use_vq: bool = False          # listener reads codebook vectors (sound IDs) instead of raw frames
    word_margin: int = 0          # added to every word threshold
    repel_weight: float = 0.5
    hit_weight: float = 1.0
    header_weight: float = 0.3
    blank_bonus: float = 0.15
    open_margin: float = 0.25     # top pct - second pct needed to open without asking
    min_open: float = 0.45        # top pct needed to open
    temp: float = 1500.0          # Judge softmax temperature (score units)


@dataclass
class Result:
    life_hit: bool = False
    life_frame: int = -1
    life_card: int = -1
    sound_ids: list = field(default_factory=list)
    top8: list = field(default_factory=list)
    listener: list = field(default_factory=list)
    judge: list = field(default_factory=list)
    action: str = ""
    opened: int = -1
    question: int = -1
    blanks: dict = field(default_factory=dict)
    cost: list = field(default_factory=list)       # [(stage, macs, bytes)]


def dots(frames: np.ndarray, protos: np.ndarray) -> np.ndarray:
    """int32 [T, P] = int8 frames . int8 protos (ee.vmulas.s8 on the S3)."""
    return frames.astype(np.int32) @ protos.astype(np.int32).T


class Flow:
    def __init__(self, bank: Bank, p: Params | None = None):
        self.b, self.p = bank, p or Params()
        self.by_id = {c.card_id: c for c in bank.cards}

    # F1 life watchdog: every frame, never gated
    def life(self, x: np.ndarray, r: Result):
        lp = self.b.life_protos
        if len(lp) and len(x):
            m = dots(x, lp) - (np.array(self.b.life_thresh, np.int32)[None, :] + self.p.life_margin)   # margin [T, n]
            hit = np.nonzero((m >= 0).any(1))[0]
            if len(hit):
                k = int(np.argmax(m.max(0)))                 # strongest life word decides the card
                r.life_hit, r.life_frame, r.life_card = True, int(hit[0]), int(self.b.life_card[k])
        r.cost.append(("F1 life", len(x) * len(lp) * S.EAR_DIM, lp.nbytes))

    # F3 sound IDs
    def vq(self, x: np.ndarray, r: Result) -> np.ndarray:
        cb = self.b.codebook
        ids = np.argmax(dots(x, cb), 1)
        r.sound_ids = ids.tolist()
        r.cost.append(("F3 sound IDs", len(x) * len(cb) * S.EAR_DIM, cb.nbytes))
        return cb[ids]

    # F4 header index: every card, max over time (top-k frames), top 8 cards
    def index(self, x: np.ndarray, r: Result) -> list[tuple[int, int]]:
        k = self.p.topk_frames
        out = []
        for c in self.b.cards:
            if not len(c.header):
                out.append((c.card_id, -(1 << 30))); continue
            s = np.sort(dots(x, c.header).max(1))[::-1][:k]
            out.append((c.card_id, int(s.sum() // len(s)) + c.header_thresh))
        out.sort(key=lambda t: -t[1])
        r.top8 = out[:self.p.topk_cards]
        n = sum(len(c.header) for c in self.b.cards)
        r.cost.append(("F4 header index", len(x) * n * S.EAR_DIM, len(self.b.cards) * S.INDEX_ENTRY.size))
        return out

    # F6 card listener: closed vocab, blanks with zoom, repel
    def listen(self, x: np.ndarray, c: Card) -> dict:
        p = self.p
        allowed = (1 << len(c.words)) - 1
        hits, scores = {}, {}
        for i, w in enumerate(c.words):
            s = int(dots(x, w.protos).max())
            scores[w.word] = s
            if s >= w.thresh + p.word_margin:
                hits[i] = s - (w.thresh + p.word_margin)
        filled = {}
        for b in c.blanks:                          # fill in order; each fill zooms the vocab
            cand = [(hits[i], i) for i in b.legal if i in hits and allowed >> i & 1]
            if cand:
                _, i = max(cand)
                filled[b.blank_id] = c.words[i].word
                if b.zoom is not None:
                    life = sum(1 << j for j, w in enumerate(c.words) if w.flags & S.WORD_LIFE)
                    allowed &= sum(1 << j for j in b.zoom) | life
        hit_score = sum(v for i, v in hits.items() if allowed >> i & 1)
        repel = int(dots(x, c.repel).max()) if len(c.repel) else 0
        return {"card": c.card_id, "hits": [c.words[i].word for i in hits], "hit_score": hit_score,
                "repel": repel, "blanks": filled, "scores": scores}

    # F7 Judge: features -> calibrated % over the pulled cards; open / ask / tiles / life
    def judge(self, r: Result, heads: dict, lis: list[dict]):
        p = self.p
        raw = []
        for L in lis:
            c = self.by_id[L["card"]]
            f = (p.hit_weight * L["hit_score"] + p.header_weight * heads[c.card_id]
                 - p.repel_weight * max(0, L["repel"] - heads[c.card_id])
                 + p.blank_bonus * S.EAR_NORM ** 2 * len(L["blanks"]) / max(1, len(c.blanks)) + c.prior)
            raw.append(f)
        z = np.array(raw) / p.temp
        pct = np.exp(z - z.max()); pct /= pct.sum()
        order = np.argsort(-pct, kind="stable")
        r.judge = [(lis[i]["card"], float(pct[i])) for i in order[:3]]
        top, second = r.judge[0], (r.judge[1] if len(r.judge) > 1 else (None, 0.0))
        if r.life_hit:
            r.action, r.opened = "life", r.life_card
        elif self.by_id[top[0]].life:                  # a life card on top opens at once: never waits behind a question
            r.action, r.opened = "open", top[0]
        elif top[1] >= p.min_open and top[1] - second[1] >= p.open_margin:
            r.action, r.opened = "open", top[0]
        elif top[1] >= p.min_open:
            c = self.by_id[top[0]]
            L = next(l for l in lis if l["card"] == top[0])
            empty = [b for b in c.blanks if b.blank_id not in L["blanks"] and b.question != 0xFF]
            if empty:
                r.action, r.opened, r.question = "ask", top[0], empty[0].question
            else:
                r.action = "tiles"
        else:
            r.action = "tiles"
        if r.opened >= 0:
            r.blanks = next(l["blanks"] for l in lis if l["card"] == r.opened)

    def run(self, frames: np.ndarray) -> Result:
        r = Result()
        x = frames.astype(np.int8)
        self.life(x, r)
        xq = self.vq(x, r)
        xl = xq if self.p.use_vq else x
        heads = dict(self.index(x, r))
        pulled = [self.by_id[cid] for cid, _ in r.top8]
        if r.life_hit and self.by_id[r.life_card] not in pulled:   # the life card is always pulled (never gated)
            pulled.append(self.by_id[r.life_card])
        lis = [self.listen(xl, c) for c in pulled]
        r.listener = [{k: v for k, v in L.items() if k != "scores"} for L in lis]
        macs = sum(len(x) * (sum(len(w.protos) for w in c.words) + len(c.repel)) * S.EAR_DIM for c in pulled)
        r.cost.append(("F6 listeners", macs, 0))
        self.judge(r, heads, lis)
        r.cost.append(("F7 Judge", 20 * len(lis), 0))
        return r
