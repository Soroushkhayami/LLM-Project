# LLM-Project: VAKRA (SemEval-2027 Task 11)

Course project for *Large Language Models for Software Engineering* (Politecnico di Torino).
Goal: build an agent that beats the baseline ReAct agent on **VAKRA-Advanced**: multi-hop reasoning across APIs and retrieval under tool-use policies.

- Paper: Naik et al., IBM Research, arXiv:2608.12282
- Benchmark code: https://github.com/IBM/vakra
- Dataset: https://huggingface.co/datasets/ibm-research/VAKRA

## Architecture

The VAKRA ecosystem (4 Docker containers with MCP servers, SQLite DBs, ChromaDB, `benchmark_runner.py` and our agent) runs on **one host**, and the model is served from somewhere else over a URL. Each team member picks a host:

| Option | Ecosystem host | Model | Best for |
|---|---|---|---|
| **A. Azure + Colab** | Azure Ubuntu VM | vLLM on Colab GPU, via tunnel URL | Shared team environment, full runs |
| **B. Laptop + Colab** | Laptop (WSL2 + Docker Desktop) | vLLM on Colab GPU, via tunnel URL | Laptops with ≥16 GB RAM, ≥40 GB disk, no GPU |
| **C. Laptop only** | Laptop (WSL2 + Docker Desktop) | Ollama on the laptop (`qwen2.5:7b`) | Free, quick debugging on a few samples |

```
┌──────────────────────────────┐        HTTPS tunnel        ┌───────────────────────────┐
│ Azure VM  or  Laptop (WSL2)  │  ───────────────────────▶  │ Google Colab (GPU)        │
│ • 4 VAKRA capability         │   OpenAI-compatible API    │ • vLLM server             │
│   containers (MCP servers)   │   (cloudflared)            │ • Qwen2.5-7B/14B          │
│ • SQLite DBs + ChromaDB      │                            │ • QLoRA fine-tuning       │
│ • benchmark_runner.py        │                            │   (optional, week 3)      │
│ • our PGV agent              │     (option C: Ollama      │                           │
└──────────────────────────────┘      on the same host)     └───────────────────────────┘
```

The ecosystem host always calls the model, never the other way round, because the runner executes tools with `docker exec` next to the containers. No inbound ports are needed on the VM or laptop.

## Subtasks

| # | Subtask | VAKRA capability (`capability_id`) | Tuning / Test |
|---|---|---|---|
| 1 | API Chaining | BI APIs, SLOT & SEL (`1`) | 1,324 / 1,946 |
| 2 | Tool Selection | Dashboard APIs (`2`) | 1,860 / 1,597 |
| 3 | Multi-hop API Reasoning | Multi-hop Reasoning (`3`) | 346 / 869 |
| 4 | Multi-source Reasoning | Multi-hop Multi-Source + Policy (`4`) | 898 / 644 |

## Repository layout

| Path | Contents |
|---|---|
| `scripts/` | Ecosystem setup and benchmark run scripts (same on Azure and laptop) |
| `colab/` | vLLM server and tunnel to run on Colab (later also QLoRA) |
| `agent/` | PGV agent: policy gatekeeper, hybrid tool shortlister, schema-grounded ReAct, self-verifier |
| `data/mini_dev/` | Stratified mini-dev set (80–100 Tuning-split questions) |
| `results/` | Runner output JSON, one folder per subtask and system variant |
| `report/` | Final report and ablation table |

## Quick start

1. **Model**
   - Options A/B: open a Colab GPU runtime and run `colab/serve_vllm.py` cell by cell. It prints a tunnel URL and an API key.
   - Option C: install Ollama on the laptop and run `ollama pull qwen2.5:7b`.
2. **Ecosystem host:** clone this repo, then run `bash scripts/setup_ecosystem.sh` once. It clones IBM/vakra, downloads the ~30 GB of data, then builds and starts the containers.
   - Azure: the script installs Docker itself. Use ≥16 GB RAM (e.g. `Standard_D4s_v5`) and an OS disk of ≥64 GB.
   - Laptop: run the script inside WSL2 Ubuntu, with Docker Desktop's WSL integration turned on. Clone into the Linux filesystem (`~/`), not `/mnt/c/`. Give WSL2 enough memory in `C:\Users\<you>\.wslconfig`:
     ```
     [wsl2]
     memory=12GB
     processors=6
     swap=4GB
     ```
3. **Run:** copy `.env.example` to `.env` and fill it in for your option. Then run
   `bash scripts/run_benchmark.sh 2 craftbeer 3` (capability, domain, samples per domain) as a smoke test.

## Roadmap

| Week | Work |
|---|---|
| 1 | Infrastructure (Azure or laptop + Colab), mini-dev set, baseline scores on all 4 subtasks |
| 2 | Layers 1–2: policy gatekeeper, hybrid tool shortlister |
| 3 | Layers 3–4: schema scratchpad, observation compaction, self-verifier; optional QLoRA |
| 4 | Test split run, ablation study, report |
