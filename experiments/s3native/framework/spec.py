"""M0: the frozen interfaces of the S3-native flow. ONE source of truth.

Everything that crosses a stage boundary or lives in flash is defined here: the feature and Ear
frame clock, the Ear output vector, the card bank file layout and the flow-run log. The C header
`s3n_format.h` is GENERATED from this file (`python -m framework.spec --header out.h`), so Python
and C cannot disagree on a size or an offset; tests/test_spec.py compiles it and checks sizeof().

All multi-byte fields are little-endian (the S3 is little-endian). Prototypes are int8 vectors of
EAR_DIM values; a score is the int32 dot product (ee.vmulas.s8: 16 MACs per instruction).
"""
from __future__ import annotations

import argparse
import struct
from dataclasses import dataclass, field, asdict
from pathlib import Path

# ---- clocks and sizes (F0-F3) ------------------------------------------------------------------
SR = 16000                 # mic sample rate (Hz)
HOP_MS = 10                # log-mel hop (fasr.features: 160 samples)
NMEL = 40                  # log-mel bands
EAR_STRIDE = 2             # Ear stem stride over feature frames
EAR_FRAME_MS = HOP_MS * EAR_STRIDE   # 20 ms per Ear output vector
TICK_MS = 40               # scheduler tick: life check first, then the rest (2 Ear frames per tick)
EAR_DIM = 64               # Ear output: one int8 vector of 64 values per Ear frame
EAR_NORM = 100             # every Ear frame is scaled to L2 norm ~100 before int8, so dot/1e4 ~ cosine
RING_FRAMES = 200          # Ear ring buffer: 4 s of speech in SRAM (12.8 KB)
CODEBOOK_K = 256           # sound IDs (VQ codebook entries, EAR_DIM int8 each = 16 KB)
INDEX_PROTOS = 2           # header prototypes per card kept in the SRAM index
CARD_VOCAB_MAX = 64        # closed vocab per card (zoom masks are 64-bit)
TOPK_CARDS = 8             # cards the header index passes on (2 SRAM slots + 6 PSRAM)
SRAM_SLOTS = 2
PSRAM_SLOTS = 6

# ---- bank file -------------------------------------------------------------------------------------
MAGIC = b"S3NB"
VERSION = 1

# card / word flags
CARD_LIFE = 0x01           # life card: never gated, never masked, never below the ask line
CARD_PROCEDURE = 0x02      # multi-step: one step per page, hands-free step mode
WORD_NOT = 0x01            # this word prototype is the card's NOT/negation key
WORD_LIFE = 0x02           # life word: watched by F1 on every frame

# content roles a card points at (verbatim sections in the content store)
ROLES = ("steps", "nokit", "signs", "evacuate", "deeper")


@dataclass(frozen=True)
class Struct:
    """A fixed little-endian C struct: (field, struct-format, C type, comment)."""
    name: str
    fields: tuple

    @property
    def fmt(self) -> str:
        return "<" + "".join(f for _, f, _, _ in self.fields)

    @property
    def size(self) -> int:
        return struct.calcsize(self.fmt)

    def pack(self, **kv) -> bytes:
        vals = []
        for n, f, _, _ in self.fields:
            v = kv.get(n, b"" if f.endswith("s") else 0)
            vals.append(v)
        return struct.pack(self.fmt, *vals)

    def unpack(self, buf: bytes, off: int = 0) -> dict:
        return dict(zip((n for n, *_ in self.fields), struct.unpack_from(self.fmt, buf, off)))


BANK_HEADER = Struct("s3n_bank_header", (
    ("magic", "4s", "char", "'S3NB'"),
    ("version", "H", "uint16_t", "VERSION"),
    ("flags", "H", "uint16_t", "reserved, 0"),
    ("ear_id", "I", "uint32_t", "hash of the Ear weights this bank was counted with; engine refuses a mismatch"),
    ("codebook_id", "I", "uint32_t", "hash of the sound-ID codebook"),
    ("n_cards", "H", "uint16_t", "cards in the bank"),
    ("n_words", "H", "uint16_t", "entries in the bank word table"),
    ("dim", "B", "uint8_t", "EAR_DIM"),
    ("index_protos", "B", "uint8_t", "INDEX_PROTOS"),
    ("pad0", "H", "uint16_t", "0"),
    ("index_off", "I", "uint32_t", "byte offset of the card index (n_cards x s3n_index_entry); the codebook (CODEBOOK_K x EAR_DIM int8) follows it"),
    ("records_off", "I", "uint32_t", "byte offset of the first card record"),
    ("words_off", "I", "uint32_t", "byte offset of the word table (n_words x s3n_word_name)"),
    ("content_off", "I", "uint32_t", "byte offset of the content store (verbatim sections)"),
    ("content_len", "I", "uint32_t", "content store bytes"),
    ("life_off", "I", "uint32_t", "byte offset of the life prototypes (s3n_life_table)"),
    ("crc32", "I", "uint32_t", "crc32 of every byte after this header"),
    ("pad1", "12s", "uint8_t", "0 (header is 64 bytes)"),
))

INDEX_ENTRY = Struct("s3n_index_entry", (
    ("card_id", "H", "uint16_t", "stable card id (condition list)"),
    ("flags", "B", "uint8_t", "CARD_* flags"),
    ("n_protos", "B", "uint8_t", "header prototypes used (<= INDEX_PROTOS)"),
    ("rec_off", "I", "uint32_t", "record offset in the bank file"),
    ("rec_len", "H", "uint16_t", "record bytes (one DMA pull)"),
    ("thresh", "h", "int16_t", "per-card score offset (counted on dev)"),
    ("protos", f"{INDEX_PROTOS * EAR_DIM}s", "int8_t", "INDEX_PROTOS x EAR_DIM int8 header prototypes"),
))

RECORD_HEADER = Struct("s3n_record_header", (
    ("card_id", "H", "uint16_t", "same as the index entry"),
    ("flags", "B", "uint8_t", "CARD_* flags"),
    ("severity", "B", "uint8_t", "0-3, Judge feature"),
    ("n_words", "B", "uint8_t", "closed vocab size (<= CARD_VOCAB_MAX)"),
    ("n_blanks", "B", "uint8_t", "blanks on the card"),
    ("n_repel", "B", "uint8_t", "repel prototypes (look-alike cards and words)"),
    ("n_questions", "B", "uint8_t", "questions the card can ask"),
    ("prior", "h", "int16_t", "Judge prior, Q8"),
    ("words_off", "H", "uint16_t", "record-relative offset of n_words x s3n_card_word"),
    ("repel_off", "H", "uint16_t", "record-relative offset of n_repel x EAR_DIM int8"),
    ("blanks_off", "H", "uint16_t", "record-relative offset of n_blanks x s3n_blank"),
    ("questions_off", "H", "uint16_t", "record-relative offset of n_questions x s3n_question"),
    ("protos_off", "H", "uint16_t", "record-relative offset of all word prototypes (EAR_DIM int8 each)"),
    ("cite_id", "H", "uint16_t", "source + page cite"),
    ("role_sec", f"{len(ROLES)}H", "uint16_t", "content section id per role (steps, nokit, signs, evacuate, deeper); 0xFFFF = none"),
    ("pad", "H", "uint16_t", "0"),
))

CARD_WORD = Struct("s3n_card_word", (
    ("word_id", "H", "uint16_t", "index into the bank word table"),
    ("flags", "B", "uint8_t", "WORD_* flags"),
    ("n_protos", "B", "uint8_t", "prototypes for this word"),
    ("proto0", "H", "uint16_t", "first prototype number (protos_off + proto0 * EAR_DIM)"),
    ("thresh", "h", "int16_t", "hit threshold, counted on dev"),
))

BLANK = Struct("s3n_blank", (
    ("blank_id", "B", "uint8_t", "slot kind (body part, side, situation...)"),
    ("n_legal", "B", "uint8_t", "legal words for this blank (indices into the card vocab)"),
    ("question", "B", "uint8_t", "question that asks for it; 0xFF = none"),
    ("flags", "B", "uint8_t", "bit0: required to open the card"),
    ("legal", "Q", "uint64_t", "bit i = card vocab word i can fill this blank"),
    ("zoom", "Q", "uint64_t", "vocab words still allowed once this blank is filled (AND-ed in; life words never masked)"),
))

QUESTION = Struct("s3n_question", (
    ("stem_sec", "H", "uint16_t", "content section with the question text"),
    ("blank", "B", "uint8_t", "blank it fills"),
    ("n_tiles", "B", "uint8_t", "answer tiles shown (<= 8)"),
    ("tiles", "Q", "uint64_t", "bit i = card vocab word i is a tile"),
))

WORD_NAME = Struct("s3n_word_name", (
    ("text", "16s", "char", "word, NUL-padded (for banners and tiles)"),
))

LIFE_TABLE_HEADER = Struct("s3n_life_table", (
    ("n", "H", "uint16_t", "life prototypes; followed by n x s3n_life_entry, then n x EAR_DIM int8 prototypes"),
    ("pad", "H", "uint16_t", "0"),
))

LIFE_ENTRY = Struct("s3n_life_entry", (
    ("card_id", "H", "uint16_t", "life card this prototype's word belongs to (a hit opens that card)"),
    ("thresh", "h", "int16_t", "per-prototype hit threshold (user voice mode may only lower it)"),
))

SECTION_ENTRY = Struct("s3n_section", (
    ("off", "I", "uint32_t", "byte offset inside the content store text"),
    ("len", "H", "uint16_t", "bytes of verbatim UTF-8 text"),
    ("cite_id", "H", "uint16_t", "source + page cite"),
))
# content store = uint16 n_sections, uint16 n_cites, n_sections x s3n_section, n_cites x s3n_word_name-sized
# (16 B) cite labels, then the verbatim text bytes.

STRUCTS = (BANK_HEADER, INDEX_ENTRY, RECORD_HEADER, CARD_WORD, BLANK, QUESTION, WORD_NAME, LIFE_TABLE_HEADER, LIFE_ENTRY, SECTION_ENTRY)


# ---- flow-run log (harness, F0-F9) -----------------------------------------------------------------
@dataclass
class StageTime:
    stage: str
    ms: float
    sram_b: int = 0
    flash_b: int = 0


@dataclass
class FlowRun:
    """One utterance through the flow. Written as one JSON line per run by the harness."""
    clip: str                      # clip id (never the audio or text of a personal clip in the repo)
    split: str                     # train | dev | test
    truth_card: int
    truth_blanks: dict = field(default_factory=dict)   # blank_id -> word
    turn: int = 1
    ear_frames: int = 0
    life_hit: bool = False
    life_frame: int = -1
    top8: list = field(default_factory=list)            # [(card_id, header score)]
    listener: list = field(default_factory=list)        # [{card, score, repel, blanks:{id: word}, words:[...]}]
    judge: list = field(default_factory=list)           # [(card_id, pct)] top 3, calibrated
    action: str = ""                                    # open | ask | tiles | life
    opened: int = -1
    question: int = -1
    times: list = field(default_factory=list)           # [StageTime]

    def row(self) -> dict:
        return asdict(self)


# ---- C header ----------------------------------------------------------------------------------------
_CT = {"B": "uint8_t", "H": "uint16_t", "h": "int16_t", "I": "uint32_t", "Q": "uint64_t"}


def c_header() -> str:
    out = ["/* GENERATED by experiments/s3native/framework/spec.py: do not edit. */",
           "#pragma once", "#include <stdint.h>", ""]
    consts = dict(SR=SR, HOP_MS=HOP_MS, NMEL=NMEL, EAR_STRIDE=EAR_STRIDE, EAR_FRAME_MS=EAR_FRAME_MS,
                  TICK_MS=TICK_MS, EAR_DIM=EAR_DIM, EAR_NORM=EAR_NORM, RING_FRAMES=RING_FRAMES, CODEBOOK_K=CODEBOOK_K,
                  INDEX_PROTOS=INDEX_PROTOS, CARD_VOCAB_MAX=CARD_VOCAB_MAX, TOPK_CARDS=TOPK_CARDS,
                  SRAM_SLOTS=SRAM_SLOTS, PSRAM_SLOTS=PSRAM_SLOTS, VERSION=VERSION,
                  CARD_LIFE=CARD_LIFE, CARD_PROCEDURE=CARD_PROCEDURE, WORD_NOT=WORD_NOT, WORD_LIFE=WORD_LIFE,
                  N_ROLES=len(ROLES))
    out += [f"#define S3N_{k} {v}" for k, v in consts.items()]
    out += ["#define S3N_MAGIC \"S3NB\"", ""]
    for s in STRUCTS:
        out.append(f"typedef struct __attribute__((packed)) {{")
        for n, f, ct, cm in s.fields:
            if f.endswith("s"):
                out.append(f"    {ct} {n}[{f[:-1]}];  /* {cm} */")
            elif f[:-1].isdigit():
                out.append(f"    {_CT[f[-1]]} {n}[{f[:-1]}];  /* {cm} */")
            else:
                out.append(f"    {_CT[f]} {n};  /* {cm} */")
        out.append(f"}} {s.name};")
        out.append(f"_Static_assert(sizeof({s.name}) == {s.size}, \"{s.name} size\");")
        out.append("")
    return "\n".join(out)


def budget() -> dict:
    """SRAM the always-resident flow data needs for a bank of n cards (Ear weights not included)."""
    return {
        "ring_b": RING_FRAMES * EAR_DIM,
        "codebook_b": CODEBOOK_K * EAR_DIM,
        "index_b_per_card": INDEX_ENTRY.size,
        "index_b_150_cards": 150 * INDEX_ENTRY.size,
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser(prog="framework.spec")
    ap.add_argument("--header", type=Path, help="write the C header here")
    a = ap.parse_args()
    if a.header:
        a.header.write_text(c_header() + "\n")
        print("wrote", a.header)
    for s in STRUCTS:
        print(f"{s.name:22s} {s.size:4d} B")
    print(budget())
