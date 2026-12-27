#!/usr/bin/env bash
# Official VAKRA evaluation (grounded answer) of the Subtask 1 mini_dev run, on a laptop (WSL2 + Docker Desktop).
# Judge: openai/gpt-oss-120b on Groq. The key is read from ~/.groq_key, outside the repository.
# Usage: bash scripts/evaluate_subtask1_mini_dev.sh   (after scripts/run_subtask1_mini_dev.sh)
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
VAKRA_DIR="${VAKRA_DIR:-$HOME/vakra}"
GT="$VAKRA_DIR/data/splits/mini_dev/capability_1_bi_apis/output"
PRED="$REPO_DIR/results/subtask1/mini_dev"
OUT="$REPO_DIR/results/subtask1/mini_dev_eval"
K=1  # same value for every run we compare

[[ -s "$HOME/.groq_key" ]] || { echo "Save the Groq key in ~/.groq_key first." >&2; exit 1; }
API_KEY="$(cat "$HOME/.groq_key")"; export API_KEY JUDGE_BACKEND=groq

cd "$VAKRA_DIR"
. .venv/bin/activate
docker compose up -d capability_1_bi_apis
mkdir -p "$OUT"
cat > "$OUT/config.json" <<JSON
{
  "started": "$(date -Iseconds)",
  "evaluator": "VAKRA evaluator/evaluator.py",
  "vakra_commit": "$(git rev-parse HEAD)",
  "capability_name": "capability_bi_apis",
  "split": "mini_dev",
  "judge_model": "openai/gpt-oss-120b",
  "judge_backend": "groq",
  "judge_temperature": 0,
  "k": $K,
  "predictions": "results/subtask1/mini_dev",
  "command": "bash scripts/evaluate_subtask1_mini_dev.sh"
}
JSON
python evaluator/evaluator.py --capability_name capability_bi_apis \
  --gt_root "$GT" --pred_root "$PRED" --output "$OUT/results.json" --k "$K" 2>&1 | tee "$OUT/evaluator.log"
