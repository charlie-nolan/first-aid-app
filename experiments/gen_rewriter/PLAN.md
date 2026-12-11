# Tiny generative step rewriter: plan v1 (2026-12-11)

Experiment only. Standing rule stands: no generative output on shipped cards until Charlie changes it.

## The task
Input: one verbatim source step + filled voice slots (body part, side, who: you/them/child, situation).
Output: the same step reworded for this case, e.g. "Elevate the limb above the heart" -> "Raise your left calf above your heart"... except "Raise" is not in the source, so the fenced model would say "Elevate your left calf above your heart".

## Model (decoder-only transformer, word-level vocab)
| | S (first) | M (second) |
|---|---|---|
| width x layers | 192 x 4 | 256 x 6 |
| vocab | ~3k words from the library + slot words | same |
| params | ~2.4 M | ~5.5 M |
| int8 size | ~2.4 MB (PSRAM) | ~5.5 MB (PSRAM, Plus only) |
| KV cache, 128 tokens | ~200 KB | ~400 KB |

Word-level vocab, not BPE: every output token is a whole word, so the copy fence and the verifier work on words.

## Speed estimate on the S3 (to be measured by the firmware thread)
Basis: our ASR runs ~106 M multiply-adds/s on the board today (52 M/s of audio at 0.49 RTF), PSRAM ~89 MB/s, prior art Ivy (19.7 M Q4, 5.5 tok/s).
- Each new token reads all weights once: S = 2.4 MB / 89 MB/s ~ 27 ms, compute ~20 ms, overlapped with the existing double-buffered prefetch -> **~15-30 tokens/s for S, ~6-12 for M**.
- Prompt (~60 tokens) is batched, compute-bound: S ~1-1.4 s.
- One step (~25 output tokens): **~2-2.5 s for S**. Run it while the person reads the previous step, so it costs no visible wait.

## Fences (three layers)
1. Copy-constrained decoding: logits masked to words in the source step + the slot words + a closed list of ~40 glue words (your, their, the, a, it, them, is, are, and...). "not", "no", "never", numbers and units are NOT glue: they may appear only if the source has them.
2. Training: SFT, then DPO on faithful vs unfaithful pairs.
3. On-device verifier, fail = show the verbatim step: every word allowed; negations, numbers and units match the source in count; content-word coverage >= threshold (no dropped clauses); slot words only where the source had the generic word.

Honest caveat: with tight fences the output is close to the source with swaps. What the experiment measures is how much freedom (agreement, person shift, light reordering) the model can take before meaning drifts.

## Training recipe (Charlie's cyberdeck pipeline, scaled down)
1. Domain pretrain on public-domain first-aid/survival text (~1-2 M words; cyberdeck used ~15 M tokens).
2. SFT on (step, slots) -> rewrite. Targets from a local teacher via Ollama on the PC, run under the same fence, filtered by the verifier, plus rule-based targets. Holdout = whole cards, with a leak check.
3. On-policy DPO: sample 8 rewrites per prompt from the SFT model. Chosen = passes verifier with best coverage. Rejected = the model's top-ranked sample that fails (the cyberdeck near-miss rule, adapted). Plus synthetic corruptions: drop "not", change a number, wrong body part/side, drop a clause.
4. 70/30 SFT/DPO weight soup, "did the weights move" gate (v2 DPO moved 0.37% and scored the same as SFT), int8 calibration on real steps, checkpoint averaging.
Tooling carried over: 10-step smoke test with VRAM/ETA, .COMPLETE skip markers.

## Time on the RTX 3070
Pretrain + SFT + DPO on a 2.4 M model: minutes each. The long part is teacher data: ~5k rewrites x ~2 s ~ 3 h of Ollama.

## Metrics (each run saves a metrics-only PNG, date_what_runN_testN)
- Verifier pass rate (target >= 90%).
- Meaning drift: Charlie reviews 100 held-out rewrites (target <= 2% changed meaning, 0 on life-threat cards).
- Tokens/s on the board (target >= 15 for S).

## Phases
- P0 (cloud, now, no personal text): tokenizer, model, fence mask, verifier, corruption generator, SFT+DPO loop, smoke-tested on public-domain text. Host-C reference decoder + spec for the firmware thread.
- P1 (PC via Remote Control, needs Charlie's go): teacher data from the personal library (stays on the PC, never committed), full runs, metrics PNG, review sheet.
- P2 (firmware thread): port the decoder, measure tokens/s.
