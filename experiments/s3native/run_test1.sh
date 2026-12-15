#!/usr/bin/env bash
# S3-native test 1: looped weight-tied SRAM Ear vs today's m model (firstaid2m), same eval.
#   bash experiments/s3native/run_test1.sh [smoke|train|eval|snap|all]   (default all)
# Arms: ARMS="loop256x2x7 loop256x3x5" (default first only). Hours: PRE_HOURS (3), FT_HOURS (3).
# Uses the same $WORK/speech data as pipeline/speech/run.sh; honours $WORK/PAUSE_GPU; resumable (.COMPLETE).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
source "$HERE/../../pipeline/gpu/common.sh"
activate
export PYTHONPATH="$REPO/pipeline/speech:$REPO/experiments/s3native${PYTHONPATH:+:$PYTHONPATH}"
cd "$REPO/pipeline/speech"
SP="$WORK/speech"; OUT="$SP/s3native"; mkdir -p "$OUT"
BASE="${BASE:-firstaid2m}"
ARMS="${ARMS:-loop256x2x7}"
me_args()    { [ -s "$SP/me/train.jsonl" ] && printf -- '--train %s:3 ' "$SP/me/train.jsonl"
               [ -s "$SP/me/labelled.jsonl" ] && printf -- '--train %s:2 ' "$SP/me/labelled.jsonl"
               [ -s "$SP/me_dev/train.jsonl" ] && printf -- '--train %s:4 ' "$SP/me_dev/train.jsonl"
               [ -s "$SP/me_dev/labelled.jsonl" ] && printf -- '--train %s:2 ' "$SP/me_dev/labelled.jsonl"; true; }
noise_args() { [ -d "$SP/me_dev/noise" ] && printf -- '--noise-dir %s' "$SP/me_dev/noise"; true; }
FT_DATA() { printf -- '--train %s:6 --train %s:1 ' "$SP/tts/train.jsonl" "$SP/librispeech/train.jsonl"; me_args; noise_args; }
EVAL_SETS=(--set "$SP/me_dev/eval.jsonl" --set "$SP/tts/eval.jsonl")

s_smoke() { wait_for_gpu 3000
  for s in $ARMS; do python -m loopear.train --run "s3n-$s-smoke" --size "$s" --teacher "$BASE" --kd 0.5 \
      $(FT_DATA) --dev "$SP/tts/dev.jsonl" --smoke 10 | tee -a "$OUT/smoke.txt"; done; }
s_train() {
  for s in $ARMS; do
    wait_for_gpu 3000
    python -m loopear.train --run "s3n-$s-pre" --size "$s" --teacher "$BASE" --kd 0.5 --hours "${PRE_HOURS:-3}" \
        --train "$SP/librispeech/train.jsonl" --dev "$SP/librispeech/dev.jsonl"
    wait_for_gpu 3000
    python -m loopear.train --run "s3n-$s" --size "$s" --init "s3n-$s-pre" --teacher "$BASE" --kd 0.5 --lr 1e-3 \
        --hours "${FT_HOURS:-3}" $(FT_DATA) --dev "$SP/tts/dev.jsonl"
  done; }
s_eval() { wait_for_gpu 2000
  FASR_NO_SNAP=1 python -m fasr evaluate --run "$BASE" "${EVAL_SETS[@]}" | tee "$OUT/eval_$BASE.txt"
  for s in $ARMS; do
    python -m loopear.evaluate --run "s3n-$s" "${EVAL_SETS[@]}" | tee "$OUT/eval_s3n-$s.txt"
    Ls="$(python -c "import sys;from loopear.model import parse_size;print(parse_size(sys.argv[1])[2])" "$s")"
    for k in $(seq $((Ls/2)) $((Ls-1))); do
      python -m loopear.evaluate --run "s3n-$s" --exit "$k" "${EVAL_SETS[@]}" | tee "$OUT/eval_s3n-$s@exit$k.txt"
    done
  done; }
s_snap() {
  for f in "$OUT"/eval_*.txt; do r="$(basename "$f" .txt)"; r="${r#eval_}"
    python -m fasr snap --kind s3native-test1 --run "$r" --log "$f"; done; }
case "${1:-all}" in
  smoke) s_smoke ;; train) s_train ;; eval) s_eval ;; snap) s_snap ;;
  all) s_smoke; s_train; s_eval; s_snap ;;
  *) echo "usage: $0 [smoke|train|eval|snap|all]"; exit 2 ;;
esac
