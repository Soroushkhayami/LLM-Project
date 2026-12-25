"""Model and protocol settings, shared by routes."""
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")
MODEL = "Qwen/Qwen3-0.6B"
PREFIX = "vakra.tooltest.v1\n"  # Preserve the tested wire protocol.
MAX_CHAT_PAYLOAD = 64000
CHAT_TIMEOUT = 90
