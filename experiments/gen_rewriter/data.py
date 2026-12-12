"""Steps, hiking scenarios, reference rewrites (teacher) and DPO corruptions.

Inputs are JSONL rows {"id","source","topic","text"} -- one step each -- or the
public sections.json files from pipeline/plb/build/extract (public domain).
Personal sources (Aerie, Red Cross) are read on Charlie's PC only and every
file made from them goes under an out/ dir that git ignores.
"""
import glob
import json
import random
import re

from fence import tokenize, detok, NEGATIONS, is_number

# ---------------------------------------------------------------- steps
IMPERATIVE = set("""
apply place keep check elevate remove cover hold give put lay roll tie wrap
loosen tighten pad splint immobilize clean wash rinse irrigate flush dress
press pack monitor watch reassess assess call send move carry lift support
seek avoid do don't never use cut secure position open tilt look listen feel
start continue repeat stop treat cool warm insulate protect remember note
expose inspect control maintain allow encourage help get make leave let
""".split())

PERSON_RE = re.compile(r"\b(the|a|an|each|every)\s+(injured\s+|affected\s+|sick\s+|ill\s+)?"
                       r"(casualty|patient|victim|person|individual|survivor|service member|soldier)('s)?\b",
                       re.I)
from fence import BODY_RE, WOUND_RE, LIMBWORD_RE

TOPICS = {
    "bleeding": ["bleed", "tourniquet", "hemorrhage", "wound", "pressure dressing", "gauze"],
    "fracture": ["fracture", "splint", "sprain", "dislocat", "broken"],
    "burn": ["burn", "scald", "blister"],
    "cold": ["hypotherm", "frostbite", "cold", "frozen"],
    "heat": ["heat", "dehydrat", "sunstroke"],
    "bite": ["bite", "sting", "snake", "venom", "insect"],
    "airway": ["airway", "breath", "chok", "rescue breath", "cpr"],
    "shock": ["shock"],
    "head": ["head injur", "concussion", "spine", "neck injur", "skull"],
}


def topic_of(text):
    t = text.lower()
    for k, keys in TOPICS.items():
        if any(x in t for x in keys):
            return k
    return "general"


def split_sentences(text):
    text = re.sub(r"\s+", " ", text)
    parts = re.split(r"(?<=[.!?])\s+(?=[A-Z(])|\s+(?=\(\d+\)|[a-z]\.\s)", text)
    return [p.strip(" -") for p in parts if p.strip()]


def is_step(sent):
    words = sent.split()
    if not 4 <= len(words) <= 40:
        return False
    first = re.sub(r"[^a-z']", "", words[0].lower())
    if first in IMPERATIVE or sent.lower().startswith(("do not", "if ", "when ")):
        return True
    return bool(PERSON_RE.search(sent) or BODY_RE.search(sent))


FIRST_AID = {"ATP4-02.11", "TC4-02.1", "TC4-02.3", "TBMED505", "TBMED507", "TBMED508",
             "SHIPSMED", "FEMA-CERT", "TC21-3", "NAVSNAKES", "USAMRICD-FMCC", "NWS-LIGHTNING"}


def steps_from_sections(paths):
    out = []
    for p in paths:
        for sec in json.load(open(p)):
            for i, s in enumerate(split_sentences(sec.get("text", ""))):
                s = re.sub(r"^\(?[a-z0-9]{1,2}[.)]\s+", "", s)
                if is_step(s) and (sec["manual"] in FIRST_AID or topic_of(s) != "general"):
                    out.append({"id": f"{sec['id']}#{i}", "source": sec["manual"],
                                "section": sec["id"], "topic": topic_of(sec.get("heading", "") + " " + s),
                                "text": s})
    return out


def load_steps(spec):
    """spec: 'public' or a path to a JSONL of steps (personal, PC only)."""
    if spec == "public":
        import os
        here = os.path.dirname(os.path.abspath(__file__))
        paths = sorted(glob.glob(os.path.join(here, "../../pipeline/plb/build/extract/*/sections.json")))
        return steps_from_sections(paths)
    rows = [json.loads(l) for l in open(spec) if l.strip()]
    out = []
    for r in rows:
        for i, s in enumerate(split_sentences(r["text"])):
            if is_step(s):
                out.append({"id": f"{r['id']}#{i}", "source": r.get("source", "personal"),
                            "section": r["id"], "topic": r.get("topic") or topic_of(s), "text": s})
    return out


def corpus_from_sections(spec_paths):
    for p in spec_paths:
        for sec in json.load(open(p)):
            if sec.get("text"):
                yield sec["text"]


# ---------------------------------------------------------------- scenarios
WHO = [  # (slot text, subject, object, possessive, plural-verb)
    ("you", "you", "you", "your", True),
    ("your friend", "they", "them", "their", True),
    ("your partner", "they", "them", "their", True),
    ("the child", "they", "them", "their", True),
    ("the hiker", "they", "them", "their", True),
]
PARTS = {
    "leg": ["calf", "shin", "thigh", "knee", "ankle", "foot"],
    "arm": ["forearm", "upper arm", "elbow", "wrist", "hand"],
    "other": ["head", "scalp", "chest", "back", "belly", "neck", "face"],
}
SIDES = ["left", "right", ""]
SITUATIONS = [
    "miles from the trailhead", "at camp", "on a steep scree slope", "by a creek",
    "in the rain", "after dark", "in the snow", "on a ridge", "waiting for help",
    "hiking out", "",
]
CAUSES = {  # flavour only: slots for the scenario sheet, never put into rewrites
    "bleeding": ["axe slipped while splitting wood", "fell on sharp rock", "knife slipped"],
    "fracture": ["rolled an ankle on loose rock", "slipped on wet roots", "fell off a boulder"],
    "burn": ["knocked over the stove", "grabbed a hot pot", "stepped in the fire pit"],
    "cold": ["soaked in a creek crossing", "caught in sleet on the ridge"],
    "heat": ["ran out of water on an exposed climb"],
    "bite": ["stung near the creek", "bitten by a snake on the trail"],
}


def sample_scenario(rng, topic, p_missing=0.15):
    who = rng.choice(WHO)
    cls = rng.choice(list(PARTS))
    part = rng.choice(PARTS[cls])
    side = rng.choice(SIDES) if part not in {"head", "chest", "back", "belly", "neck", "face", "scalp"} else ""
    slots = {
        "who": who[0],
        "part": (side + " " + part).strip(),
        "situation": rng.choice(SITUATIONS),
        "kit": rng.choice(["kit", "no kit"]),
    }
    for k in ("part", "situation"):  # voice blanks that stayed empty
        if rng.random() < p_missing:
            slots[k] = ""
    slots["_cls"] = cls
    slots["_cause"] = rng.choice(CAUSES.get(topic, ["hurt on the trail"]))
    return slots, who


# ---------------------------------------------------------------- teacher (rule based)
PRON = {"he": 0, "she": 0, "him": 1, "his": 2, "her": None, "himself": 3, "herself": 3}
SING2PL = {"is": "are", "was": "were", "has": "have", "does": "do"}


def _poss(who):
    return who[3]


def rewrite_t1(text, slots, who):
    """Tier 1: swap generic referents for the slots, fix agreement and person.
    who=None: keep the manual's own subject wording, swap body part only."""
    s = text
    if who is None:
        part = slots.get("part") or ""
        cls = slots.get("_cls")
        if part and cls in ("leg", "arm"):
            s = BODY_RE.sub(lambda m: f"the {part}", s, count=1)
            s = BODY_RE.sub(lambda m: f"the {part.split()[-1]}", s)
            s = LIMBWORD_RE.sub(lambda m: f"the {part}" if m.group(1).lower() == cls else m.group(0), s, count=1)
        if part:
            s = WOUND_RE.sub(lambda m: f"the {m.group(1)} on the {part}", s, count=1)
        return tokenize(s)
    subj, obj, poss = who[1], who[2], who[3]
    person = slots["who"]
    part = slots.get("part") or ""

    # body part first ("the injured limb" -> "your left calf")
    if part and slots.get("_cls") in ("leg", "arm"):
        s = BODY_RE.sub(lambda m: f"{poss} {part}", s, count=1)
        s = BODY_RE.sub(lambda m: f"the {part.split()[-1]}", s)

    # person: first mention gets the slot phrase, later ones the pronoun
    seen = [False]

    def person_sub(m):
        possessive = bool(m.group(4))
        first = not seen[0]
        seen[0] = True
        if possessive:
            return poss if (person == "you" or not first) else person + "'s"
        if person == "you":
            return "you"
        return person if first else subj

    s = PERSON_RE.sub(person_sub, s)
    toks = tokenize(s)
    out = []
    for i, t in enumerate(toks):
        nxt = toks[i + 1] if i + 1 < len(toks) else ""
        if t in ("he", "she"):
            t = subj
        elif t in ("him",):
            t = obj
        elif t in ("his",):
            t = poss
        elif t == "her":
            t = poss if nxt.isalpha() and nxt not in {"and", "to", "or", "if", "with", "."} else obj
        elif t in ("himself", "herself"):
            t = "yourself" if person == "you" else "themselves"
        # agreement after a plural-verb subject (you / they)
        prev = out[-1] if out else ""
        if prev in ("you", "they") and who[4]:
            if t in SING2PL:
                t = SING2PL[t]
            elif (t.endswith("s") and len(t) > 3 and not t.endswith("ss")
                  and t[:-1] in VERB_STEMS):
                t = t[:-1]
        out.append(t)
    return out


VERB_STEMS = set("""
feel complain show become look need require appear remain begin start stop
lose develop report breathe vomit bleed seem continue experience have
drink eat take get keep sit lie walk move stand say tell want try know hear
see wear use carry return reach suffer shiver sweat recover wake respond
""".split())


# Tier 2: light reordering. Conditional clause to the front, or to the back.
COND_RE = re.compile(r"^(.*?)[,]?\s+(if|when|until|unless|before|after)\s+(.+?)([.!]?)$", re.I)
FRONT_RE = re.compile(r"^(if|when|until|unless|before|after)\s+(.+?),\s+(.+?)([.!]?)$", re.I)


def _lc(s):
    return s[0].lower() + s[1:] if s else s


def reorder_t2(tokens, rng):
    s = detok(tokens).rstrip(".!")
    low = s.lower()
    # "If X, do Y" -> "Do Y if X": split at the comma that starts a command
    if low.startswith(("if ", "when ", "until ", "unless ", "before ", "after ")) and rng.random() < 0.6:
        for m in re.finditer(r",\s+", s):
            rest = s[m.end():]
            cond = s[:m.start()]
            if rest.split() and rest.split()[0].lower() in IMPERATIVE and not re.search(r"[,;:]", cond) and ";" not in rest:
                return tokenize(f"{rest} {_lc(cond)}.")
    # "Do Y if X" -> "If X, do Y" (only for commands, no inner punctuation)
    first = low.split()[0] if low.split() else ""
    m = re.match(r"^(.*?)\s+(if|when|until|unless|before)\s+(.+)$", s, re.I)
    if (m and (first in IMPERATIVE or low.startswith("do not")) and len(m.group(1).split()) >= 3
            and len(m.group(3).split()) >= 2 and not re.search(r"[,;:]", s)):
        return tokenize(f"{m.group(2).lower()} {m.group(3)}, {_lc(m.group(1))}.")
    # "Do X and do Y" -> "Do X. Do Y."
    if " and " in s:
        a, b = s.split(" and ", 1)
        if (first in IMPERATIVE and len(a.split()) >= 3 and len(b.split()) >= 3 and not re.search(r"[;:]", s)
                and b.split()[0].lower() in IMPERATIVE and b.split()[1].lower() not in {"it", "so"}):
            return tokenize(a.rstrip(",") + ". " + b + ".")
    return None


# ---------------------------------------------------------------- corruptions (DPO rejects)
def corruptions(src_tokens, good, slots, rng):
    """Unfaithful rewrites that stay inside the fence (so the mask can't save us)."""
    outs = []
    g = list(good)
    neg = [i for i, t in enumerate(g) if t in NEGATIONS]
    if neg:
        i = rng.choice(neg)
        outs.append(("drop-negation", g[:i] + g[i + 1:]))
    nums = [i for i, t in enumerate(g) if is_number(t)]
    if nums:
        i = rng.choice(nums)
        outs.append(("drop-number", g[:i] + g[i + 1:]))
    # drop a clause (between commas) or the tail
    cuts = [i for i, t in enumerate(g) if t in {",", ";", "and"}]
    if cuts:
        i = rng.choice(cuts)
        j = next((k for k in range(i + 1, len(g)) if g[k] in {",", ";", "."}), len(g) - 1)
        if j - i >= 2:
            outs.append(("drop-clause", g[:i] + g[j:]))
    if len(g) > 8:
        outs.append(("truncate", g[: len(g) // 2] + ["."]))
    # wrong person (glue words are always allowed, so this is the classic leak)
    if slots["who"] and slots["who"] != "you" and "you" not in g:
        wp = [("you" if t in ("they",) else "your" if t == "their" else t) for t in g]
        if wp != g:
            outs.append(("wrong-person", wp))
    # swap two content words (meaning change, same bag of words)
    cw = [i for i, t in enumerate(g) if t.isalpha() and len(t) > 3 and t not in {"your", "their", "them"}]
    if len(cw) >= 2:
        a, b = rng.sample(cw, 2)
        w = list(g)
        w[a], w[b] = w[b], w[a]
        outs.append(("swap-words", w))
    # body part put back to generic when a slot was given
    part = slots.get("part")
    if part:
        pt = tokenize(part)
        for k in range(len(g) - len(pt) + 1):
            if g[k:k + len(pt)] == pt:
                outs.append(("slot-dropped", g[:k] + ["the", "area"][: 1] + g[k + len(pt):]))
                break
    return outs


def make_examples(steps, n_per_step, tiers, seed=0, person=True):
    rng = random.Random(seed)
    ex = []
    for st in steps:
        src = tokenize(st["text"])
        for _ in range(n_per_step):
            slots, who = sample_scenario(rng, st["topic"])
            if not person:
                who = None
                slots["who"] = ""
            t1 = rewrite_t1(st["text"], slots, who)
            for tier in tiers:
                tgt = t1
                if tier == 2:  # reorder the source, then swap, so the slot phrase comes first
                    r = reorder_t2(src, rng)
                    if r is None:
                        continue
                    tgt = rewrite_t1(detok(r), slots, who)
                ex.append({"step": st["id"], "section": st["section"], "topic": st["topic"],
                           "src": st["text"], "slots": {k: v for k, v in slots.items() if not k.startswith("_")},
                           "cause": slots["_cause"], "tier": tier, "target": tgt,
                           "rejects": corruptions(src, tgt, slots, rng)})
    return ex
