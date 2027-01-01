#!/usr/bin/env bash
# Separate test: the 7 mini_dev questions that got an HTTP 524 in the baseline, with max_tokens=1024.
# Everything else matches the baseline. Results go to results/subtask1/max_tokens_1024_test/.
# Usage: bash scripts/run_max_tokens_test.sh
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
VAKRA_DIR="${VAKRA_DIR:-$HOME/vakra}"
ENV_FILE="${ENV_FILE:-$HOME/LLM-Project/.env}"
MAX_TOKENS=1024
DOMAINS=(address airline authors bike_share_1 law_episode olympics shakespeare)
DATA="$VAKRA_DIR/data/splits/max_tokens_test"
ROOT="$REPO_DIR/results/subtask1/max_tokens_1024_test"
PRED="$ROOT/predictions"
TOOL="$REPO_DIR/scripts/subtask1_mini_dev.py"

[[ ! -e "$PRED" ]] || { echo "$PRED exists already; not overwriting it." >&2; exit 1; }
set -a; . "$ENV_FILE"; set +a
MODELS=""
model_up() { MODELS="$(curl -sf -m 20 -H @- "$OPENAI_BASE_URL/models" <<<"Authorization: Bearer $OPENAI_API_KEY")"; }
model_up || { echo "Cannot reach the model." >&2; exit 1; }
mkdir -p "$PRED"

cd "$VAKRA_DIR"
. .venv/bin/activate
MODELS="$MODELS" python - "$REPO_DIR" "$ROOT" "$MAX_TOKENS" "${DOMAINS[@]}" <<'PY'
import datetime, hashlib, json, os, sys
from pathlib import Path
repo, root, cap, domains = Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), sys.argv[4:]
base = json.loads((repo / "results/subtask1/mini_dev_config.json").read_text())
sha = lambda p: hashlib.sha256(Path(p).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
model = json.loads(os.environ["MODELS"])["data"][0]
if (model["id"], model["max_model_len"]) != (base["model"], base["max_model_len"]):
    sys.exit("The served model differs from the baseline.")
for name in ("benchmark_runner.py", "agents/agent_interface.py", "scripts/error_analysis_script.py", "evaluator/evaluator.py"):
    if sha(name) != base["code_sha256"]["vakra/" + name]:
        sys.exit(f"{name} differs from the baseline.")
keep = ("split", "capability_id", "model", "max_model_len", "model_host", "provider", "temperature", "top_k_tools",
        "max_iterations", "agent_timeout_seconds", "tool_host", "vakra_commit", "vakra_image", "vakra_local_changes")
code = {k: v for k, v in base["code_sha256"].items() if k.startswith("vakra/")}
for name in ("run_max_tokens_test.sh", "max_tokens_test.py", "subtask1_mini_dev.py"):
    code["scripts/" + name] = sha(repo / "scripts" / name)
config = {"started": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
          "purpose": "Separate test, not the baseline: does a reply length cap remove the HTTP 524 errors?",
          "only_change_from_baseline": {"max_tokens": cap}, **{k: base[k] for k in keep},
          "judge_model": "openai/gpt-oss-120b", "judge_backend": "groq", "k": 1,
          "ids": {d: base["ids"][d] for d in domains},
          "input_sha256": {f"{d}.json": base["input_sha256"][f"{d}.json"] for d in domains},
          "code_sha256": code, "command": "bash scripts/run_max_tokens_test.sh"}
(root / "config.json").write_text(json.dumps(config, indent=2) + "\n")
(root / "questions.json").write_text(json.dumps([{"uuid": u, "domain": d} for d, u in config["ids"].items()], indent=2) + "\n")
PY
python "$TOOL" prepare --questions "$ROOT/questions.json" --vakra "$VAKRA_DIR" --out "$DATA"
for d in "${DOMAINS[@]}"; do
  cmp "$DATA/capability_1_bi_apis/input/$d.json" "$VAKRA_DIR/data/splits/mini_dev/capability_1_bi_apis/input/$d.json"
done
docker compose up -d capability_1_bi_apis
for _ in $(seq 60); do
  docker exec capability_1_bi_apis curl -sf -m 3 http://localhost:8000/openapi.json >/dev/null 2>&1 && break; sleep 1
done

CAPABILITY_1_DIR="$DATA/capability_1_bi_apis" python "$REPO_DIR/scripts/max_tokens_test.py" "$MAX_TOKENS" "$ROOT/replies.jsonl" \
  --capability_id 1 --provider openai --model "$MODEL" --top-k-tools 40 --output "$PRED" &
RUNNER=$!
trap 'kill "$RUNNER" 2>/dev/null || true' EXIT
fails=0; lost=0; status=0
while kill -0 "$RUNNER" 2>/dev/null; do
  if model_up; then fails=0; else fails=$((fails + 1)); echo "WATCHDOG: model unreachable ($fails/3)"; fi
  if (( fails >= 3 )); then lost=1; kill "$RUNNER" 2>/dev/null || true; break; fi
  for _ in $(seq 20); do kill -0 "$RUNNER" 2>/dev/null || break; sleep 1; done
done
wait "$RUNNER" || status=$?
if (( lost )); then echo "STOPPED: the connection to the model was lost; not scoring." >&2; exit 1; fi
(( status == 0 )) || { echo "The runner failed with exit code $status; not scoring." >&2; exit "$status"; }
python "$TOOL" set-aside --predictions "$PRED" --to "$ROOT/unreachable"
python "$TOOL" score --vakra "$VAKRA_DIR" --data "$DATA" --predictions "$PRED" --out "$ROOT/scores.json"

mkdir -p "$ROOT/eval"
API_KEY="$(cat "$HOME/.groq_key")"; export API_KEY JUDGE_BACKEND=groq
python evaluator/evaluator.py --capability_name capability_bi_apis --gt_root "$DATA/capability_1_bi_apis/output" \
  --pred_root "$PRED" --output "$ROOT/eval/results.json" --k 1
echo "TEST FINISHED"
