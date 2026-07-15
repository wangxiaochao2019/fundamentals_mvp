import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = ROOT / "data"
RAW_DIR = DATA_DIR / "raw"
STD_DIR = DATA_DIR / "std"
MART_DIR = DATA_DIR / "marts"
OBSIDIAN_MARTS_DIR = Path(os.getenv("FMVP_OBSIDIAN_MARTS_DIR", ""))

def ensure_dirs():
    for p in (RAW_DIR, STD_DIR, MART_DIR):
        p.mkdir(parents=True, exist_ok=True)
