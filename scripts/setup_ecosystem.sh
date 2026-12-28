#!/usr/bin/env bash
# One-time setup of the VAKRA ecosystem. Works on both deployments:
#   - Azure Ubuntu VM: installs Docker itself.
#   - Laptop (WSL2 Ubuntu + Docker Desktop with WSL integration on): reuses Docker Desktop.
# Needs >=16 GB RAM and >=40 GB free disk (data ~30 GB + image). No GPU: models run on Colab or Ollama.
set -euo pipefail

VAKRA_DIR="${VAKRA_DIR:-$HOME/vakra}"

sudo apt-get update
sudo apt-get install -y git make python3-venv python3-pip
if ! command -v docker >/dev/null; then
  sudo apt-get install -y docker.io docker-compose-v2
  sudo usermod -aG docker "$USER"
fi

# Run with docker access: directly if it already works (Docker Desktop), else via the new docker group (no re-login).
with_docker() { if docker info >/dev/null 2>&1; then bash -c "$1"; else sg docker -c "$1"; fi; }

if [ ! -d "$VAKRA_DIR" ]; then
  git clone https://github.com/IBM/vakra.git "$VAKRA_DIR"
fi
cd "$VAKRA_DIR"

python3 -m venv .venv
. .venv/bin/activate
pip install --upgrade pip
pip install -e ".[init]"
# mcp 2.x renamed inputSchema, so VAKRA silently hides the real tool argument names from the model.
pip install -r requirements_benchmark.txt "mcp<2"

with_docker "make download"   # SQLite DBs + ChromaDB indices (~30 GB) into data/
with_docker "make build"      # unified image (downloads the Granite embedding model once)
with_docker "make test"       # container smoke test
with_docker "make start"      # 4 capability containers in the background
with_docker "make validate"   # MCP handshakes + SHA-256 checksums

echo "VAKRA is up in $VAKRA_DIR. Next: fill .env and run scripts/run_benchmark.sh"
