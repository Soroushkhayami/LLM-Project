"""Build the Subtask 1 tool-universe mapping for VAKRA's public training split.

IBM ships a mapping for the restricted test split only. This reuses IBM's own
generator, reads data/train, and writes to docker/vakra-train-configs/ so the
file in vendor/vakra stays untouched.
"""
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VAKRA = ROOT / "vendor/vakra"
OUT = ROOT / "docker/vakra-train-configs/mcp_tool_universe_id_mapping.yaml"

spec = importlib.util.spec_from_file_location(
    "gen", VAKRA / "environment/configs/generate_task_1_tool_universe_mapping.py")
gen = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gen)
gen.REPO_ROOT = VAKRA
gen.OUTPUT_DIRS_GLOB = "data/train/capability_1_bi_apis/output"
gen.MAPPING_FILE = str(OUT)  # absolute, so REPO_ROOT / MAPPING_FILE == OUT
gen.generate_mapping()
