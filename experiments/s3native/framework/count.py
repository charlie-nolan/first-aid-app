"""Build a bank by COUNTING frozen-Ear outputs on train flow runs (no gradient, no GPU).

Input: conditions (yaml) + utterances [{card, text, blanks, frames int8[T,64], spans [(word,t0,t1)]}].
Output: a Bank with codebook, per-card header prototypes, per-word prototypes and thresholds, repel
prototypes (look-alike words from other cards), life prototypes, blanks/zoom masks, questions, content.
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import yaml

from . import spec as S
from .bank import Bank, Blank, Card, Question, Word

LIFE_WORDS = {"bleeding", "spurting", "pouring", "gushing", "not", "breathing", "breathe", "unconscious",
              "unresponsive", "collapsed", "pulse", "choking"}
BLANK_IDS = {"body_part": 1, "side": 2, "situation": 3}


def kmeans(x: np.ndarray, k: int, iters: int = 20, seed: int = 0) -> np.ndarray:
    x = x.astype(np.float32)
    k = min(k, len(x))
    rng = np.random.default_rng(seed)
    c = x[rng.choice(len(x), k, replace=False)]
    for _ in range(iters):
        a = np.argmax(x @ c.T - 0.5 * (c * c).sum(1), 1)
        for j in range(k):
            m = x[a == j]
            if len(m):
                c[j] = m.mean(0)
    return c


def to_proto(v: np.ndarray) -> np.ndarray:
    """Prototype contract: same norm as an Ear frame (EAR_NORM), int8."""
    v = np.atleast_2d(v).astype(np.float32)
    v = v / (np.linalg.norm(v, axis=1, keepdims=True) + 1e-9) * S.EAR_NORM
    return np.clip(np.round(v), -127, 127).astype(np.int8)


def maxdot(frames: np.ndarray, protos: np.ndarray) -> int:
    if len(protos) == 0 or len(frames) == 0:
        return -(1 << 30)
    return int((frames.astype(np.int32) @ protos.astype(np.int32).T).max())


def load_conditions(path: Path) -> list[dict]:
    return yaml.safe_load(Path(path).read_text())["conditions"]


def load_sections(path: Path) -> dict:
    return {s["para"]: s for s in json.loads(Path(path).read_text())}


def build(conditions: list[dict], utts: list[dict], ear_id: int, sections_json: Path | None = None,
          protos_per_word: int = 2, header_protos: int = S.INDEX_PROTOS, n_repel: int = 4,
          codebook_k: int = S.CODEBOOK_K, cite: str = "ATP 4-02.11") -> Bank:
    # word frames, pooled across cards (a word sounds the same on every card), and per-card frames
    wf: dict[str, list[np.ndarray]] = {}
    card_frames: dict[int, list[np.ndarray]] = {}
    for u in utts:
        for w, t0, t1 in u["spans"]:
            seg = u["frames"][t0:t1]
            wf.setdefault(w, []).append(seg)
            card_frames.setdefault(u["card"], []).append(seg)
    allf = np.concatenate([u["frames"] for u in utts])
    codebook = to_proto(kmeans(allf, codebook_k, iters=10))

    wproto = {w: to_proto(kmeans(np.concatenate(segs), protos_per_word)) for w, segs in wf.items()}

    # threshold per word: midway between its own hits and the best score it gets on utterances without it
    def thresh(w: str) -> int:
        pos = [maxdot(seg, wproto[w]) for seg in wf[w]]
        neg = [maxdot(np.concatenate([u["frames"][a:b] for x, a, b in u["spans"] if x != w] or [u["frames"][:0]]), wproto[w])
               for u in utts if w not in u["text"].lower().split()][:400]
        p = np.median(pos) if pos else S.EAR_NORM ** 2
        n = np.quantile(neg, 0.95) if neg else 0
        return int((p + n) / 2)

    secs = load_sections(sections_json) if sections_json else {}
    sections, sec_no = [], {}

    def section(para: str) -> int:
        if para not in sec_no:
            sec_no[para] = len(sections)
            sections.append((secs.get(para, {}).get("text", f"[{para}]"), 0))
        return sec_no[para]

    cards = []
    for c in conditions:
        vocab = list(dict.fromkeys(c["words"] + [w for b in c.get("blanks", {}).values() for w in b]))
        vocab = [w for w in vocab if w in wproto][:S.CARD_VOCAB_MAX]   # only words the Ear has heard
        words = [Word(w, wproto[w], thresh(w), S.WORD_LIFE if w in LIFE_WORDS else 0) for w in vocab]
        idx = {w: i for i, w in enumerate(vocab)}
        blanks, questions = [], []
        for name, legal in c.get("blanks", {}).items():
            li = [idx[w] for w in legal if w in idx]
            if not li:
                continue
            q = len(questions)
            questions.append(Question(stem_sec=0xFFFF, blank=len(blanks), tiles=li[:8]))
            blanks.append(Blank(BLANK_IDS.get(name, 9), name, li, None, q, required=False))
        # header prototypes: the card's own condition words (not blank values), clustered
        own = set(c["words"])
        hf = [seg for u in utts if u["card"] == c["id"] for w, a, b in u["spans"] if w in own for seg in [u["frames"][a:b]]]
        header = to_proto(kmeans(np.concatenate(hf), header_protos)) if hf else np.zeros((0, S.EAR_DIM), np.int8)
        role = {r: section(paras[0]) for r, paras in c.get("sections", {}).items() if paras}
        cards.append(Card(c["id"], c["name"], (S.CARD_LIFE if c.get("life") else 0), 3 if c.get("life") else 1, 0,
                          header, 0, words, np.zeros((0, S.EAR_DIM), np.int8), blanks, questions, 0, role))
    # repel: for each card, the closest-sounding words that are NOT in its vocab but ARE on other cards
    allw = {w.word: w.protos for cd in cards for w in cd.words}
    for cd in cards:
        mine = set(cd.vocab())
        own = np.concatenate([w.protos for w in cd.words]).astype(np.int32)
        cand = sorted(((int((own @ p.astype(np.int32).T).max()), w) for w, p in allw.items() if w not in mine), reverse=True)
        cd.repel = np.concatenate([allw[w][:1] for _, w in cand[:n_repel]]) if cand and n_repel else cd.repel
    # life watchdog: every prototype of every life word, its own threshold, and the life card it opens
    life, lth, lcard = [], [], []
    for w in sorted(LIFE_WORDS):
        owner = next((c["id"] for c in conditions if c.get("life") and w in c["words"]), None)
        if owner is None or w not in wproto:
            continue
        t = thresh(w)
        for pv in wproto[w]:
            life.append(pv); lth.append(int(np.clip(t, -32768, 32767))); lcard.append(owner)
    life_protos = np.stack(life) if life else np.zeros((0, S.EAR_DIM), np.int8)
    return Bank(ear_id, codebook, cards, life_protos, lth, lcard, sections, [cite])
