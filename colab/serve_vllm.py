# Run in Google Colab, cell by cell (each "# %%" is one cell), on a GPU runtime (T4/L4 to debug, A100 for final runs).
# Serves the model with an OpenAI-compatible API and exposes it over a free Cloudflare tunnel,
# so benchmark_runner.py on the ecosystem host (Azure VM or laptop) can call it. Keep this notebook open while it runs.

# %%
!pip install -q vllm
!wget -q https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64 -O cloudflared
!chmod +x cloudflared

# %%
import re, secrets, subprocess, time

MODEL = "Qwen/Qwen2.5-14B-Instruct-AWQ"  # Qwen/Qwen2.5-7B-Instruct on a T4/L4
API_KEY = secrets.token_urlsafe(24)      # the tunnel is public, so the key is the only guard

vllm_proc = subprocess.Popen([
    "python", "-m", "vllm.entrypoints.openai.api_server",
    "--model", MODEL,
    "--max-model-len", "16384",
    "--enable-auto-tool-choice",   # both tool flags are required for VAKRA's tool_calls
    "--tool-call-parser", "hermes",
    "--port", "8005",
    "--api-key", API_KEY,
], stdout=open("vllm.log", "w"), stderr=subprocess.STDOUT)

# %%
# Wait for "Application startup complete" in vllm.log before opening the tunnel.
!tail -n 5 vllm.log

# %%
cf_proc = subprocess.Popen(["./cloudflared", "tunnel", "--url", "http://localhost:8005"],
                           stdout=open("cf.log", "w"), stderr=subprocess.STDOUT)
time.sleep(8)
url = re.findall(r"https://[-a-z0-9]+\.trycloudflare\.com", open("cf.log").read())
print("Put these in .env on the ecosystem host (Azure VM or laptop):")
print(f"OPENAI_BASE_URL={url[0]}/v1" if url else "No tunnel URL yet: rerun this cell")
print(f"OPENAI_API_KEY={API_KEY}")
print(f"MODEL={MODEL}")
