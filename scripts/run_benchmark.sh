#!/usr/bin/env bash
# Run the VAKRA benchmark against the model set in .env (Colab tunnel or local Ollama).
# Usage: bash scripts/run_benchmark.sh <capability_id 1-4> <domain> [samples_per_domain]
# Example smoke test: bash scripts/run_benchmark.sh 2 craftbeer 3
set -euo pipefail

CAPABILITY="${1:?capability_id (1-4) required}"
DOMAIN="${2:?domain required, e.g. craftbeer}"
SAMPLES="${3:-3}"

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
VAKRA_DIR="${VAKRA_DIR:-$HOME/vakra}"

set -a; . "$REPO_DIR/.env"; set +a

cd "$VAKRA_DIR"
. .venv/bin/activate

# shortcut: runs the baseline agent only; switch to our PGV agent once agent/ plugs into AgentInterface.
python benchmark_runner.py \
  --capability_id "$CAPABILITY" \
  --domain "$DOMAIN" \
  --max-samples-per-domain "$SAMPLES" \
  --provider "${PROVIDER:-openai}" \
  --model "$MODEL"
