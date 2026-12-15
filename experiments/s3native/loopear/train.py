"""Train the looped Ear with CTC (+ optional distillation from a trained m teacher).

Based on fasr.train (same data, augmentation, pause file, resume, wall-clock budget), with:
  * --size loop<C>x<U>x<L>  (any fasr size also works, for a like-for-like baseline)
  * --teacher RUN --kd W : add W x KL(teacher || student) per frame (teacher = that run's best.pt)
  * auxiliary CTC at earlier loop exits (--exits), weight --exit-w, so early exit works
  * --smoke N : run N steps, print step time, GPU memory and the ETA for the budget, then stop
  * writes <run>/.COMPLETE when a run finishes its budget (reruns then skip it)

    PYTHONPATH=pipeline/speech:experiments/s3native python -m loopear.train --run s3n-loop256x2x7 \
        --size loop256x2x7 --teacher firstaid2m --kd 0.5 --train ...:6 --train ...:1 --dev ... --hours 3
"""
from __future__ import annotations

import argparse
import math
import os
import random
import time
from pathlib import Path

import torch
import torch.nn.functional as F

from fasr.data import Augment, G2P, SpeechSet, collate, read_manifest, spec_augment, weighted_sampler
from fasr.features import logmel_torch
from fasr.phones import BLANK
from fasr.train import Pauser, evaluate, feature_stats, move_opt

from .model import LoopedEar, make_model
from .qat import load_plain, plain_state

WORK = Path(os.environ.get("WORK", "/mnt/data/first-aid-gpu"))


def load_run(run: str, dev) -> torch.nn.Module:
    d = torch.load(WORK / "speech" / "runs" / run / "best.pt", map_location=dev)
    m = make_model(d.get("size", "s"))
    m.load_compat(d["model"])
    return m.to(dev).eval()


def main(argv=None):
    ap = argparse.ArgumentParser(prog="loopear.train")
    ap.add_argument("--run", required=True)
    ap.add_argument("--train", action="append", required=True, help="manifest[:weight]")
    ap.add_argument("--dev", required=True)
    ap.add_argument("--size", default="loop256x2x7")
    ap.add_argument("--init", help="run whose best.pt starts the student (stage 2 warm start)")
    ap.add_argument("--teacher", help="run whose best.pt is the distillation teacher (e.g. firstaid2m)")
    ap.add_argument("--kd", type=float, default=0.5, help="distillation weight (0 = CTC only)")
    ap.add_argument("--exits", default="", help="comma list of loop numbers with an auxiliary CTC loss "
                    "(default: every loop from half way to the last-but-one)")
    ap.add_argument("--exit-w", type=float, default=0.3)
    ap.add_argument("--hours", type=float, default=3.0)
    ap.add_argument("--bs", type=int, default=48)
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--noise-dir", type=Path)
    ap.add_argument("--mic-eq", type=Path)
    ap.add_argument("--ckpt-min", type=float, default=10)
    ap.add_argument("--eval-min", type=float, default=30)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--spans", type=Path, help="jsonl {wav, spans:[[word,t0,t1],...]} (loopear.spans): adds the "
                    "in-flow word loss on the 64-value Ear output")
    ap.add_argument("--emb-w", type=float, default=0.5, help="weight of the word loss")
    ap.add_argument("--emb-temp", type=float, default=0.07)
    ap.add_argument("--qat", action="store_true", help="int8 fake-quant on conv weights from step 0")
    ap.add_argument("--cpu", action="store_true")
    ap.add_argument("--smoke", type=int, default=0, help="run this many steps, report speed/VRAM/ETA, exit")
    a = ap.parse_args(argv)

    run = WORK / "speech" / "runs" / a.run
    run.mkdir(parents=True, exist_ok=True)
    if (run / ".COMPLETE").exists() and not a.smoke:
        print(f"{a.run}: .COMPLETE exists, skipping"); return
    log = (run / ("smoke.txt" if a.smoke else "log.txt")).open("a")

    def say(*s):
        msg = time.strftime("%m-%d %H:%M:%S ") + " ".join(str(x) for x in s)
        print(msg, flush=True)
        log.write(msg + "\n"); log.flush()

    dev = torch.device("cpu" if a.cpu or not torch.cuda.is_available() else "cuda")
    if dev.type == "cuda" and os.environ.get("S3N_GPU_GB"):     # hard VRAM cap when sharing the GPU
        cap = float(os.environ["S3N_GPU_GB"]) * 2**30 / torch.cuda.get_device_properties(0).total_memory
        torch.cuda.set_per_process_memory_fraction(min(1.0, cap))
    g2p = G2P()
    items = []
    for spec in a.train:
        path, _, w = spec.partition(":")
        its = read_manifest(Path(path), g2p)
        for it in its:
            it["w"] *= float(w or 1) / max(1, len(its)) * 1e4
        items += its
    dev_items = read_manifest(Path(a.dev), g2p)
    if not items:
        raise SystemExit("no training utterances")

    model = make_model(a.size).to(dev)
    looped = isinstance(model, LoopedEar)
    if looped:
        exits = [int(x) for x in a.exits.split(",") if x] or list(range(max(1, model.n_loops // 2), model.n_loops))
    else:
        exits = []
    teacher = load_run(a.teacher, dev) if a.teacher and a.kd > 0 else None

    spans, wid = {}, {}
    if a.spans:
        import json
        for line in a.spans.read_text().splitlines():
            if line.strip():
                r = json.loads(line)
                spans[str(r["wav"])] = [(w, int(t0), int(t1)) for w, t0, t1 in r["spans"]]
                for w, *_ in r["spans"]:
                    wid.setdefault(w, len(wid))
        model.word_table = torch.nn.Parameter(torch.randn(len(wid) + 1, 64, device=dev) * 0.1)   # + other
        say(f"word loss: {len(spans)} clips with spans, {len(wid)} words, weight {a.emb_w}")

    if a.qat:
        from .qat import enable
        say(f"QAT: int8 fake quant on {enable(model)} conv layers")

    ck = run / "ckpt.pt"
    state = {"step": 0, "secs": 0.0, "best": 9.9}
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=1e-2)
    if ck.exists() and not a.smoke:
        d = torch.load(ck, map_location=dev)
        model.load_compat(load_plain(model, d["model"])); opt.load_state_dict(d["opt"]); state = d["state"]
        say(f"resumed {a.run} at step {state['step']}, {state['secs']/3600:.2f} h done, best PER {state['best']:.3f}")
    else:
        if a.init:
            d = torch.load(WORK / "speech" / "runs" / a.init / "best.pt", map_location=dev)
            model.load_compat(load_plain(model, d["model"]))
            say(f"init from {a.init}/best.pt")
            # keep the init run's normalisation (mu/sd came with its weights)
        elif teacher is not None:   # same input normalisation as the teacher
            model.mu.copy_(teacher.mu); model.sd.copy_(teacher.sd)
        else:
            mu, sd = feature_stats(items)
            model.mu.copy_(mu); model.sd.copy_(sd)
        extra = f", budget {model.budget()}" if looped else ""
        say(f"new run {a.run}: size {a.size}, {model.n_params()/1e6:.3f} M weights{extra}, exits {exits}, "
            f"teacher {a.teacher if teacher is not None else '-'} kd {a.kd}, {len(items)} train, {len(dev_items)} dev, {dev}")

    budget = a.hours * 3600

    def lr_at(s):
        f = s / budget
        return a.lr * (f / 0.03 if f < 0.03 else 0.5 * (1 + math.cos(math.pi * min(1.0, (f - 0.03) / 0.97))))

    def save(path=ck):
        tmp = path.with_suffix(".tmp")
        torch.save({"model": plain_state(model), "opt": opt.state_dict(), "state": state, "size": a.size,
                    "teacher": a.teacher, "kd": a.kd, "exits": exits}, tmp)
        os.replace(tmp, path)

    pauser = Pauser(Path(os.environ.get("FASR_PAUSE_FILE", WORK / "PAUSE_GPU")))
    ctc = torch.nn.CTCLoss(blank=BLANK, zero_infinity=True, reduction="none")
    scaler = torch.amp.GradScaler(enabled=dev.type == "cuda")
    rng = random.Random(state["step"])
    aug = Augment(a.noise_dir, seed=state["step"], mic_eq=a.mic_eq)
    last_ck = last_ev = time.time()
    t_mark = time.time()
    model.train()
    smoke_t0 = None
    w0 = {k: v.detach().clone() for k, v in model.state_dict().items() if v.dtype.is_floating_point}

    def ctc_loss(lp, Y, fl, yl):
        l = ctc(lp.float().transpose(0, 1), Y, fl, yl)
        return (l / yl.clamp(min=1)).mean()

    try:
        def used():
            return state["secs"] + time.time() - t_mark

        while used() < budget and not pauser.stop:
            dl = torch.utils.data.DataLoader(SpeechSet(items, aug), batch_size=a.bs, collate_fn=collate,
                                             sampler=weighted_sampler(items, 20000), num_workers=a.workers)
            for X, xl, Y, yl, ids_b in dl:
                if pauser.stop or used() >= budget:
                    break
                if pauser.wanted():
                    state["secs"] += time.time() - t_mark
                    save(); say("paused (GPU wanted elsewhere): checkpoint saved, GPU memory freed")
                    model.cpu(); move_opt(opt, "cpu")
                    if teacher is not None:
                        teacher.cpu()
                    torch.cuda.empty_cache()
                    while pauser.wanted() and not pauser.stop:
                        time.sleep(15)
                    model.to(dev); move_opt(opt, dev)
                    if teacher is not None:
                        teacher.to(dev)
                    say("resumed after pause"); t_mark = time.time()
                    break
                with torch.no_grad():
                    f = logmel_torch(X.to(dev, non_blocking=True))
                    f = torch.stack([spec_augment(f[i], rng) for i in range(len(f))])
                fl = model.out_len(1 + (xl - 400) // 160).to(dev)
                Y, yl = Y.to(dev), yl.to(dev)
                for g in opt.param_groups:
                    g["lr"] = lr_at(state["secs"] + time.time() - t_mark)
                with torch.autocast(dev.type, enabled=dev.type == "cuda"):
                    if looped:
                        hx, tx = model.trunk(f, exits=tuple(exits))
                        lp, taps = model.logp(hx), {k: model.logp(v) for k, v in tx.items()}
                    else:
                        hx, lp, taps = None, model(f), {}
                    if teacher is not None:
                        with torch.no_grad():
                            tlp = teacher(f)
                loss = ctc_loss(lp, Y, fl, yl)
                parts = {"ctc": loss.item()}
                if taps:
                    aux = sum(ctc_loss(v, Y, fl, yl) for v in taps.values()) / len(taps)
                    loss = loss + a.exit_w * aux
                    parts["exit"] = aux.item()
                if teacher is not None:
                    T = min(lp.shape[1], tlp.shape[1])
                    mask = (torch.arange(T, device=dev)[None, :] < fl[:, None]).float()
                    kl = F.kl_div(lp[:, :T].float(), tlp[:, :T].float(), log_target=True, reduction="none").sum(-1)
                    kd = (kl * mask).sum() / mask.sum().clamp(min=1)
                    loss = loss + a.kd * kd
                    parts["kd"] = kd.item()
                if spans and hx is not None and a.emb_w > 0:
                    # Same scoring as the flow: a word is heard by its BEST frames (soft max over the span),
                    # and frames outside every word belong to an "other" class so silence and fillers stop
                    # lighting up card words (fewer false hits). Every other word is a negative (repel).
                    em = model.embed(hx.float())                 # [B, 64, T] unit-norm frames
                    Wt = F.normalize(model.word_table, dim=1)    # [n_words + 1, 64], last row = other
                    logits, ys = [], []
                    for bi, it in enumerate(ids_b):
                        T_b = int(fl[bi])
                        inside = torch.zeros(T_b, dtype=torch.bool, device=dev)
                        for w, t0, t1 in spans.get(str(items[it]["wav"]), ()):
                            t1 = min(t1, T_b)
                            if t1 > t0:
                                sim = em[bi, :, t0:t1].T @ Wt.T / a.emb_temp            # [frames, words]
                                logits.append(torch.logsumexp(sim, 0) - math.log(t1 - t0)); ys.append(wid[w])
                                inside[t0:t1] = True
                        out = torch.nonzero(~inside).flatten()
                        if len(out):
                            pick = out[torch.randperm(len(out), device=dev)[:4]]
                            logits += list(em[bi, :, pick].T @ Wt.T / a.emb_temp); ys += [len(wid)] * len(pick)
                    if logits:
                        wl = F.cross_entropy(torch.stack(logits), torch.tensor(ys, device=dev))
                        loss = loss + a.emb_w * wl
                        parts["word"] = wl.item()
                opt.zero_grad(set_to_none=True)
                scaler.scale(loss).backward()
                scaler.unscale_(opt)
                torch.nn.utils.clip_grad_norm_(model.parameters(), 5.0)
                scaler.step(opt); scaler.update()
                state["step"] += 1
                now = time.time()
                if a.smoke:
                    if state["step"] == 2:
                        smoke_t0 = now          # skip warm-up steps
                    if state["step"] >= a.smoke:
                        n = state["step"] - 2
                        per = (now - smoke_t0) / max(1, n)
                        mem = torch.cuda.max_memory_allocated() / 2**20 if dev.type == "cuda" else 0
                        moved = sum((model.state_dict()[k] - v).abs().sum().item() for k, v in w0.items())
                        say(f"SMOKE ok: {state['step']} steps, {per:.3f} s/step, peak GPU {mem:.0f} MiB, "
                            f"loss {loss.item():.3f} {parts}, weights moved {moved:.1f}, "
                            f"budget {a.hours} h = ~{int(budget / max(per, 1e-6))} steps")
                        return
                    continue
                if state["step"] % 100 == 0:
                    say(f"step {state['step']} loss {loss.item():.3f} {parts} lr {opt.param_groups[0]['lr']:.2e} "
                        f"{(state['secs'] + now - t_mark)/3600:.2f}/{a.hours} h")
                if now - last_ev > a.eval_min * 60:
                    per = evaluate(model, dev_items, dev)
                    model.train()
                    say(f"dev phone error {per:.3f} (best {state['best']:.3f})")
                    if per < state["best"]:
                        state["best"] = per; save(run / "best.pt")
                    last_ev = time.time()
                if now - last_ck > a.ckpt_min * 60:
                    state["secs"] += now - t_mark; t_mark = now
                    save(); last_ck = now
    except KeyboardInterrupt:
        pauser.stop = True
    if a.smoke:
        say(f"SMOKE stopped early at step {state['step']}"); return
    state["secs"] += time.time() - t_mark
    per = evaluate(model, dev_items, dev)
    if per < state["best"]:
        state["best"] = per; save(run / "best.pt")
    save()
    moved = sum((model.state_dict()[k] - v).abs().sum().item() for k, v in w0.items())
    say(f"{'stopped' if pauser.stop else 'finished'}: dev phone error {per:.3f}, best {state['best']:.3f}, "
        f"weights moved {moved:.1f}")
    if not pauser.stop:
        (run / ".COMPLETE").write_text(time.strftime("%Y-%m-%d %H:%M:%S\n"))


if __name__ == "__main__":
    main()
