from __future__ import annotations

import os
from pathlib import Path
from typing import Optional


def get_vault_root(obsidian_root: Optional[str] = None) -> Path:
    if obsidian_root:
        return Path(obsidian_root).expanduser()

    env_root = os.getenv("FMVP_OBSIDIAN_ROOT")
    if env_root:
        return Path(env_root).expanduser()

    raise RuntimeError(
        "Obsidian vault root is not configured. Pass --obsidian-root or set FMVP_OBSIDIAN_ROOT."
    )


def sync_md_to_obsidian(src_md: Path, rel_dst: str, obsidian_root: Optional[str] = None) -> Path:
    src = Path(src_md)
    if not src.exists():
        raise FileNotFoundError(f"Source markdown not found: {src}")

    vault_root = get_vault_root(obsidian_root)
    dst_rel = Path(rel_dst)
    dst = vault_root / dst_rel
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    return dst
