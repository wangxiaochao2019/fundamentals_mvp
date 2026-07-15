from __future__ import annotations

from collections import defaultdict
from pathlib import Path
import re

from .config import OBSIDIAN_MARTS_DIR


_TYPE_SUFFIXES = [
    "_utilities_obsidian_card.md",
    "_utilities_scorecard.md",
    "_obsidian_card.md",
    "_scorecard.md",
]


def _detect_type(filename: str) -> str | None:
    for suf in _TYPE_SUFFIXES:
        if filename.endswith(suf):
            return suf[1:-3]  # remove leading '_' and trailing '.md'
    return None


def _extract_name_part(filename: str, ticker: str, item_type: str) -> str | None:
    prefix = f"{ticker}_"
    suffix = f"_{item_type}.md"
    if not filename.startswith(prefix) or not filename.endswith(suffix):
        return None
    name_part = filename[len(prefix) : -len(suffix)]
    return name_part if name_part else None


def _is_canonical_name(name_part: str | None, ticker: str) -> bool:
    if not name_part:
        return False
    if name_part == ticker:
        return False
    return True


def clean_obsidian_marts(dry_run: bool = True) -> list[str]:
    actions: list[str] = []

    base = OBSIDIAN_MARTS_DIR
    if not str(base) or str(base) == ".":
        actions.append("SKIP: FMVP_OBSIDIAN_MARTS_DIR is not set")
        return actions
    if not base.exists() or not base.is_dir():
        actions.append(f"SKIP: target directory not found: {base}")
        return actions

    groups: dict[tuple[str, str], list[Path]] = defaultdict(list)
    ticker_re = re.compile(r"^(\d{6})_")

    for p in base.glob("*.md"):
        m = ticker_re.match(p.name)
        if not m:
            continue
        ticker = m.group(1)
        item_type = _detect_type(p.name)
        if not item_type:
            continue
        groups[(ticker, item_type)].append(p)

    for (ticker, item_type), files in sorted(groups.items()):
        files = sorted(files, key=lambda x: x.name)
        canonical: list[Path] = []
        for p in files:
            name_part = _extract_name_part(p.name, ticker, item_type)
            if _is_canonical_name(name_part, ticker):
                canonical.append(p)

        if not canonical:
            actions.append(f"SKIP: {ticker} {item_type} (no canonical file)")
            continue

        for p in canonical:
            actions.append(f"KEEP: {p.name}")

        for p in files:
            if p in canonical:
                continue
            actions.append(f"REMOVE: {p.name}")
            if not dry_run:
                try:
                    p.unlink()
                except Exception as e:
                    actions.append(f"SKIP: failed to remove {p.name}: {e}")

    return actions
