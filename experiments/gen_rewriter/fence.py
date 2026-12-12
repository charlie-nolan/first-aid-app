"""Word tokenizer, copy fence and verifier for the step rewriter.

The fence: a rewrite may only use
  * words of the source step,
  * simple inflections of those words (feels->feel, is->are, his->their ...),
  * the slot words (who / body part / side / situation),
  * a closed list of GLUE words that carry no first-aid content.
Negations, numbers and units are never glue: they may appear only if the
source has them, and the verifier checks their counts match exactly.
"""
import re

TOKEN_RE = re.compile(r"[A-Za-z]+(?:'[a-z]+)?|\d+(?:[.,/-]\d+)*|[^\sA-Za-z\d]")

GLUE = set("""
you your yours yourself they them their theirs themselves the a an
it its this that these those is are was were be been being has have
do does did and or but if then so to of on in at by for with from
up down over under above below into onto out off near
. , ; : ( ) - '
""".split())

NEGATIONS = {"not", "no", "never", "don't", "doesn't", "didn't", "cannot",
             "can't", "won't", "nor", "without", "avoid", "stop"}
UNITS = {"minutes", "minute", "hours", "hour", "seconds", "second", "inches",
         "inch", "cm", "mm", "degrees", "f", "c", "ml", "liters", "liter",
         "quarts", "quart", "mg", "times", "days", "day", "percent", "%"}

# words where swapping one for another is grammar, not content
SWAP_SETS = [
    {"is", "are"}, {"was", "were"}, {"has", "have"}, {"does", "do"},
    {"he", "she", "they", "you"}, {"him", "her", "them", "you"},
    {"his", "her", "their", "your"}, {"himself", "herself", "themselves", "yourself"},
    {"he's", "she's", "they're", "you're"},
]


BODY_RE = re.compile(r"\bthe\s+(?:(?:injured|affected|fractured|wounded)\s+(?:limb|extremity|arm or leg|area|part|body part)"
                     r"|limb|extremity|arm or leg)\b", re.I)


WOUND_RE = re.compile(r"\bthe\s+(wound|injury|burn|bite|bite site|sting site|injured site|wound site|affected skin)\b", re.I)
LIMBWORD_RE = re.compile(r"\bthe\s+(?:injured\s+|affected\s+)?(arm|leg)\b", re.I)


def tokenize(text):
    return [t.lower() for t in TOKEN_RE.findall(text)]


def detok(tokens):
    out, glue_next = "", False
    for i, t in enumerate(tokens):
        if t == "-" and out and out[-1].isalpha():
            out += "-"
            glue_next = True
            continue
        if i and not glue_next and t not in ".,;:)'" and not out.endswith("("):
            out += " "
        glue_next = False
        if out.endswith((". ", "! ", "? ")) and t[:1].isalpha():
            t = t[0].upper() + t[1:]
        out += t
    if out:
        out = out[0].upper() + out[1:]
    return out


LIMB_PARTS = {"calf", "shin", "thigh", "knee", "ankle", "foot", "forearm", "arm",
              "elbow", "wrist", "hand", "leg"}


def is_number(t):
    return bool(re.fullmatch(r"\d+(?:[.,/]\d+)*", t)) or t in {
        "one", "two", "three", "four", "five", "six", "seven", "eight", "nine",
        "ten", "twenty", "thirty", "half", "once", "twice"}


def inflections(word):
    """Grammar variants of a source word (not new content)."""
    out = {word}
    for s in SWAP_SETS:
        if word in s:
            out |= s
    if len(word) > 3 and word.endswith("ies"):
        out.add(word[:-3] + "y")
    elif len(word) > 3 and word.endswith("es"):
        out |= {word[:-2], word[:-1]}
    elif len(word) > 2 and word.endswith("s") and not word.endswith("ss"):
        out.add(word[:-1])
    else:
        out |= {word + "s", word + "es"}
    return out


def slot_tokens(slots):
    toks = []
    for v in slots.values():
        if v:
            toks += tokenize(v)
    return toks


def allowed_set(src_tokens, slots):
    allowed = set(GLUE)
    for t in src_tokens:
        allowed |= inflections(t)
    allowed |= {w for t in slot_tokens(slots) for w in (t, t + "'s")}
    # negations / numbers / units only from the source itself
    src = set(src_tokens)
    for t in list(allowed):
        if (t in NEGATIONS or is_number(t) or t in UNITS) and t not in src:
            allowed.discard(t)
    return allowed


def _critical(tokens):
    c = {}
    for t in tokens:
        if t in NEGATIONS or is_number(t) or t in UNITS:
            c[t] = c.get(t, 0) + 1
    return c


STOP = GLUE | {"s", "'s", "as", "all", "any", "will", "should", "must", "can", "may"}
GENERIC = {"casualty", "casualties", "patient", "patients", "victim", "victims",
           "person", "persons", "individual", "survivor", "survivors", "member",
           "members", "service", "soldier", "soldiers", "injured", "affected",
           "limb", "limbs", "extremity", "extremities", "area", "part", "he",
           "she", "him", "her", "his", "hers", "himself", "herself"}


def content_words(tokens):
    return [t for t in tokens if t.isalpha() and t not in STOP and t not in GENERIC]


def verify(src_text, slots, out_tokens, min_coverage=1.0):
    """Return (ok, reasons). ok=False means show the verbatim step instead."""
    src = tokenize(src_text)
    reasons = []
    allowed = allowed_set(src, slots)
    bad = sorted({t for t in out_tokens if t not in allowed})
    if bad:
        reasons.append("disallowed:" + " ".join(bad[:5]))
    if _critical(src) != _critical(out_tokens):
        reasons.append("critical-mismatch")
    sc = content_words(src)
    if sc:
        outset = set()
        for t in out_tokens:
            outset |= inflections(t)
        cov = sum(1 for t in sc if t in outset) / len(sc)
        if cov < min_coverage:
            reasons.append(f"coverage:{cov:.2f}")
    # slot body part / side must appear if given and the source had a generic body word
    if slots.get("part") and ((set(tokenize(slots["part"])) & LIMB_PARTS and BODY_RE.search(src_text))
                              or (not slots.get("who") and WOUND_RE.search(src_text))):
        need = set(tokenize(slots["part"]))
        if not need <= set(out_tokens):
            reasons.append("slot-missing")
    # no repeated content: each content word at most as often as source + slots provide
    avail = {}
    for t in src + slot_tokens(slots):
        for v in inflections(t):
            avail[v] = avail.get(v, 0) + 1
    seen = {}
    for t in content_words(out_tokens):
        seen[t] = seen.get(t, 0) + 1
    rep = [t for t, c in seen.items() if c > avail.get(t, 0)]
    if rep:
        reasons.append("repeat:" + " ".join(rep[:3]))
    if len(out_tokens) > 2 * len(src) + 12:
        reasons.append("too-long")
    return (not reasons), reasons
