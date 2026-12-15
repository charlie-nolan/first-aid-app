# S3-native models (sandbox)

Experiments for the "fractal card-expert" architecture redesign. Kept apart from `pipeline/` and `firmware/`:
nothing here changes shipped code. Reuses `pipeline/speech/fasr` (data, features, CTC tokens, evaluate).

## Test 1: looped SRAM Ear vs m

Question: can one weight-tied block, looped, that fits wholly in internal SRAM, hear keywords as well as
today's m model (256 ch x 14 blocks, ~1.05 M weights, streamed from flash)?

| arm | weights | int8 SRAM (weights + per-loop BN/FiLM) | MACs/frame |
|---|---|---|---|
| m (`firstaid2m`) | 1.05 M | does not fit SRAM | ~1.0 M x 14/14 |
| `loop256x2x7` (2 shared blocks x 7 loops) | 0.215 M | 230 KB | 1.03 M |
| `loop256x3x5` | 0.286 M | 302 KB | |

Training: stage 1 LibriSpeech, stage 2 the same fine-tune mix as m (TTS 6 : LibriSpeech 1 : own-voice sets + noise),
both distilled from `firstaid2m` (KL, weight 0.5) plus auxiliary CTC at loops 3-6 so it can exit early.

Scoring: the same `fasr evaluate` on the 120 held-out device-mic clips (`me_dev/eval.jsonl`) and TTS eval.
Pass = keyword recall >= m, no more false slots per clip, no extra life-word misses, all weights in SRAM.
Never tuned on the eval clips.

    bash experiments/s3native/run_test1.sh smoke   # 10 steps: s/step, VRAM, ETA
    bash experiments/s3native/run_test1.sh         # smoke, train, eval (+ every early exit), screenshots
