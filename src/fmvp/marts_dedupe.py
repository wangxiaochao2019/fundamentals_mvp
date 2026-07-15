from __future__ import annotations

import json
import shutil
from collections import defaultdict
from dataclasses import asdict, dataclass
from pathlib import Path
import re
from typing import Optional


REPORT_DIR = Path("data") / "marts"
ARCHIVE_SUBDIR = Path("archive") / "legacy_duplicates"

_SUFFIX_TO_KIND = {
    "_obsidian_card.md": "obsidian_card",
    "_scorecard.md": "scorecard",
    "_utilities_obsidian_card.md": "obsidian_card",
    "_utilities_scorecard.md": "scorecard",
}

_KNOWN_NAME_MAP = {
    "000333": "美的集团",
    "000651": "格力电器",
    "002032": "苏泊尔",
    "600029": "南方航空",
    "600050": "中国联通",
    "600900": "长江电力",
    "600941": "中国移动",
    "601728": "中国电信",
    "601985": "中国核电",
    "003816": "中国广核",
    "000568": "泸州老窖",
    "000858": "五粮液",
    "600519": "贵州茅台",
    "600809": "山西汾酒",
}


@dataclass
class Candidate:
    path: str
    filename: str
    ticker: str
    raw_suffix: str
    kind: str
    name_part: str
    canonical_name: str
    has_cn_name: bool
    is_generic_suffix: bool
    mtime: float


def _detect_suffix(name: str) -> Optional[str]:
    for suffix in sorted(_SUFFIX_TO_KIND, key=len, reverse=True):
        if name.endswith(suffix):
            return suffix
    return None


def _parse_candidate(path: Path) -> Optional[Candidate]:
    suffix = _detect_suffix(path.name)
    if not suffix:
        return None
    m = re.match(r"^(\d{6})(?:_(.+))?" + re.escape(suffix) + r"$", path.name)
    if not m:
        return None
    ticker = m.group(1)
    stem = path.name[: -len(suffix)]
    prefix = f"{ticker}_"
    name_part = ""
    if stem.startswith(prefix):
        name_part = stem[len(prefix) :].strip("_-")
    has_cn_name = bool(name_part) and name_part != ticker and bool(re.search(r"[\u4e00-\u9fff]", name_part))
    kind = _SUFFIX_TO_KIND[suffix]
    canonical_mid = name_part if has_cn_name else ticker
    canonical_name = f"{ticker}_{canonical_mid}_{kind}.md"
    return Candidate(
        path=str(path),
        filename=path.name,
        ticker=ticker,
        raw_suffix=suffix,
        kind=kind,
        name_part=name_part,
        canonical_name=canonical_name,
        has_cn_name=has_cn_name,
        is_generic_suffix=suffix in {"_obsidian_card.md", "_scorecard.md"},
        mtime=path.stat().st_mtime,
    )


def _resolve_canonical_name_part(ticker: str, candidates: list[Candidate], source_dir: Path) -> str:
    for c in candidates:
        if c.has_cn_name:
            return c.name_part

    metrics_path = source_dir / f"{ticker}_metrics.parquet"
    if metrics_path.exists():
        try:
            import pandas as pd

            df = pd.read_parquet(metrics_path)
            for col in ["company_name", "name", "stock_name", "sec_name"]:
                if col in df.columns:
                    value = str(df[col].dropna().iloc[-1]).strip()
                    if value and value != ticker and re.search(r"[\u4e00-\u9fff]", value):
                        return value
        except Exception:
            pass

    return _KNOWN_NAME_MAP.get(ticker, ticker)


def _choose_primary(candidates: list[Candidate]) -> Candidate:
    def key(c: Candidate) -> tuple[int, int, int, float, str]:
        clean_name = c.name_part or ""
        fewer_tokens = -clean_name.count("_")
        return (
            1 if c.has_cn_name else 0,
            1 if c.is_generic_suffix else 0,
            fewer_tokens,
            c.mtime,
            c.filename,
        )

    return sorted(candidates, key=key, reverse=True)[0]


def _report_paths(mode: str) -> tuple[Path, Path]:
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    return (
        REPORT_DIR / f"fundamentals_marts_dedupe_{mode}.md",
        REPORT_DIR / f"fundamentals_marts_dedupe_{mode}.json",
    )


def _write_reports(report: dict, mode: str) -> tuple[Path, Path]:
    md_path, json_path = _report_paths(mode)

    lines: list[str] = []
    lines.append(f"# fundamentals_marts dedupe {mode}")
    lines.append("")
    lines.append(f"- target: {report['target_dir']}")
    lines.append(f"- archive_dir: {report['archive_dir']}")
    lines.append(f"- groups: {len(report['groups'])}")
    lines.append("")

    for group in report["groups"]:
        lines.append(f"## {group['ticker']} {group['kind']}")
        lines.append(f"- keep: `{group['keep']}`")
        if group.get("rename_to"):
            lines.append(f"- rename_to: `{group['rename_to']}`")
        if group["archive"]:
            lines.append("- archive:")
            for item in group["archive"]:
                lines.append(f"  - `{item}`")
        else:
            lines.append("- archive: none")
        lines.append("- candidates:")
        for item in group["candidates"]:
            lines.append(f"  - `{item}`")
        lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")
    json_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return md_path, json_path


def dedupe_marts_directory(target_dir: Path, dry_run: bool = True) -> dict:
    target = Path(target_dir)
    archive_dir = target / ARCHIVE_SUBDIR
    groups: dict[tuple[str, str], list[Candidate]] = defaultdict(list)

    if target.exists() and target.is_dir():
        for path in sorted(target.glob("*.md")):
            candidate = _parse_candidate(path)
            if candidate is None:
                continue
            groups[(candidate.ticker, candidate.kind)].append(candidate)

    report = {
        "mode": "dry_run" if dry_run else "apply",
        "target_dir": str(target),
        "archive_dir": str(archive_dir),
        "groups": [],
    }

    if not target.exists() or not target.is_dir():
        report["error"] = f"target directory not found: {target}"
        md_path, json_path = _write_reports(report, report["mode"])
        report["report_md"] = str(md_path)
        report["report_json"] = str(json_path)
        return report

    if not dry_run:
        archive_dir.mkdir(parents=True, exist_ok=True)

    for (ticker, kind), candidates in sorted(groups.items()):
        primary = _choose_primary(candidates)
        canonical_name_part = _resolve_canonical_name_part(ticker, candidates, target)
        canonical_name = f"{ticker}_{canonical_name_part}_{kind}.md"
        group_report = {
            "ticker": ticker,
            "kind": kind,
            "keep": primary.filename,
            "rename_to": canonical_name if primary.filename != canonical_name else None,
            "archive": [c.filename for c in candidates if c.filename != primary.filename],
            "candidates": [c.filename for c in candidates],
        }
        report["groups"].append(group_report)

        if dry_run:
            continue

        primary_path = Path(primary.path)
        final_primary_path = target / canonical_name
        if primary_path != final_primary_path:
            if final_primary_path.exists() and final_primary_path != primary_path:
                archived_existing = archive_dir / final_primary_path.name
                if archived_existing.exists():
                    archived_existing = archive_dir / f"{ticker}_{kind}_{int(final_primary_path.stat().st_mtime)}_{final_primary_path.name}"
                shutil.move(str(final_primary_path), str(archived_existing))
            primary_path.rename(final_primary_path)

        for c in candidates:
            if c.filename == primary.filename:
                continue
            src = target / c.filename
            if not src.exists():
                continue
            dst = archive_dir / c.filename
            if dst.exists():
                dst = archive_dir / f"{ticker}_{kind}_{int(src.stat().st_mtime)}_{c.filename}"
            shutil.move(str(src), str(dst))

    md_path, json_path = _write_reports(report, report["mode"])
    report["report_md"] = str(md_path)
    report["report_json"] = str(json_path)
    return report
