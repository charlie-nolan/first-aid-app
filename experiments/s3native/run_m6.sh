#!/usr/bin/env bash
# M6: train the looped Ear INSIDE the flow, then count the bank and score it with the harness.
#   bash experiments/s3native/run_m6.sh [spans|train|score|all]
# Needs: M2 scenarios ($W/scen/scenarios.jsonl), the kept pretrain (s3n-<size>-pre), firstaid2m.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$HERE/../../pipeline/gpu/common.sh"
activate
export PYTHONPATH="$REPO/pipeline/speech:$REPO/experiments/s3native${PYTHONPATH:+:$PYTHONPATH}"
cd "$REPO"
SP="$WORK/speech"; W="$SP/s3native"
SIZE="${SIZE:-loop256x2x7}"; RUN="s3n-$SIZE-flow"
SCEN="$W/scen/scenarios.jsonl"
ME=(); for m in "$SP/me/train.jsonl:3" "$SP/me/labelled.jsonl:2" "$SP/me_dev/train.jsonl:4" "$SP/me_dev/labelled.jsonl:2"; do
  [ -s "${m%:*}" ] && ME+=(--train "$m"); done
noise=(); [ -d "$SP/me_dev/noise" ] && noise=(--noise-dir "$SP/me_dev/noise")
s_spans() { wait_for_gpu 2000
  args=(--manifest "$SCEN"); for m in "${ME[@]}"; do [ "$m" != --train ] && args+=(--manifest "${m%:*}"); done
  python -m loopear.spans --teacher firstaid2m "${args[@]}" --out "$W/spans.jsonl"; }
s_train() { wait_for_gpu 3000
  export S3N_GPU_GB="${S3N_GPU_GB:-2.5}" PYTORCH_CUDA_ALLOC_CONF=expandable_segments:True
  python -m loopear.train --run "$RUN" --size "$SIZE" --init "s3n-$SIZE-pre" --teacher firstaid2m --kd 0.5 \
    --spans "$W/spans.jsonl" --emb-w "${EMB_W:-0.5}" --qat --bs "${BS:-24}" --lr 1e-3 --hours "${FT_HOURS:-3}" \
    --train "$SCEN:6" --train "$SP/tts/train.jsonl:3" --train "$SP/librispeech/train.jsonl:1" "${ME[@]}" "${noise[@]}" \
    --dev "$SP/tts/dev.jsonl" ${SMOKE:+--smoke $SMOKE}; }
s_score() { wait_for_gpu 2000
  python -m framework.sweep --ear "run:$RUN" --scenarios "$SCEN" --out "$W/m6" --max-configs "${CONFIGS:-300}"; }
case "${1:-all}" in
  spans) s_spans ;; train) s_train ;; score) s_score ;;
  all) s_spans; s_train; s_score ;;
  *) echo "usage: $0 [spans|train|score|all]"; exit 2 ;;
esac
