#!/usr/bin/env bash
# Run the 25 shared questions with the full-result check (full_result_check.py). Everything else is as in run.sh baseline.
# Usage: bash scripts/mcp1/run_full_result_check.sh
# Results: results/subtask1/mcp1/full_result_check/. Rerunning continues an interrupted run.
# Then the official evaluation of the answers after and before the check:
#   bash scripts/mcp1/evaluate.sh full_result_check; bash scripts/mcp1/evaluate.sh full_result_check/before
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
VAKRA_DIR="${VAKRA_DIR:-$HOME/vakra}"
ENV_FILE="${ENV_FILE:-$HOME/LLM-Project/.env}"
RESULTS="${RESULTS:-$REPO_DIR/results/subtask1/mcp1}"
DATA="$VAKRA_DIR/data/splits/mcp1_mini_dev"
HERE="$REPO_DIR/scripts/mcp1"
TOOL="$REPO_DIR/scripts/subtask1_mini_dev.py"
NAME="full_result_check"
ROOT="$RESULTS/$NAME"
PRED="$ROOT/predictions"
[[ -f "$ROOT/config.json" ]] || { echo "$ROOT/config.json is missing; prepare it with full_result_check.py first." >&2; exit 1; }
[[ ! -e "$ROOT/scores.json" ]] || { echo "$NAME is already finished; not overwriting it." >&2; exit 1; }
exec 9>"$VAKRA_DIR/data/splits/mcp1.lock"
flock -n 9 || { echo "Another run is active; parallel runs would slow each other down." >&2; exit 1; }
exec > >(tee -a "$ROOT/console.log") 2>&1

set -a; . "$ENV_FILE"; set +a
api() { curl -sf -m 20 -H @- "$1" <<<"Authorization: Bearer $OPENAI_API_KEY"; }
MODELS="$(api "$OPENAI_BASE_URL/models")" || { echo "Cannot reach the model. Is Colab running, and are the URL and key in $ENV_FILE current?" >&2; exit 1; }
METRICS_URL="${OPENAI_BASE_URL%/v1}/metrics"
SERVER_START="$(api "$METRICS_URL" | awk '/^process_start_time_seconds/ {print $2}')" || SERVER_START=""
export MODELS SERVER_START PYTHONDONTWRITEBYTECODE=1

cd "$VAKRA_DIR"
. .venv/bin/activate
python "$TOOL" prepare --questions "$REPO_DIR/data/mini_dev/capability_1_mini_dev.json" --vakra "$VAKRA_DIR" --out "$DATA"
docker compose up -d capability_1_bi_apis
for _ in $(seq 60); do
  docker exec capability_1_bi_apis curl -sf -m 3 http://localhost:8000/openapi.json >/dev/null 2>&1 && break; sleep 1
done
python "$HERE/full_result_check.py" verify "$ROOT" "$DATA"
echo "RUN $NAME, max_tokens: none"

mkdir -p "$PRED"
STAMP="$(date +%m%d_%H%M%S)"
[[ ! -f "$PRED/run.log" ]] || mv "$PRED/run.log" "$PRED/run_before_$STAMP.log"  # the runner overwrites run.log
CAPABILITY_1_DIR="$DATA/capability_1_bi_apis" python "$HERE/full_result_check.py" run "$ROOT" \
  --capability_id 1 --provider openai --model "$MODEL" --top-k-tools 40 --output "$PRED" &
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
python "$HERE/full_result_check.py" report "$ROOT" "$DATA"
# Tool, ArgN and ArgV: VAKRA's unchanged scorer, on the model's own calls only (not the ones made by get_full_column).
python "$TOOL" score --vakra "$VAKRA_DIR" --data "$DATA" --predictions "$ROOT/before/predictions" --out "$ROOT/before/scores.json"
python "$TOOL" score --vakra "$VAKRA_DIR" --data "$DATA" --predictions "$ROOT/model_calls" --out "$ROOT/scores.json"
echo "FINISHED $NAME"
