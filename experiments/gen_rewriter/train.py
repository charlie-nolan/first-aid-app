"""Pipeline: build -> pretrain -> sft -> dpo -> blend sweep -> eval.

  python3 train.py --out out/public_S                # public-domain dev run
  python3 train.py --out out/public_S --smoke        # 10 steps per stage, ETA
  python3 train.py --steps ~/path/personal_steps.jsonl --corpus-extra same.jsonl --out out/aerie_S

Every stage writes <out>/<stage>.COMPLETE and is skipped next time (delete
the marker to redo). out/ is git-ignored: it holds text from the sources.
"""
import argparse
import collections
import copy
import glob
import hashlib
import json
import math
import os
import random
import time

import torch
import torch.nn.functional as F

import data
from fence import tokenize, allowed_set, verify, detok
from model import TinyLM, Vocab, build_prompt, generate, SPECIALS

HERE = os.path.dirname(os.path.abspath(__file__))
SIZES = {"S": dict(d=192, layers=4, heads=6, ff=768),
         "M": dict(d=256, layers=6, heads=8, ff=1024),
         "XS": dict(d=128, layers=3, heads=4, ff=512)}
TOPICS = ["general"] + sorted(data.TOPICS)


def log(out, msg):
    print(msg, flush=True)
    with open(os.path.join(out, "log.txt"), "a") as f:
        f.write(msg + "\n")


def done(out, stage):
    return os.path.exists(os.path.join(out, stage + ".COMPLETE"))


def mark(out, stage, info=None):
    with open(os.path.join(out, stage + ".COMPLETE"), "w") as f:
        json.dump(info or {}, f)


def split_of(section):
    h = int(hashlib.sha1(section.encode()).hexdigest(), 16) % 100
    return "test" if h < 8 else "val" if h < 14 else "train"


# ---------------------------------------------------------------- build
def stage_build(a):
    steps = data.load_steps(a.steps)
    if a.mix:   # all steps in person mode + body-part steps in body-only mode (more distinct steps)
        allst = steps
        pst = [s for s in allst if data.PERSON_RE.search(s["text"]) or data.BODY_RE.search(s["text"])
               or random.Random(s["id"]).random() < 0.15]
        bst = [s for s in allst if data.BODY_RE.search(s["text"]) or data.WOUND_RE.search(s["text"])
               or data.LIMBWORD_RE.search(s["text"]) or random.Random(s["id"]).random() < 0.1]
        ex = data.make_examples(pst, a.per_step, [1], seed=a.seed)
        ex += data.make_examples(pst, a.per_step * 4, [2], seed=a.seed + 1)
        ex += data.make_examples(bst, a.per_step * 3, [1], seed=a.seed + 2, person=False)
        ex += data.make_examples(bst, a.per_step * 12, [2], seed=a.seed + 3, person=False)
        steps = pst
    elif a.no_person:   # Charlie 12-11: subject swaps not wanted; body part / side only
        steps = [s for s in steps if data.BODY_RE.search(s["text"]) or data.WOUND_RE.search(s["text"])
                 or data.LIMBWORD_RE.search(s["text"]) or random.Random(s["id"]).random() < 0.1]
    else:
        steps = [s for s in steps if data.PERSON_RE.search(s["text"]) or data.BODY_RE.search(s["text"])
                 or random.Random(s["id"]).random() < 0.15]  # some copy-through steps
    if not a.mix:
        ex = data.make_examples(steps, a.per_step, [1], seed=a.seed, person=not a.no_person)
        ex += data.make_examples(steps, a.per_step * 4, [2], seed=a.seed + 1, person=not a.no_person)
    kept = []
    rej = collections.Counter()
    for e in ex:
        ok, r = verify(e["src"], e["slots"], e["target"])
        if ok:
            e["split"] = split_of(e["section"])
            kept.append(e)
        else:
            rej[r[0].split(":")[0]] += 1
    # leak check: no test/val section may appear in train
    tr = {e["section"] for e in kept if e["split"] == "train"}
    leak = sum(1 for e in kept if e["split"] != "train" and e["section"] in tr)
    assert leak == 0, f"holdout leak: {leak}"
    # corpus for pretraining
    corpus = []
    if a.corpus in ("public", "both"):
        for p in sorted(glob.glob(os.path.join(HERE, "../../pipeline/plb/build/extract/*/sections.json"))):
            for sec in json.load(open(p)):
                if split_of(sec["id"]) == "train" and sec.get("text"):
                    corpus.append(tokenize(sec["text"]))
    if a.corpus_extra:
        for l in open(a.corpus_extra):
            r = json.loads(l)
            if split_of(r["id"]) == "train":
                corpus.append(tokenize(r["text"]))
    cnt = collections.Counter(t for doc in corpus for t in doc)
    words = {w for w, c in cnt.items() if c >= a.min_freq}
    for e in kept:
        words |= set(tokenize(e["src"])) | set(e["target"])
        for v in e["slots"].values():
            words |= set(v.lower().split())
    vocab = sorted(words)
    json.dump(vocab, open(os.path.join(a.out, "vocab.json"), "w"))
    with open(os.path.join(a.out, "examples.jsonl"), "w") as f:
        for e in kept:
            f.write(json.dumps(e) + "\n")
    with open(os.path.join(a.out, "corpus.jsonl"), "w") as f:
        for d in corpus:
            f.write(json.dumps(d) + "\n")
    sp = collections.Counter((e["split"], e["tier"]) for e in kept)
    info = {"steps": len(steps), "examples": len(kept), "teacher_rejected": dict(rej),
            "splits": {f"{k[0]}_t{k[1]}": v for k, v in sp.items()}, "vocab": len(vocab) + len(SPECIALS),
            "corpus_tokens": sum(len(d) for d in corpus)}
    log(a.out, "build " + json.dumps(info))
    mark(a.out, "build", info)


def load_build(a):
    vocab = Vocab(json.load(open(os.path.join(a.out, "vocab.json"))))
    ex = [json.loads(l) for l in open(os.path.join(a.out, "examples.jsonl"))]
    return vocab, ex


def new_model(a, vocab):
    cfg = dict(SIZES[a.size])
    if a.moe:
        cfg["ff"] = cfg["ff"] // 2
        return TinyLM(len(vocab), ctx=a.ctx, n_exp=len(TOPICS), ff_exp=cfg["ff"] // 2, **cfg)
    return TinyLM(len(vocab), ctx=a.ctx, **cfg)


def save(model, path):
    torch.save({"cfg": model.cfg, "sd": model.state_dict()}, path)


def load(path):
    ck = torch.load(path, weights_only=False)
    m = TinyLM(**ck["cfg"])
    missing, unexpected = m.load_state_dict(ck["sd"], strict=False)
    assert not unexpected and all(k.split(".")[0] in ("cq", "ck", "gate") for k in missing), (missing, unexpected)
    return m


def run_steps(a, model, n_steps, batch_fn, loss_fn, lr, name):
    opt = torch.optim.AdamW(model.parameters(), lr=lr, weight_decay=0.01, betas=(0.9, 0.98))
    n_steps = 10 if a.smoke else n_steps
    warm = max(1, n_steps // 20)
    t0 = time.time()
    model.train()
    for step in range(n_steps):
        cur = lr * min(1, (step + 1) / warm) * 0.5 * (1 + math.cos(math.pi * step / n_steps))
        for g in opt.param_groups:
            g["lr"] = cur
        loss = loss_fn(model, batch_fn())
        opt.zero_grad()
        loss.backward()
        torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
        opt.step()
        if step % max(1, n_steps // 20) == 0 or step == n_steps - 1:
            el = time.time() - t0
            eta = el / (step + 1) * (n_steps - step - 1)
            log(a.out, f"{name} {step}/{n_steps} loss {loss.item():.4f} lr {cur:.2e} "
                       f"elapsed {el:.0f}s eta {eta:.0f}s")
    return model


def pad(seqs, val=0):
    L = max(len(s) for s in seqs)
    return torch.tensor([s + [val] * (L - len(s)) for s in seqs])


# ---------------------------------------------------------------- pretrain
def stage_pretrain(a):
    vocab, _ = load_build(a)
    docs = [json.loads(l) for l in open(os.path.join(a.out, "corpus.jsonl"))]
    stream = []
    for d in docs:
        stream += [vocab.stoi["<lm>"]] + vocab.enc(d)
    stream = torch.tensor(stream)
    model = new_model(a, vocab)
    log(a.out, f"model params {model.n_params():,} active {model.n_params(True):,}")
    T = a.ctx
    rng = torch.Generator().manual_seed(a.seed)

    def batch():
        i = torch.randint(0, len(stream) - T - 1, (a.bs,), generator=rng)
        x = torch.stack([stream[j:j + T + 1] for j in i])
        return x

    def loss_fn(m, x):
        lg = m(x[:, :-1])
        return F.cross_entropy(lg.reshape(-1, lg.shape[-1]), x[:, 1:].reshape(-1))

    run_steps(a, model, a.pre_steps, batch, loss_fn, 1e-3, "pretrain")
    save(model, os.path.join(a.out, "pretrain.pt"))
    mark(a.out, "pretrain")


# ---------------------------------------------------------------- sft
def encode_example(vocab, e, target=None):
    p = build_prompt(vocab, tokenize(e["src"]), e["slots"], e["tier"])
    t = vocab.enc(target if target is not None else e["target"]) + [vocab.stoi["<eos>"]]
    return p, t


def fence_mask(vocab, batch):
    m = torch.zeros(len(batch), len(vocab), dtype=torch.bool)
    for i, e in enumerate(batch):
        ids = vocab.enc(sorted(allowed_set(tokenize(e["src"]), e["slots"])))
        m[i, ids] = True
        m[i, vocab.stoi["<eos>"]] = True
    return m


def seq_logp(model, vocab, pairs, topics, allowed=None):
    """Sum log p(target | prompt) for each (prompt, target), pointer-generator."""
    seqs = [p + t for p, t in pairs]
    x = pad(seqs)
    n_prompt = torch.tensor([len(p) for p, _ in pairs])
    lp = model.logprobs(x[:, :-1], topics, n_prompt, allowed)
    tgt = x[:, 1:]
    mask = torch.zeros_like(tgt, dtype=torch.float)
    for i, (p, t) in enumerate(pairs):
        mask[i, len(p) - 1:len(p) - 1 + len(t)] = 1
    tok = lp.gather(-1, tgt.unsqueeze(-1)).squeeze(-1)
    return (tok * mask).sum(1), mask.sum(1)


def topic_ids(batch):
    return torch.tensor([TOPICS.index(e["topic"]) if e["topic"] in TOPICS else 0 for e in batch])


def stage_sft(a):
    vocab, ex = load_build(a)
    train = [e for e in ex if e["split"] == "train"]
    # tier 2 is rarer: upsample so both tiers get trained
    t2 = [e for e in train if e["tier"] == 2]
    pool = train + t2 * max(0, min(3, len(train) // max(1, 4 * len(t2)) - 1))
    model = load(os.path.join(a.out, "pretrain.pt"))
    rng = random.Random(a.seed)

    def batch():
        return rng.sample(pool, a.bs)

    def loss_fn(m, b):
        lp, n = seq_logp(m, vocab, [encode_example(vocab, e) for e in b], topic_ids(b), fence_mask(vocab, b))
        return -(lp.sum() / n.sum())

    run_steps(a, model, a.sft_steps, batch, loss_fn, 5e-4, "sft")
    save(model, os.path.join(a.out, "sft.pt"))
    mark(a.out, "sft", {"pool": len(pool)})


# ---------------------------------------------------------------- dpo
def stage_dpo(a):
    vocab, ex = load_build(a)
    train = [e for e in ex if e["split"] == "train"]
    sft = load(os.path.join(a.out, "sft.pt"))
    pairs = []  # (example, chosen, rejected, kind)
    for e in train:
        for kind, r in e["rejects"]:
            if r != e["target"]:
                pairs.append((e, e["target"], r, kind))
    # on-policy near misses: sample inside the fence, keep samples that fail the verifier
    rng = random.Random(a.seed)
    g = torch.Generator().manual_seed(a.seed)
    probe = rng.sample(train, min(len(train), 20 if a.smoke else a.onpolicy))
    n_on = 0
    for e in probe:
        src = tokenize(e["src"])
        allowed = vocab.enc(sorted(allowed_set(src, e["slots"])))
        p = build_prompt(vocab, src, e["slots"], e["tier"])
        for _ in range(4):
            out = vocab.dec(generate(sft, vocab, p, allowed, TOPICS.index(e["topic"]) if e["topic"] in TOPICS else 0,
                                     temperature=1.0, gen=g))
            ok, _ = verify(e["src"], e["slots"], out)
            if not ok and out != e["target"] and out:
                pairs.append((e, e["target"], out, "on-policy"))
                n_on += 1
                break
    log(a.out, f"dpo pairs {len(pairs)} (on-policy {n_on}) kinds {collections.Counter(k for *_, k in pairs)}")
    ref = copy.deepcopy(sft).eval()
    for p_ in ref.parameters():
        p_.requires_grad_(False)
    model = sft

    def batch():
        return rng.sample(pairs, min(a.bs, len(pairs)))

    def loss_fn(m, b):
        es = [x[0] for x in b]
        ch = [encode_example(vocab, e, c) for e, c, _, _ in b]
        rj = [encode_example(vocab, e, r) for e, _, r, _ in b]
        tp = topic_ids(es)
        fm = fence_mask(vocab, es)
        lc, nc = seq_logp(m, vocab, ch, tp, fm)
        lr_, _ = seq_logp(m, vocab, rj, tp, fm)
        with torch.no_grad():
            rc, _ = seq_logp(ref, vocab, ch, tp, fm)
            rr, _ = seq_logp(ref, vocab, rj, tp, fm)
        logits = a.beta * ((lc - rc) - (lr_ - rr))
        dpo = -F.logsigmoid(logits).mean()
        rpo = -(lc / nc).mean()          # keep the chosen likely (cyberdeck v3 rpo)
        return dpo + a.rpo * rpo

    run_steps(a, model, a.dpo_steps, batch, loss_fn, a.dpo_lr, "dpo")
    save(model, os.path.join(a.out, "dpo.pt"))
    # did the weights move?
    s0, s1 = load(os.path.join(a.out, "sft.pt")).state_dict(), model.state_dict()
    tot = moved = 0
    dn = n0 = 0.0
    for k in s0:
        d = (s1[k] - s0[k]).abs() > 1e-2 * (s0[k].abs() + 1e-3)   # moved by >1%
        moved += int(d.sum())
        tot += d.numel()
        dn += float((s1[k] - s0[k]).pow(2).sum())
        n0 += float(s0[k].pow(2).sum())
    info = {"pairs": len(pairs), "on_policy": n_on, "weights_moved_1pct": round(100 * moved / tot, 2),
            "rel_l2_change": round((dn / n0) ** 0.5, 4)}
    log(a.out, "dpo " + json.dumps(info))
    mark(a.out, "dpo", info)


# ---------------------------------------------------------------- eval
def evaluate(a, model, vocab, exs, n=None, fenced=True, review=None):
    rng = random.Random(1)
    exs = rng.sample(exs, min(len(exs), n)) if n else exs
    res = collections.defaultdict(lambda: [0, 0])
    exact = collections.defaultdict(lambda: [0, 0])
    reasons = collections.Counter()
    for e in exs:
        src = tokenize(e["src"])
        allowed = vocab.enc(sorted(allowed_set(src, e["slots"]))) if fenced else None
        p = build_prompt(vocab, src, e["slots"], e["tier"])
        out = vocab.dec(generate(model, vocab, p, allowed, TOPICS.index(e["topic"]) if e["topic"] in TOPICS else 0))
        ok, r = verify(e["src"], e["slots"], out)
        keys = [e["tier"]] + ([f"{e['tier']}b"] if not e["slots"].get("who") else [])
        for k in keys:
            res[k][0] += ok
            res[k][1] += 1
            exact[k][0] += out == e["target"]
            exact[k][1] += 1
        if not ok:
            reasons[r[0].split(":")[0]] += 1
        if review is not None:
            review.append({"tier": e["tier"], "slots": e["slots"], "source": e["src"],
                           "rewrite": detok(out), "verifier": "pass" if ok else "FAIL " + ";".join(r),
                           "shown": detok(out) if ok else e["src"]})
    return ({f"t{k}_pass": round(v[0] / v[1], 3) for k, v in sorted(res.items(), key=str)}
            | {f"t{k}_exact": round(v[0] / v[1], 3) for k, v in sorted(exact.items(), key=str)}
            | {"fail_reasons": dict(reasons)})


def pref_acc(model, vocab, exs, n=200):
    """How often the model prefers the faithful rewrite over each corruption."""
    rng = random.Random(2)
    acc = collections.defaultdict(lambda: [0, 0])
    for e in rng.sample(exs, min(n, len(exs))):
        for kind, r in e["rejects"]:
            tp = topic_ids([e])
            fm = fence_mask(vocab, [e])
            lc, _ = seq_logp(model, vocab, [encode_example(vocab, e)], tp, fm)
            lr_, _ = seq_logp(model, vocab, [encode_example(vocab, e, r)], tp, fm)
            acc[kind][0] += int(lc > lr_)
            acc[kind][1] += 1
    return {k: round(v[0] / v[1], 3) for k, v in sorted(acc.items())}


def blend(sft, dpo, w):
    m = copy.deepcopy(sft)
    s0, s1 = sft.state_dict(), dpo.state_dict()
    m.load_state_dict({k: (1 - w) * s0[k] + w * s1[k] for k in s0})
    return m


@torch.no_grad()
def stage_eval(a):
    vocab, ex = load_build(a)
    val = [e for e in ex if e["split"] == "val"]
    test = [e for e in ex if e["split"] == "test"]
    sft = load(os.path.join(a.out, "sft.pt"))
    dpo = load(os.path.join(a.out, "dpo.pt"))
    nval = 12 if a.smoke else a.n_val
    sweep = {}
    for i in range(11):
        w = i / 10
        m = blend(sft, dpo, w)
        r = evaluate(a, m, vocab, val, nval)
        score = ((r.get("t1b_pass", 0) + r.get("t2b_pass", 0)) / 2 if "t1b_pass" in r
                 else (r.get("t1_pass", 0) + r.get("t2_pass", 0)) / 2)
        sweep[f"{w:.1f}"] = r | {"score": round(score, 3)}
        log(a.out, f"blend dpo={w:.1f} {json.dumps(r)}")
    best = max(sweep, key=lambda k: (sweep[k]["score"], -abs(float(k) - 0.5)))
    m = blend(sft, dpo, float(best))
    save(m, os.path.join(a.out, "final.pt"))
    ntest = 12 if a.smoke else a.n_test
    review = []
    final = {
        "best_blend_dpo_weight": float(best),
        "test_fenced": evaluate(a, m, vocab, test, ntest, True, review),
        "test_unfenced": evaluate(a, m, vocab, test, ntest, False),
        "test_sft_fenced": evaluate(a, sft, vocab, test, ntest, True),
        "pref_acc_sft": pref_acc(sft, vocab, test, 40 if a.smoke else 300),
        "pref_acc_final": pref_acc(m, vocab, test, 40 if a.smoke else 300),
        "params": m.n_params(), "active_params": m.n_params(True),
        "int8_mb": round(m.n_params(True) / 1e6, 2),
        "sweep": sweep,
    }
    json.dump(final, open(os.path.join(a.out, "metrics.json"), "w"), indent=1)
    with open(os.path.join(a.out, "review.jsonl"), "w") as f:
        for r in review:
            f.write(json.dumps(r) + "\n")
    log(a.out, "final " + json.dumps({k: v for k, v in final.items() if k != "sweep"}))
    mark(a.out, "eval")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--steps", default="public")
    ap.add_argument("--corpus", default="public", choices=["public", "none", "both"])
    ap.add_argument("--corpus-extra", default=None)
    ap.add_argument("--out", required=True)
    ap.add_argument("--size", default="S", choices=list(SIZES))
    ap.add_argument("--moe", action="store_true")
    ap.add_argument("--no-person", action="store_true")
    ap.add_argument("--mix", action="store_true")
    ap.add_argument("--ctx", type=int, default=160)
    ap.add_argument("--bs", type=int, default=32)
    ap.add_argument("--per-step", type=int, default=4)
    ap.add_argument("--min-freq", type=int, default=10)
    ap.add_argument("--pre-steps", type=int, default=3000)
    ap.add_argument("--sft-steps", type=int, default=3000)
    ap.add_argument("--dpo-steps", type=int, default=600)
    ap.add_argument("--dpo-lr", type=float, default=5e-5)
    ap.add_argument("--beta", type=float, default=0.1)
    ap.add_argument("--rpo", type=float, default=0.2)
    ap.add_argument("--onpolicy", type=int, default=600)
    ap.add_argument("--n-val", type=int, default=80)
    ap.add_argument("--n-test", type=int, default=300)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--only", default=None)
    ap.add_argument("--device-threads", type=int, default=0)
    a = ap.parse_args()
    if a.device_threads:
        torch.set_num_threads(a.device_threads)
    os.makedirs(a.out, exist_ok=True)
    torch.manual_seed(a.seed)
    for name, fn in [("build", stage_build), ("pretrain", stage_pretrain), ("sft", stage_sft),
                     ("dpo", stage_dpo), ("eval", stage_eval)]:
        if a.only and name != a.only:
            continue
        if done(a.out, name) and not a.only:
            log(a.out, f"skip {name} (COMPLETE)")
            continue
        fn(a)


if __name__ == "__main__":
    main()
