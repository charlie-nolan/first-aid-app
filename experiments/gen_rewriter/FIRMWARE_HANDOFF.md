# Rewriter decoder: handoff to the firmware thread (experiment, not for shipped cards)

Ask: port `c/grw.c` to the S3 as a bench app and report tokens/s. No UI work.

Files (public-text model, safe to commit/flash): `/mnt/project-files/gen-rewriter/run2_public/`
model.grw (3.76 MB, GRW1 int8, 16-byte aligned), parity.bin (40 cases), vocab.txt.
Host reference: `cc -O2 -o grw c/grw.c -lm && ./grw model.grw parity.bin` -> `parity 40/40`.

Model: word-level decoder-only transformer, d=192, 4 layers, 6 heads, ff 768, ctx 160,
vocab 9371, plus a pointer (copy) head. Per token it reads all layer weights once
(~1.8 MB) plus ONE row of the 9371 x 192 embedding table; the output step only
scores the fenced words (~30-80 rows) and EOS, never all 9371. So tok/pos can stay in
mmapped flash; layer weights go to PSRAM.

Please measure on the bench board (plain 8 MB) and, if easy, on the Plus:
1. parity 40/40 on device (bit-exact not required; same output ids is the bar)
2. prompt tokens/s and output tokens/s separately (prompts are ~40-70 tokens, outputs ~20-40)
3. ms per step end to end, and peak internal RAM / PSRAM used
4. with and without your fused int8 kernel + double-buffered prefetch, if that's quick

Estimate from the plan: ~15-30 output tokens/s, ~2-2.5 s per step.
