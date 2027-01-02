#!/usr/bin/env bash
# Run the 30 extra list questions (list_questions.py): A and C in one run (full_result_check), B in a second one.
# Usage: bash scripts/mcp1/run_list_questions.sh [full_result_check|preview_sentence|both]   (default: both)
# Results: results/subtask1/list_questions/. Rerunning continues an interrupted run.
# Then the official evaluation: bash scripts/mcp1/evaluate_list_questions.sh <A|B|C>
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
VAKRA_DIR="${VAKRA_DIR:-$HOME/vakra}"
ENV_FILE="${ENV_FILE:-$HOME/LLM-Project/.env}"
RESULTS="${RESULTS:-$REPO_DIR/results/subtask1/list_questions}"
DATA="$VAKRA_DIR/data/splits/mcp1_list_questions"
HERE="$REPO_DIR/scripts/mcp1"
TOOL="$REPO_DIR/scripts/subtask1_mini_dev.py"
LIST="$HERE/list_questions.py"
NAME="${1:-both}"
if [[ "$NAME" == both ]]; then  # in one session of the model, one after the other
  for n in full_result_check preview_sentence; do
    if [[ -e "$RESULTS/$n/scores.json" ]]; then echo "$n is already finished."; else bash "$0" "$n"; fi
  done
  exit 0
fi
[[ "$NAME" == full_result_check || "$NAME" == preview_sentence ]] || { echo "Unknown run: $NAME" >&2; exit 1; }
ROOT="$RESULTS/$NAME"
PRED="$ROOT/predictions"
[[ -f "$ROOT/config.json" ]] || { echo "$ROOT/config.json is missing; prepare it with list_questions.py first." >&2; exit 1; }
[[ ! -e "$ROOT/scores.json" ]] || { echo "$NAME is already finished; not overwriting it." >&2; exit 1; }
exec 9>"$VAKRA_DIR/data/splits/mcp1.lock"
flock -n 9 || { echo "Another run is active; parallel runs would slow each other down." >&2; exit 1; }
# 9>&-: processes left over after a lost connection must not keep the lock, or the run could not be continued
exec > >(tee -a "$ROOT/console.log" 9>&-) 2>&1

set -a; . "$ENV_FILE"; set +a
api() { curl -sf -m 20 -H @- "$1" <<<"Authorization: Bearer $OPENAI_API_KEY"; }
MODELS="$(api "$OPENAI_BASE_URL/models")" || { echo "Cannot reach the model. Is Colab running, and are the URL and key in $ENV_FILE current?" >&2; exit 1; }
METRICS_URL="${OPENAI_BASE_URL%/v1}/metrics"
SERVER_START="$(api "$METRICS_URL" | awk '/^process_start_time_seconds/ {print $2}')" || SERVER_START=""
export MODELS SERVER_START PYTHONDONTWRITEBYTECODE=1

cd "$VAKRA_DIR"
. .venv/bin/activate
python "$TOOL" prepare --questions "$REPO_DIR/results/subtask1/list_questions/questions.json" --vakra "$VAKRA_DIR" --out "$DATA"
docker compose up -d capability_1_bi_apis
for _ in $(seq 60); do
  docker exec capability_1_bi_apis curl -sf -m 3 http://localhost:8000/openapi.json >/dev/null 2>&1 && break; sleep 1
done
python "$LIST" verify "$ROOT" "$DATA"
echo "RUN $NAME, max_tokens: none"

mkdir -p "$PRED"
STAMP="$(date +%m%d_%H%M%S)"
[[ ! -f "$PRED/run.log" ]] || mv "$PRED/run.log" "$PRED/run_before_$STAMP.log"  # the runner overwrites run.log
CAPABILITY_1_DIR="$DATA/capability_1_bi_apis" python "$HERE/$NAME.py" run "$ROOT" \
  --capability_id 1 --provider openai --model "$MODEL" --top-k-tools 40 --output "$PRED" 9>&- &
RUNNER=$!
trap 'kill "$RUNNER" 2>/dev/null || true' EXIT

# Stop when the model is unreachable 3 checks in a row, so the remaining questions are not recorded as failures.
# The server's token counter shows how long the replies were that a 524 or the time limit cut off.
fails=0; lost=0; status=0
while kill -0 "$RUNNER" 2>/dev/null; do
  if api "$OPENAI_BASE_URL/models" >/dev/null; then fails=0; else fails=$((fails + 1)); echo "WATCHDOG: model unreachable ($fails/3)"; fi
  if (( fails >= 3 )); then lost=1; kill "$RUNNER" 2>/dev/null || true; break; fi
  if METRICS="$(api "$METRICS_URL")"; then
    awk -v t="$(date +%FT%T%:z)" '/^vllm:generation_tokens_total/ {g=$2} /^vllm:num_requests_running/ {r=$2}
      END {printf "{\"at\": \"%s\", \"generated_tokens_total\": %d, \"running\": %d}\n", t, g, r}' <<<"$METRICS" >> "$ROOT/server_tokens.jsonl"
  fi
  for _ in $(seq 10); do kill -0 "$RUNNER" 2>/dev/null || break; sleep 1; done
done
wait "$RUNNER" || status=$?
python "$TOOL" set-aside --predictions "$PRED" --to "$ROOT/unreachable/$STAMP"
if (( lost )); then
  echo "STOPPED: the connection to the model was lost. Finished questions are kept; rerun the same command to continue." >&2; exit 1
fi
(( status == 0 )) || { echo "The runner failed with exit code $status; not scoring." >&2; exit "$status"; }
python "$LIST" report "$ROOT" "$DATA"
# Tool, ArgN and ArgV: VAKRA's unchanged scorer, on the model's own calls only (not the ones made by get_full_column).
if [[ "$NAME" == full_result_check ]]; then
  python "$TOOL" score --vakra "$VAKRA_DIR" --data "$DATA" --predictions "$ROOT/before/predictions" --out "$ROOT/before/scores.json"
  python "$TOOL" score --vakra "$VAKRA_DIR" --data "$DATA" --predictions "$ROOT/model_calls" --out "$ROOT/scores.json"
else
  python "$TOOL" score --vakra "$VAKRA_DIR" --data "$DATA" --predictions "$PRED" --out "$ROOT/scores.json"
fi
echo "FINISHED $NAME"
