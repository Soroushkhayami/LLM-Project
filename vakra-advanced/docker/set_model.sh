#!/usr/bin/env bash
# Save the Colab model's address and key for run_vakra.sh, then test the connection.
# Usage: bash docker/set_model.sh
set -euo pipefail
ENV_FILE="${VAKRA_ENV:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/vendor/vakra/.env}"
read -rp "Address from Colab (https://....trycloudflare.com/v1): " url
read -rsp "Key from Colab (stays hidden while you paste): " key; echo
url="$(tr -d '[:space:]' <<<"$url")"; key="$(tr -d '[:space:]' <<<"$key")"
url="${url%/}"; [[ "$url" == */v1 ]] || url="$url/v1"
[[ "$url" == http* && "$key" =~ ^[A-Za-z0-9_-]+$ ]] || { echo "The address or key looks wrong; nothing saved." >&2; exit 1; }
# Header on stdin keeps the key out of the process list.
if ! reply="$(curl -sf -m 20 -H @- "$url/models" <<<"Authorization: Bearer $key")"; then
  echo "Cannot reach the model with that address and key; nothing saved. Is Colab still running?" >&2; exit 1
fi
model="$(python3 -c 'import json,sys; print(json.load(sys.stdin)["data"][0]["id"])' <<<"$reply")"
umask 077; touch "$ENV_FILE"
rest="$(grep -vE '^(OPENAI_BASE_URL|OPENAI_API_KEY|MODEL)=' "$ENV_FILE" || true)"
printf '%s\nOPENAI_BASE_URL=%s\nOPENAI_API_KEY=%s\nMODEL=%s\n' "$rest" "$url" "$key" "$model" > "$ENV_FILE"
echo "Connected to $model. Saved."
