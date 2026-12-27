#!/usr/bin/env bash
# Run and score the baseline on the 25 shared Subtask 1 questions, on a laptop (WSL2 + Docker Desktop).
# Same runner options as the team's vakra-advanced/docker/run_vakra.sh on the VM.
# Usage: bash scripts/run_subtask1_mini_dev.sh
# Rerunning continues an interrupted run: domains that already have a result file are skipped.
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
VAKRA_DIR="${VAKRA_DIR:-$HOME/vakra}"
ENV_FILE="${ENV_FILE:-$HOME/LLM-Project/.env}"
DATA="$VAKRA_DIR/data/splits/mini_dev"
OUT="$REPO_DIR/results/subtask1/mini_dev"
TOOL="$REPO_DIR/scripts/subtask1_mini_dev.py"

set -a; . "$ENV_FILE"; set +a
model_up() { curl -sf -m 20 -H @- "$OPENAI_BASE_URL/models" >/dev/null <<<"Authorization: Bearer $OPENAI_API_KEY"; }
model_up || {
  echo "Cannot reach the model. Is Colab running, and are the URL and key in $ENV_FILE current?" >&2; exit 1; }
docker info >/dev/null 2>&1 || { echo "Docker is not running. Start Docker Desktop first." >&2; exit 1; }

cd "$VAKRA_DIR"
. .venv/bin/activate
python "$TOOL" prepare --questions "$REPO_DIR/data/mini_dev/capability_1_mini_dev.json" --vakra "$VAKRA_DIR" --out "$DATA"
docker compose up -d capability_1_bi_apis
for _ in $(seq 60); do
  docker exec capability_1_bi_apis curl -sf -m 3 http://localhost:8000/openapi.json >/dev/null 2>&1 && break; sleep 1
done

mkdir -p "$OUT"
STAMP="$(date +%m%d_%H%M%S)"
[[ ! -f "$OUT/run.log" ]] || mv "$OUT/run.log" "$OUT/run_before_$STAMP.log"  # the runner overwrites run.log
CAPABILITY_1_DIR="$DATA/capability_1_bi_apis" python benchmark_runner.py --capability_id 1 \
  --provider openai --model "$MODEL" --top-k-tools 40 --output "$OUT" &
RUNNER=$!
trap 'kill "$RUNNER" 2>/dev/null || true' EXIT

# Stop when the model is unreachable 3 checks in a row, so the remaining questions are not recorded as failures.
fails=0; lost=0; status=0
while kill -0 "$RUNNER" 2>/dev/null; do
  if model_up; then fails=0; else fails=$((fails + 1)); echo "WATCHDOG: model unreachable ($fails/3)"; fi
  if (( fails >= 3 )); then lost=1; kill "$RUNNER" 2>/dev/null || true; break; fi
  for _ in $(seq 20); do kill -0 "$RUNNER" 2>/dev/null || break; sleep 1; done
done
wait "$RUNNER" || status=$?
python "$TOOL" set-aside --predictions "$OUT" --to "${OUT}_unreachable/$STAMP"
if (( lost )); then
  echo "STOPPED: the connection to the model was lost. Finished questions are kept; rerun this script to continue." >&2; exit 1
fi
(( status == 0 )) || { echo "The runner failed with exit code $status; not scoring." >&2; exit "$status"; }
python "$TOOL" score --vakra "$VAKRA_DIR" --data "$DATA" --predictions "$OUT" --out "$REPO_DIR/results/subtask1/mini_dev_scores.json"
