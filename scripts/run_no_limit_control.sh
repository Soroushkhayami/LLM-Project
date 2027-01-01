#!/usr/bin/env bash
# Control for run_max_tokens_test.sh: the same 7 questions without a reply length limit, in the same Colab session.
# Also samples the model server's token counter, because the text of a reply cut off by an HTTP 524 never arrives.
# Results go to results/subtask1/no_limit_control/. Usage: bash scripts/run_no_limit_control.sh
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")/.." && pwd)"
VAKRA_DIR="${VAKRA_DIR:-$HOME/vakra}"
ENV_FILE="${ENV_FILE:-$HOME/LLM-Project/.env}"
DATA="$VAKRA_DIR/data/splits/max_tokens_test"
CAPPED="$REPO_DIR/results/subtask1/max_tokens_1024_test"
ROOT="$REPO_DIR/results/subtask1/no_limit_control"
PRED="$ROOT/predictions"
TOOL="$REPO_DIR/scripts/subtask1_mini_dev.py"

[[ ! -e "$PRED" ]] || { echo "$PRED exists already; not overwriting it." >&2; exit 1; }
set -a; . "$ENV_FILE"; set +a
api() { curl -sf -m 20 -H @- "$1" <<<"Authorization: Bearer $OPENAI_API_KEY"; }
model_up() { api "$OPENAI_BASE_URL/models" >/dev/null; }
MODELS="$(api "$OPENAI_BASE_URL/models")" || { echo "Cannot reach the model." >&2; exit 1; }
SERVER_START="$(api "${OPENAI_BASE_URL%/v1}/metrics" | awk '/^process_start_time_seconds/ {print $2}')"
mkdir -p "$PRED"

cd "$VAKRA_DIR"
. .venv/bin/activate
MODELS="$MODELS" python - "$REPO_DIR" "$ROOT" "$CAPPED" "$DATA" "$SERVER_START" <<'PY'
import datetime, hashlib, json, os, sys
from pathlib import Path
repo, root, capped, data = map(Path, sys.argv[1:5])
start = datetime.datetime.fromtimestamp(float(sys.argv[5])).astimezone()
config = json.loads((capped / "config.json").read_text())
sha = lambda p: hashlib.sha256(Path(p).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
if start >= datetime.datetime.fromisoformat(config["started"]):
    sys.exit(f"The model server started at {start}, after the capped test: not the same session.")
model = json.loads(os.environ["MODELS"])["data"][0]
if (model["id"], model["max_model_len"]) != (config["model"], config["max_model_len"]):
    sys.exit("The served model differs from the capped test.")
for name, digest in config["code_sha256"].items():
    if sha(name[6:] if name.startswith("vakra/") else repo / name) != digest:
        sys.exit(f"{name} changed since the capped test.")
for name, digest in config["input_sha256"].items():
    if sha(data / "capability_1_bi_apis/input" / name) != digest:
        sys.exit(f"{name} changed since the capped test.")
for name in ("run_no_limit_control.sh", "no_limit_control.py"):
    config["code_sha256"]["scripts/" + name] = sha(repo / "scripts" / name)
del config["code_sha256"]["scripts/run_max_tokens_test.sh"]
for key in ("only_change_from_baseline", "judge_model", "judge_backend", "k"):
    del config[key]
config.update(started=datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
              purpose="Control for max_tokens_1024_test: same questions and Colab session, no reply length limit.",
              max_tokens=None, model_server_started=start.isoformat(timespec="seconds"),
              capped_test_started=json.loads((capped / "config.json").read_text())["started"],
              command="bash scripts/run_no_limit_control.sh")
(root / "config.json").write_text(json.dumps(config, indent=2) + "\n")
print("Same session: model server started", start.isoformat(timespec="seconds"))
PY
docker compose up -d capability_1_bi_apis
for _ in $(seq 60); do
  docker exec capability_1_bi_apis curl -sf -m 3 http://localhost:8000/openapi.json >/dev/null 2>&1 && break; sleep 1
done

CAPABILITY_1_DIR="$DATA/capability_1_bi_apis" python "$REPO_DIR/scripts/no_limit_control.py" "$ROOT/replies.jsonl" \
  --capability_id 1 --provider openai --model "$MODEL" --top-k-tools 40 --output "$PRED" &
RUNNER=$!
trap 'kill "$RUNNER" 2>/dev/null || true' EXIT
fails=0; lost=0; status=0
while kill -0 "$RUNNER" 2>/dev/null; do
  if METRICS="$(api "${OPENAI_BASE_URL%/v1}/metrics")"; then
    fails=0
    awk -v t="$(date +%FT%T)" '/^vllm:generation_tokens_total/ {g=$2} /^vllm:num_requests_running/ {r=$2}
      END {printf "{\"at\": \"%s\", \"generated_tokens_total\": %d, \"running\": %d}\n", t, g, r}' <<<"$METRICS" >> "$ROOT/server_tokens.jsonl"
  else
    fails=$((fails + 1)); echo "WATCHDOG: model unreachable ($fails/3)"
  fi
  if (( fails >= 3 )); then lost=1; kill "$RUNNER" 2>/dev/null || true; break; fi
  for _ in $(seq 5); do kill -0 "$RUNNER" 2>/dev/null || break; sleep 1; done
done
wait "$RUNNER" || status=$?
if (( lost )); then echo "STOPPED: the connection to the model was lost; not scoring." >&2; exit 1; fi
(( status == 0 )) || { echo "The runner failed with exit code $status; not scoring." >&2; exit "$status"; }
python "$TOOL" set-aside --predictions "$PRED" --to "$ROOT/unreachable"
python "$TOOL" score --vakra "$VAKRA_DIR" --data "$DATA" --predictions "$PRED" --out "$ROOT/scores.json"
echo "CONTROL FINISHED"
