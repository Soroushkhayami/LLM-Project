#!/usr/bin/env bash
# The whole pipeline of the list questions with a scripted model (fake_model.py) and the real VAKRA server, then tests.py.
# The results of the scripted run go to a temporary folder, not to the results of this project.
# Usage: bash results/subtask1/list_questions/offline_tests/pipeline.sh
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"; REPO="$(cd "$HERE/../../../.." && pwd)"; VAKRA_DIR="${VAKRA_DIR:-$HOME/vakra}"
DATA="$VAKRA_DIR/data/splits/mcp1_list_questions"; TMP="$(mktemp -d)"; PORT=8765
export PYTHONDONTWRITEBYTECODE=1
cd "$VAKRA_DIR"; . .venv/bin/activate
python "$REPO/scripts/subtask1_mini_dev.py" prepare --questions "$REPO/results/subtask1/list_questions/questions.json" --vakra "$VAKRA_DIR" --out "$DATA"
python "$REPO/scripts/mcp1/list_questions.py" prepare "$TMP" "$DATA"
python "$HERE/fake_model.py" $PORT "$DATA" "$TMP/requests.jsonl" & MODEL=$!; trap 'kill $MODEL 2>/dev/null || true' EXIT
sleep 2
printf 'OPENAI_BASE_URL=http://127.0.0.1:%s/v1\nOPENAI_API_KEY=none\nMODEL=Qwen/Qwen2.5-7B-Instruct-AWQ\n' $PORT > "$TMP/env"
export ENV_FILE="$TMP/env" RESULTS="$TMP"
bash "$REPO/scripts/mcp1/run_list_questions.sh" full_result_check > "$TMP/1.log" 2>&1 || { tail -30 "$TMP/1.log"; exit 1; }
wc -l < "$TMP/requests.jsonl" > "$TMP/requests_first_run.txt"
bash "$REPO/scripts/mcp1/run_list_questions.sh" both > "$TMP/2.log" 2>&1 || { tail -30 "$TMP/2.log"; exit 1; }
grep -h "FINISHED\|already finished" "$TMP/1.log" "$TMP/2.log"
# The model is lost in the middle of a run, then started again: the run must stop, keep what is finished, and continue.
kill $MODEL; sleep 1; cp -r "$TMP/preview_sentence/config.json" "$TMP/config_b.json"; mkdir -p "$TMP/lost/preview_sentence"; cp "$TMP/config_b.json" "$TMP/lost/preview_sentence/config.json"
python "$HERE/fake_model.py" $PORT "$DATA" "$TMP/lost/requests.jsonl" 30 & sleep 2
if RESULTS="$TMP/lost" bash "$REPO/scripts/mcp1/run_list_questions.sh" preview_sentence > "$TMP/3.log" 2>&1; then echo "The run did not stop."; exit 1; fi
ls "$TMP/lost/preview_sentence/predictions" | grep '\.json$' | grep -vc '_tools' > "$TMP/lost/kept.txt" || true
grep -h "^The model was unreachable" "$TMP/3.log"; [[ ! -e "$TMP/lost/preview_sentence/scores.json" ]]
python "$HERE/fake_model.py" $PORT "$DATA" "$TMP/lost/requests.jsonl" & MODEL=$!; sleep 2
RESULTS="$TMP/lost" bash "$REPO/scripts/mcp1/run_list_questions.sh" preview_sentence > "$TMP/4.log" 2>&1 || { tail -30 "$TMP/4.log"; exit 1; }
python "$REPO/scripts/mcp1/list_questions.py" compare "$TMP" "$DATA" > "$TMP/compare.log"
for v in A B C; do python "$REPO/scripts/mcp1/list_questions.py" judge_set "$TMP" "$DATA" $v "$TMP/judge_$v"; done
python "$HERE/tests.py" "$REPO" "$TMP" "$TMP/requests.jsonl" "$DATA" 2> "$TMP/tests.err" || { grep -v '^{"ts"' "$TMP/tests.err" | tail -20; exit 1; }
echo "Scripted run: $TMP"
