# Tiny generative step rewriter (experiment)

Experiment only. Shipped cards stay verbatim; nothing here goes on the device
until Charlie changes the "never writes its own advice" rule. Plan and estimates: PLAN.md.

A ~2-4M-param word-level transformer rewrites one verbatim manual step for the
filled voice slots ("the injured limb" -> "your left calf"), fenced three ways:
copy-only decoding mask, SFT + DPO on faithful-vs-unfaithful pairs, and a
verifier that falls back to the verbatim step.

| file | what |
|---|---|
| fence.py | word tokenizer, copy fence (allowed words), verifier |
| data.py | step extraction, hiking scenarios, rule teacher (tier 1 swaps/agreement, tier 2 light reorder), DPO corruptions |
| model.py | tiny GPT (optional per-topic MoE FFN), fenced decode |
| train.py | build -> pretrain -> sft -> dpo -> 11-blend sweep -> eval, `.COMPLETE` markers, `--smoke` |
| export.py | int8 GRW1 export + parity cases for the C decoder |
| c/grw.c | portable C reference decoder (KV cache, scores only the fenced words) |

Public dev run (public-domain manuals in pipeline/plb/build/extract):

    python3 train.py --out out/public_S --smoke   # 10 steps per stage
    python3 train.py --out out/public_S
    python3 export.py out/public_S && cc -O2 -o grw c/grw.c -lm && ./grw out/public_S/model.grw out/public_S/parity.bin

Personal sources (Aerie, Red Cross) run on Charlie's PC only: `--steps <steps.jsonl>
--corpus-extra <passages.jsonl>`. Everything made from them stays in out/ (git-ignored).
