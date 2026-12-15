"""M2 scenario factory: spoken-style sentences per card, repel look-alikes, voices, leak-checked splits.

    # 1. phrasings (PC: local Ollama; --offline = templates only, works anywhere)
    python -m framework.factory phrase --out $W/scen/phrases.jsonl [--model qwen3:4b] [--per-card 120]
    # 2. voices (PC: Piper voices from pipeline/gpu; train text -> train speakers, dev/test -> held speakers)
    python -m framework.factory voice --phrases $W/scen/phrases.jsonl --out $W/scen [--per-text 4]
    # 3. leak check (also run automatically at the end of 1 and 2)
    python -m framework.factory check --scenarios $W/scen/scenarios.jsonl

A phrasing row: {id, card, text, blanks:{name: word}, kind: plain|rushed|partial|reordered|repel, split}.
Splits are by PHRASING (hash of the normalized text), so one sentence is never in two splits; voices are
split by SPEAKER (fasr.synth.speaker_split), so one voice is never in two splits. Noise and the board-mic
EQ are added at training time (fasr Augment), as for the current recognizer.

LLM text is only ever a way to SAY a situation. It is never advice and never shown on a card. Every
sentence is checked to contain at least one of the card's words (repel rows: a word of a different card),
and words the recognizer's lexicon does not know are dropped from the row's blanks.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import random
import re
import sys
import urllib.request
from pathlib import Path

from .count import load_conditions
from .harness import CONDITIONS, FILLERS

KINDS = {
    "plain": "a calm, clear sentence",
    "rushed": "a panicked, rushed sentence with filler words",
    "partial": "a very short fragment of 2-4 words, the way people blurt it out",
    "reordered": "a sentence that mentions the body part first and the problem last",
}
SPLIT_EVERY = {"dev": 8, "test": 9}   # hash % 10: 8 -> dev, 9 -> test, else train


def norm(s: str) -> str:
    return re.sub(r"[^a-z' ]+", " ", s.lower()).strip()


def split_of(text: str) -> str:
    h = int(hashlib.sha1(norm(text).encode()).hexdigest(), 16) % 10
    return "dev" if h == SPLIT_EVERY["dev"] else "test" if h == SPLIT_EVERY["test"] else "train"


# ---- phrasing ---------------------------------------------------------------------------------------------
def prompt(card: dict, kind: str, n: int, blanks: dict) -> str:
    where = ", ".join(f"{k.replace('_', ' ')}: {v}" for k, v in blanks.items()) or "none"
    return (f"You help test a voice-controlled first-aid device used in the wilderness. Write {n} different things "
            f"a hurt or scared person might say out loud to it when the situation is: {card['name']}. "
            f"Details to mention: {where}. Style: {KINDS[kind]}. Use everyday words; you may use some of: "
            f"{', '.join(card['words'])}. Do not give advice. One sentence per line, no numbering, no quotes.")


def repel_prompt(card: dict, other: dict, n: int) -> str:
    return (f"Write {n} short things a person might say about this situation: {other['name']}, using some of these "
            f"words that also appear in '{card['name']}': {', '.join(sorted(set(card['words']) & set(other['words'])) or card['words'][:4])}. "
            f"It must clearly be {other['name']}, not {card['name']}. One per line, no numbering, no quotes.")


def ollama(model: str, text: str, host: str = "http://127.0.0.1:11434") -> list[str]:
    body = json.dumps({"model": model, "prompt": text, "stream": False, "options": {"temperature": 0.9}}).encode()
    req = urllib.request.Request(f"{host}/api/generate", body, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as r:
        out = json.loads(r.read())["response"]
    out = re.sub(r"<think>.*?</think>", "", out, flags=re.S)
    return [l.strip(" -*\"'") for l in out.splitlines() if 2 <= len(l.split()) <= 25]


def template(card: dict, kind: str, blanks: dict, rng: random.Random) -> str:
    w = rng.sample(card["words"], k=min(len(card["words"]), 1 if kind == "partial" else rng.randint(2, 3)))
    b = list(blanks.values())
    toks = (b + w) if kind == "reordered" else (w + b)
    if kind == "rushed":
        toks = rng.sample(FILLERS, 2) + toks + rng.sample(FILLERS, 1)
    elif kind == "plain":
        toks = ["my"] + toks if b else ["i", "have"] + toks
    return " ".join(toks)


def phrase(a):
    conds = load_conditions(a.conditions)
    rng = random.Random(a.seed)
    rows, seen = [], set()

    def add(card, text, blanks, kind, true_card=None):
        t = norm(text)
        if not t or t in seen:
            return
        target = true_card or card
        if not set(t.split()) & set(target["words"]):     # must contain at least one word of its card
            return
        bl = {k: v for k, v in blanks.items() if v in t.split()}
        seen.add(t)
        rows.append({"id": f"c{target['id']}-{len(rows):06d}", "card": target["id"], "text": t, "blanks": bl,
                     "kind": kind, "split": split_of(t)})

    for c in conds:
        per_kind = max(1, a.per_card // len(KINDS))
        for kind in KINDS:
            got = 0
            while got < per_kind:
                blanks = {k: rng.choice(v) for k, v in c.get("blanks", {}).items() if rng.random() < 0.7}
                n0 = len(rows)
                if a.offline:
                    add(c, template(c, kind, blanks, rng), blanks, kind)
                else:
                    for line in ollama(a.model, prompt(c, kind, 10, blanks)):
                        add(c, line, blanks, kind)
                got += max(1, len(rows) - n0)
        # repel: sentences of the closest other cards that share words with this one
        others = sorted((o for o in conds if o["id"] != c["id"]), key=lambda o: -len(set(o["words"]) & set(c["words"])))[:3]
        for o in others:
            if a.offline:
                for _ in range(a.per_card // 12):
                    add(c, template(o, "plain", {}, rng), {}, "repel", true_card=o)
            else:
                for line in ollama(a.model, repel_prompt(c, o, 10)):
                    add(c, line, {}, "repel", true_card=o)
        print(f"card {c['id']} {c['name']}: {sum(r['card'] == c['id'] for r in rows)} rows", flush=True)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text("".join(json.dumps(r) + "\n" for r in rows))
    print(f"{len(rows)} phrasings -> {a.out}", check(rows))


# ---- voicing ----------------------------------------------------------------------------------------------
def voice(a):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "pipeline" / "speech"))
    sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "pipeline" / "gpu"))
    from fasr.synth import speaker_split, write_wav
    from make_clips import SR, load_voices, speak
    rows = [json.loads(l) for l in a.phrases.read_text().splitlines() if l.strip()]
    voices = load_voices(a.voices, a.cuda, a.threads)
    rng = random.Random(a.seed)
    (a.out / "wav").mkdir(parents=True, exist_ok=True)
    man = a.out / "scenarios.jsonl"
    done = {json.loads(l)["id"] for l in man.read_text().splitlines()} if man.exists() else set()
    f = man.open("a")
    for r in rows:
        for j in range(a.per_text if r["split"] == "train" else max(1, a.per_text // 2)):
            sid = f"{r['id']}-{j}"
            if sid in done:
                continue
            want = "train" if r["split"] == "train" else "held"
            for _ in range(200):
                name, v = rng.choice(voices)
                n = getattr(v.config, "num_speakers", 1)
                spk = rng.randrange(n) if n > 1 else None
                if speaker_split(name, spk) == want:
                    break
            x = speak(v, r["text"], spk, rng.uniform(0.85, 1.2))
            rel = f"wav/{sid}.wav"
            write_wav(a.out / rel, x, SR)
            f.write(json.dumps({**r, "id": sid, "wav": str(a.out / rel), "voice": f"{name}:{spk}"}) + "\n")
    f.close()
    print("voiced ->", man, check([json.loads(l) for l in man.read_text().splitlines()]))


# ---- leak check -------------------------------------------------------------------------------------------
def check(rows: list[dict]) -> dict:
    by_text, by_voice = {}, {}
    for r in rows:
        by_text.setdefault(norm(r["text"]), set()).add(r["split"])
        if r.get("voice"):
            by_voice.setdefault(r["voice"], set()).add("train" if r["split"] == "train" else "held")
    leaks_t = [t for t, s in by_text.items() if len(s) > 1]
    leaks_v = [v for v, s in by_voice.items() if len(s) > 1]
    counts = {s: sum(r["split"] == s for r in rows) for s in ("train", "dev", "test")}
    res = {"rows": len(rows), **counts, "text_leaks": len(leaks_t), "voice_leaks": len(leaks_v)}
    if leaks_t or leaks_v:
        raise SystemExit(f"LEAK: {res} e.g. {leaks_t[:3]} {leaks_v[:3]}")
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(prog="framework.factory")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("phrase")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--conditions", type=Path, default=CONDITIONS)
    p.add_argument("--per-card", type=int, default=120)
    p.add_argument("--model", default="qwen3:4b")
    p.add_argument("--offline", action="store_true", help="templates only, no LLM")
    p.add_argument("--seed", type=int, default=5)
    v = sub.add_parser("voice")
    v.add_argument("--phrases", type=Path, required=True)
    v.add_argument("--out", type=Path, required=True)
    v.add_argument("--voices", type=Path, required=True)
    v.add_argument("--per-text", type=int, default=4)
    v.add_argument("--cuda", action="store_true")
    v.add_argument("--threads", type=int, default=2)
    v.add_argument("--seed", type=int, default=6)
    c = sub.add_parser("check")
    c.add_argument("--scenarios", type=Path, required=True)
    a = ap.parse_args(argv)
    if a.cmd == "phrase":
        phrase(a)
    elif a.cmd == "voice":
        voice(a)
    else:
        print(check([json.loads(l) for l in a.scenarios.read_text().splitlines() if l.strip()]))


if __name__ == "__main__":
    main()
