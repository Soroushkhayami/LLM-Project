#!/usr/bin/env bash
# Official VAKRA evaluation (Gnd) of one variant on the extra list questions. Colab is not needed.
# A: all questions. B and C: only the questions whose answer or calls differ from A; the others keep A's verdict.
# Judge: openai/gpt-oss-120b on Groq, --k 1. The key is read from ~/.groq_key, outside the repository.
# Usage: bash scripts/mcp1/evaluate_list_questions.sh <A|B|C>
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
VAKRA_DIR="${VAKRA_DIR:-$HOME/vakra}"
RESULTS="$REPO_DIR/results/subtask1/list_questions"
DATA="$VAKRA_DIR/data/splits/mcp1_list_questions"
case "${1:-}" in
  A) ROOT="$RESULTS/full_result_check/before";; B) ROOT="$RESULTS/preview_sentence";; C) ROOT="$RESULTS/full_result_check";;
  *) echo "Usage: $0 <A|B|C>" >&2; exit 1;;
esac
[[ -f "$ROOT/scores.json" ]] || { echo "Finish scripts/mcp1/run_list_questions.sh first." >&2; exit 1; }
[[ ! -e "$ROOT/eval/results.json" ]] || { echo "$1 is already evaluated; not overwriting it." >&2; exit 1; }
[[ -s "$HOME/.groq_key" ]] || { echo "Save the Groq key in ~/.groq_key first." >&2; exit 1; }
API_KEY="$(cat "$HOME/.groq_key")"; export API_KEY JUDGE_BACKEND=groq PYTHONDONTWRITEBYTECODE=1

cd "$VAKRA_DIR"
. .venv/bin/activate
docker compose up -d capability_1_bi_apis
SET="$DATA/judge_$1"
python "$REPO_DIR/scripts/mcp1/list_questions.py" judge_set "$RESULTS" "$DATA" "$1" "$SET"
[[ -d "$SET/gt" ]] || { echo "Nothing to judge: $1 is the same as A."; exit 0; }
mkdir -p "$ROOT/eval"
python evaluator/evaluator.py --capability_name capability_bi_apis --gt_root "$SET/gt" --pred_root "$SET/pred" \
  --output "$ROOT/eval/results.json" --k 1 2>&1 | tee "$ROOT/eval/evaluator.log"
# No personal paths and no Groq account ID in files that may be published.
sed -i -E "s#$REPO_DIR#<repo>#g; s#$VAKRA_DIR#<vakra>#g; s#org_[A-Za-z0-9]{10,}#org_REDACTED#g" "$ROOT"/eval/*.json
