#!/usr/bin/env bash
# Official VAKRA evaluation (Gnd) of one finished run. Colab is not needed.
# Judge: openai/gpt-oss-120b on Groq, --k 1. The key is read from ~/.groq_key, outside the repository.
# Usage: bash scripts/mcp1/evaluate.sh <baseline|max_tokens_512|max_tokens_1024>
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
VAKRA_DIR="${VAKRA_DIR:-$HOME/vakra}"
ROOT="$REPO_DIR/results/subtask1/mcp1/${1:?name of the run}"
GT="$VAKRA_DIR/data/splits/mcp1_mini_dev/capability_1_bi_apis/output"
[[ -f "$ROOT/scores.json" ]] || { echo "Finish scripts/mcp1/run.sh $1 first." >&2; exit 1; }
[[ ! -e "$ROOT/eval/results.json" ]] || { echo "$1 is already evaluated; not overwriting it." >&2; exit 1; }
[[ -s "$HOME/.groq_key" ]] || { echo "Save the Groq key in ~/.groq_key first." >&2; exit 1; }
API_KEY="$(cat "$HOME/.groq_key")"; export API_KEY JUDGE_BACKEND=groq PYTHONDONTWRITEBYTECODE=1

cd "$VAKRA_DIR"
. .venv/bin/activate
docker compose up -d capability_1_bi_apis
mkdir -p "$ROOT/eval"
python evaluator/evaluator.py --capability_name capability_bi_apis --gt_root "$GT" --pred_root "$ROOT/predictions" \
  --output "$ROOT/eval/results.json" --k 1 2>&1 | tee "$ROOT/eval/evaluator.log"
sed -i "s#$REPO_DIR#<repo>#g; s#$VAKRA_DIR#<vakra>#g" "$ROOT"/eval/*.json  # no personal paths in published files
