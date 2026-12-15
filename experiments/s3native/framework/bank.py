"""The card bank (the "database"): in-memory form, writer and reader for the flash file in spec.py.

Cards are the weights: each record carries the card's closed vocab with counted prototypes, repel
prototypes, blanks with zoom masks, questions, Judge features and pointers to verbatim content.
`Bank.to_bytes()` writes exactly the layout of s3n_format.h; `Bank.from_bytes()` reads it back, and
the round trip is tested, so the C engine reads the same file the Python reference flow builds.
"""
from __future__ import annotations

import struct
import zlib
from dataclasses import dataclass, field

import numpy as np

from . import spec as S


@dataclass
class Word:
    word: str
    protos: np.ndarray                 # [n, EAR_DIM] int8
    thresh: int = 0
    flags: int = 0


@dataclass
class Blank:
    blank_id: int
    name: str
    legal: list[int]                   # card vocab indices
    zoom: list[int] | None = None      # vocab indices still allowed once filled (None = all)
    question: int = 0xFF
    required: bool = False


@dataclass
class Question:
    stem_sec: int
    blank: int
    tiles: list[int]


@dataclass
class Card:
    card_id: int
    name: str
    flags: int = 0
    severity: int = 0
    prior: int = 0
    header: np.ndarray = field(default_factory=lambda: np.zeros((0, S.EAR_DIM), np.int8))
    header_thresh: int = 0
    words: list[Word] = field(default_factory=list)
    repel: np.ndarray = field(default_factory=lambda: np.zeros((0, S.EAR_DIM), np.int8))
    blanks: list[Blank] = field(default_factory=list)
    questions: list[Question] = field(default_factory=list)
    cite_id: int = 0
    role_sec: dict = field(default_factory=dict)        # role -> section number

    @property
    def life(self) -> bool:
        return bool(self.flags & S.CARD_LIFE)

    def vocab(self) -> list[str]:
        return [w.word for w in self.words]


@dataclass
class Bank:
    ear_id: int
    codebook: np.ndarray                                 # [K, EAR_DIM] int8
    cards: list[Card]
    life_protos: np.ndarray = field(default_factory=lambda: np.zeros((0, S.EAR_DIM), np.int8))
    life_thresh: list = field(default_factory=list)      # per prototype
    life_card: list = field(default_factory=list)        # per prototype: the life card it opens
    sections: list[tuple[str, int]] = field(default_factory=list)   # (verbatim text, cite id)
    cites: list[str] = field(default_factory=list)

    # ---- writer ------------------------------------------------------------------------------
    def word_table(self) -> list[str]:
        seen: dict[str, int] = {}
        for c in self.cards:
            for w in c.words:
                seen.setdefault(w.word, len(seen))
        return list(seen)

    def _record(self, c: Card, wid: dict) -> bytes:
        assert len(c.words) <= S.CARD_VOCAB_MAX, (c.name, len(c.words))
        words_b, protos, p0 = b"", [], 0
        for w in c.words:
            words_b += S.CARD_WORD.pack(word_id=wid[w.word], flags=w.flags, n_protos=len(w.protos), proto0=p0, thresh=w.thresh)
            protos.append(w.protos.astype(np.int8)); p0 += len(w.protos)
        mask = lambda idx: sum(1 << i for i in idx)
        blanks_b = b"".join(S.BLANK.pack(blank_id=b.blank_id, n_legal=len(b.legal), question=b.question,
                                         flags=int(b.required), legal=mask(b.legal),
                                         zoom=mask(range(len(c.words))) if b.zoom is None else mask(b.zoom)) for b in c.blanks)
        q_b = b"".join(S.QUESTION.pack(stem_sec=q.stem_sec, blank=q.blank, n_tiles=len(q.tiles), tiles=mask(q.tiles)) for q in c.questions)
        repel_b = c.repel.astype(np.int8).tobytes()
        protos_b = (np.concatenate(protos) if protos else np.zeros((0, S.EAR_DIM), np.int8)).tobytes()
        off = S.RECORD_HEADER.size
        o_words = off; off += len(words_b)
        o_repel = off; off += len(repel_b)
        o_blanks = off; off += len(blanks_b)
        o_q = off; off += len(q_b)
        o_protos = off
        roles = [c.role_sec.get(r, 0xFFFF) for r in S.ROLES]
        hdr = struct.pack(S.RECORD_HEADER.fmt, c.card_id, c.flags, c.severity, len(c.words), len(c.blanks),
                          len(c.repel), len(c.questions), c.prior, o_words, o_repel, o_blanks, o_q, o_protos,
                          c.cite_id, *roles, 0)
        return hdr + words_b + repel_b + blanks_b + q_b + protos_b

    def to_bytes(self) -> bytes:
        words = self.word_table()
        wid = {w: i for i, w in enumerate(words)}
        recs = [self._record(c, wid) for c in self.cards]
        H, IE = S.BANK_HEADER.size, S.INDEX_ENTRY.size
        index_off = H
        codebook_off = index_off + IE * len(self.cards)
        cbk = np.zeros((S.CODEBOOK_K, S.EAR_DIM), np.int8)      # always CODEBOOK_K rows, zero-padded
        cbk[:len(self.codebook)] = self.codebook[:S.CODEBOOK_K]
        cb = cbk.tobytes()
        life_off = codebook_off + len(cb)
        life = S.LIFE_TABLE_HEADER.pack(n=len(self.life_protos)) + \
            b"".join(S.LIFE_ENTRY.pack(card_id=c, thresh=t) for c, t in zip(self.life_card, self.life_thresh)) + \
            self.life_protos.astype(np.int8).tobytes()
        words_off = life_off + len(life)
        words_b = b"".join(S.WORD_NAME.pack(text=w.encode()[:16]) for w in words)
        records_off = words_off + len(words_b)
        index, rec_b, ro = b"", b"", records_off
        for c, r in zip(self.cards, recs):
            assert len(r) < 65536
            hp = np.zeros((S.INDEX_PROTOS, S.EAR_DIM), np.int8)
            hp[:len(c.header)] = c.header[:S.INDEX_PROTOS]
            index += S.INDEX_ENTRY.pack(card_id=c.card_id, flags=c.flags, n_protos=min(len(c.header), S.INDEX_PROTOS),
                                        rec_off=ro, rec_len=len(r), thresh=c.header_thresh, protos=hp.tobytes())
            rec_b += r; ro += len(r)
        content_off = ro
        content = self._content()
        body = index + cb + life + words_b + rec_b + content
        hdr = S.BANK_HEADER.pack(magic=S.MAGIC, version=S.VERSION, ear_id=self.ear_id,
                                 codebook_id=zlib.crc32(cb) & 0xFFFFFFFF, n_cards=len(self.cards), n_words=len(words),
                                 dim=S.EAR_DIM, index_protos=S.INDEX_PROTOS, index_off=index_off, records_off=records_off,
                                 words_off=words_off, content_off=content_off, content_len=len(content), life_off=life_off,
                                 crc32=zlib.crc32(body) & 0xFFFFFFFF)
        assert len(hdr) == H
        return hdr + body

    def _content(self) -> bytes:
        text, ents = b"", b""
        for t, cite in self.sections:
            b = t.encode()
            ents += S.SECTION_ENTRY.pack(off=len(text), len=len(b), cite_id=cite); text += b
        cites = b"".join(S.WORD_NAME.pack(text=c.encode()[:16]) for c in self.cites)
        return struct.pack("<HH", len(self.sections), len(self.cites)) + ents + cites + text

    # ---- reader ------------------------------------------------------------------------------
    @classmethod
    def from_bytes(cls, buf: bytes) -> "Bank":
        h = S.BANK_HEADER.unpack(buf)
        assert h["magic"] == S.MAGIC and h["version"] == S.VERSION and h["dim"] == S.EAR_DIM
        assert zlib.crc32(buf[S.BANK_HEADER.size:]) & 0xFFFFFFFF == h["crc32"], "bank crc mismatch"
        D = S.EAR_DIM
        n = h["n_cards"]
        words = [S.WORD_NAME.unpack(buf, h["words_off"] + i * 16)["text"].rstrip(b"\0").decode() for i in range(h["n_words"])]
        cb_off = h["index_off"] + n * S.INDEX_ENTRY.size
        codebook = np.frombuffer(buf, np.int8, S.CODEBOOK_K * D, cb_off).reshape(-1, D)
        lt = S.LIFE_TABLE_HEADER.unpack(buf, h["life_off"])
        le0 = h["life_off"] + S.LIFE_TABLE_HEADER.size
        lents = [S.LIFE_ENTRY.unpack(buf, le0 + k * S.LIFE_ENTRY.size) for k in range(lt["n"])]
        lp = np.frombuffer(buf, np.int8, lt["n"] * D, le0 + lt["n"] * S.LIFE_ENTRY.size).reshape(-1, D)
        cards = []
        for i in range(n):
            e = S.INDEX_ENTRY.unpack(buf, h["index_off"] + i * S.INDEX_ENTRY.size)
            r0 = e["rec_off"]
            vals = struct.unpack_from(S.RECORD_HEADER.fmt, buf, r0)
            names = [f for f, *_ in S.RECORD_HEADER.fields if f not in ("role_sec", "pad")]
            rh = dict(zip(names, vals[:len(names)]))
            roles = vals[len(names):len(names) + len(S.ROLES)]
            protos = lambda k, cnt: np.frombuffer(buf, np.int8, cnt * D, r0 + rh["protos_off"] + k * D).reshape(-1, D)
            ws = []
            for j in range(rh["n_words"]):
                cw = S.CARD_WORD.unpack(buf, r0 + rh["words_off"] + j * S.CARD_WORD.size)
                ws.append(Word(words[cw["word_id"]], protos(cw["proto0"], cw["n_protos"]).copy(), cw["thresh"], cw["flags"]))
            bits = lambda m: [k for k in range(64) if m >> k & 1]
            bl = []
            for j in range(rh["n_blanks"]):
                b = S.BLANK.unpack(buf, r0 + rh["blanks_off"] + j * S.BLANK.size)
                z = bits(b["zoom"])
                bl.append(Blank(b["blank_id"], "", bits(b["legal"]), None if len(z) == len(ws) else z, b["question"], bool(b["flags"] & 1)))
            qs = []
            for j in range(rh["n_questions"]):
                q = S.QUESTION.unpack(buf, r0 + rh["questions_off"] + j * S.QUESTION.size)
                qs.append(Question(q["stem_sec"], q["blank"], bits(q["tiles"])))
            rep = np.frombuffer(buf, np.int8, rh["n_repel"] * D, r0 + rh["repel_off"]).reshape(-1, D).copy()
            hp = np.frombuffer(e["protos"], np.int8).reshape(S.INDEX_PROTOS, D)[:e["n_protos"]].copy()
            cards.append(Card(rh["card_id"], "", rh["flags"], rh["severity"], rh["prior"], hp, e["thresh"], ws, rep, bl, qs,
                              rh["cite_id"], {r: s for r, s in zip(S.ROLES, roles) if s != 0xFFFF}))
        c0 = h["content_off"]
        ns, nc = struct.unpack_from("<HH", buf, c0)
        ents = [S.SECTION_ENTRY.unpack(buf, c0 + 4 + k * S.SECTION_ENTRY.size) for k in range(ns)]
        cites_off = c0 + 4 + ns * S.SECTION_ENTRY.size
        cites = [S.WORD_NAME.unpack(buf, cites_off + k * 16)["text"].rstrip(b"\0").decode() for k in range(nc)]
        t0 = cites_off + nc * 16
        secs = [(buf[t0 + e["off"]:t0 + e["off"] + e["len"]].decode(), e["cite_id"]) for e in ents]
        return cls(h["ear_id"], codebook.copy(), cards, lp.copy(), [e["thresh"] for e in lents], [e["card_id"] for e in lents], secs, cites)
