#!/usr/bin/env bash
# Run VAKRA's baseline agent on the public training split.
# Usage: bash docker/run_vakra.sh <capability 1-4> <domain|all> [samples|all] [extra runner options]
# SPLIT=mini_dev or SPLIT=final uses the fixed sets from eval/build_splits.py:
#   SPLIT=mini_dev bash docker/run_vakra.sh 2 all all
set -euo pipefail
CAP="${1:?capability (1-4) required}"; DOMAIN="${2:?domain required}"; N="${3:-3}"
shift $(( $# < 3 ? $# : 3 ))
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Shells opened before azureuser joined the docker group need sg.
if ! docker info >/dev/null 2>&1; then
  exec sg docker -c "$(printf '%q ' bash "$ROOT/docker/run_vakra.sh" "$CAP" "$DOMAIN" "$N" "$@")"
fi
cd "$ROOT/vendor/vakra"
set -a; . "${VAKRA_ENV:-./.env}"; set +a
if [[ "$OPENAI_BASE_URL" == PASTE_* || "$OPENAI_API_KEY" == PASTE_* ]]; then
  echo "Fill in OPENAI_BASE_URL and OPENAI_API_KEY in vendor/vakra/.env first." >&2; exit 1
fi
SPLIT="${SPLIT:-train}"
case "$SPLIT" in
  train) T="$PWD/data/train" ;;
  mini_dev|final) T="$ROOT/data/splits/$SPLIT" ;;
  *) echo "SPLIT must be train, mini_dev or final" >&2; exit 1 ;;
esac
[[ -d "$T" ]] || { echo "$T is missing. Run: .venv-vakra/bin/python eval/build_splits.py" >&2; exit 1; }
if [[ "$SPLIT" == final && "${ALLOW_FINAL:-}" != 1 ]]; then
  echo "The final set is for report numbers only. Set ALLOW_FINAL=1 to use it." >&2; exit 1
fi
export CAPABILITY_1_DIR="$T/capability_1_bi_apis" CAPABILITY_2_DIR="$T/capability_2_dashboard_apis"
export CAPABILITY_3_DIR="$T/capability_3_multihop_reasoning" CAPABILITY_4_DIR="$T/capability_4_multiturn"
names=(_ capability_1_bi_apis capability_2_dashboard_apis capability_3_multihop_reasoning capability_4_multiturn)
docker compose -f docker-compose.yml -f ../../docker/compose.train.yml up -d "${names[$CAP]}"
for _ in $(seq 60); do
  docker exec "${names[$CAP]}" curl -sf -m 3 http://localhost:8000/openapi.json >/dev/null 2>&1 && break; sleep 1
done
select=()
[[ "$DOMAIN" == all ]] || select+=(--domain "$DOMAIN")
[[ "$N" == all ]] || select+=(--max-samples-per-domain "$N")
exec "$ROOT/.venv-vakra/bin/python" benchmark_runner.py --capability_id "$CAP" "${select[@]}" \
  --provider openai --model "$MODEL" "$@"
