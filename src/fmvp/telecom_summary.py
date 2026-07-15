from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Optional


MARTS_DIR = Path("data") / "marts"


def _normalize_light(s: str) -> str:
    x = str(s or "").strip().upper()
    mapping = {
        "GREEN": "绿灯",
        "YELLOW": "黄灯",
        "ORANGE": "橙灯",
        "RED": "红灯",
    }
    if x in mapping:
        return mapping[x]
    # already chinese or NA
    return str(s or "NA").strip() or "NA"


def _normalize_report_date(s: str) -> str:
    t = str(s or "").strip()
    if not t:
        return "NA"
    if " " in t:
        t = t.split(" ", 1)[0]
    return t


def _fmt_num(x: Optional[float], digits: int = 2) -> str:
    if x is None:
        return "NA"
    return f"{float(x):.{digits}f}"


def _fmt_pct(x: Optional[float], digits: int = 2) -> str:
    if x is None:
        return "NA"
    return f"{float(x) * 100:.{digits}f}%"


def _pick_telecom_scorecard_path(stock: str) -> Optional[Path]:
    t = str(stock).zfill(6)
    files = sorted(MARTS_DIR.glob(f"{t}_*_scorecard.md"))
    files = [p for p in files if "_utilities_" not in p.name]
    if not files:
        legacy = MARTS_DIR / f"{t}_scorecard.md"
        return legacy if legacy.exists() else None

    def _rank(p: Path) -> tuple[int, int, str]:
        # prefer chinese-name file, then shorter name
        has_cn = 1 if re.search(r"[\u4e00-\u9fff]", p.name) else 0
        return (has_cn, -len(p.name), p.name)

    return sorted(files, key=_rank, reverse=True)[0]


def _extract_fields_from_scorecard(text: str) -> tuple[str, str, str]:
    report_date = "NA"
    total_light = "NA"
    conclusion = "NA"

    m_date = re.search(r"最新报告期：\s*([^\n]+)", text)
    if m_date:
        report_date = _normalize_report_date(m_date.group(1).strip())

    m_light = re.search(r"总灯：\s*([^\s（\n]+)", text)
    if m_light:
        total_light = m_light.group(1).strip()

    m_con = re.search(r"一句话结论[:：]\s*([^\n]+)", text)
    if m_con:
        conclusion = m_con.group(1).strip()

    # fallback 1: first useful bullet under "## 结论（先看信号）"
    if conclusion == "NA":
        m_sec = re.search(r"##\s*结论（先看信号）([\s\S]*?)(\n##\s|\Z)", text)
        if m_sec:
            body = m_sec.group(1)
            for line in body.splitlines():
                ln = line.strip()
                if not ln.startswith("-"):
                    continue
                if "总灯" in ln or "最新报告期" in ln or "行情" in ln:
                    continue
                if "：" in ln:
                    ln = ln.split("：", 1)[1].strip()
                ln = ln.lstrip("- ").strip()
                if ln:
                    conclusion = ln
                    break

    # fallback 2: telecom scorecard often uses "- **一句话**：..."
    if conclusion == "NA":
        m_con2 = re.search(r"-\s*\*\*一句话\*\*[:：]\s*([^\n]+)", text)
        if m_con2:
            conclusion = m_con2.group(1).strip()

    # fallback 3: scan first 40 lines for first non-empty, non-heading, non-table line
    if conclusion == "NA":
        lines = text.splitlines()[:40]
        for line in lines:
            ln = line.strip()
            if not ln:
                continue
            if ln.startswith("#") or ln.startswith("|"):
                continue
            if ln.startswith("-"):
                cand = ln.lstrip("- ").strip()
                if cand and "总灯" not in cand and "最新报告期" not in cand and "行情" not in cand:
                    conclusion = cand
                    break

    total_light = _normalize_light(total_light)
    report_date = _normalize_report_date(report_date)
    return report_date, total_light, _clean_conclusion_text(conclusion)


def _clean_cn_spaces(s: str) -> str:
    if not s:
        return s
    s = (
        str(s)
        .replace("\u00A0", " ")
        .replace("\u3000", " ")
        .replace("\t", " ")
        .replace("\r", " ")
        .replace("\n", " ")
    )
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", s)
    return s


def _normalize_summary_text(s: str) -> str:
    if not s:
        return "NA"

    t = (
        str(s)
        .replace("\u00A0", " ")
        .replace("\u3000", " ")
        .replace("\t", " ")
        .replace("\r", " ")
        .replace("\n", " ")
    )
    t = re.sub(r"\s+", " ", t).strip()

    # clean markdown bold segments internally, keep **...** markers
    def repl(m: re.Match) -> str:
        inner = m.group(1)
        inner = _clean_cn_spaces(inner)
        return f"**{inner}**"

    t = re.sub(r"\*\*(.*?)\*\*", repl, t)

    # clean CJK spaces outside bold segments as well
    t = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", t)

    return t or "NA"


def _clean_conclusion_text(s: str) -> str:
    return _normalize_summary_text(s)


def _clean_cn_spaces_text(s: str) -> str:
    if s is None:
        return ""
    t = (
        str(s)
        .replace("\u00A0", " ")
        .replace("\u3000", " ")
        .replace("\t", " ")
        .replace("\r", " ")
        .replace("\n", " ")
    )
    t = re.sub(r"\s+", " ", t).strip()

    def repl(m: re.Match) -> str:
        inner = m.group(1)
        inner = re.sub(r"\s+", " ", inner).strip()
        inner = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", inner)
        return f"**{inner}**"

    t = re.sub(r"\*\*(.*?)\*\*", repl, t)
    t = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", t)
    return t


def _final_normalize_markdown_tables(md: str) -> str:
    out: list[str] = []
    for line in md.splitlines():
        if line.startswith("|"):
            out.append(_clean_cn_spaces_text(line))
        else:
            out.append(line)
    return "\n".join(out)


def _load_market_snapshot(stock: str) -> tuple[Optional[float], Optional[float], Optional[float]]:
    p = MARTS_DIR / f"{stock}_market_snapshot.json"
    if not p.exists():
        return None, None, None
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None, None, None
    price = obj.get("price")
    pe = obj.get("pe_ttm")
    dy = obj.get("dividend_yield_ttm")
    try:
        price_f = float(price) if price is not None else None
    except Exception:
        price_f = None
    try:
        pe_f = float(pe) if pe is not None else None
    except Exception:
        pe_f = None
    try:
        dy_f = float(dy) if dy is not None else None
        if dy_f is not None and dy_f > 1:
            dy_f = dy_f / 100.0
    except Exception:
        dy_f = None
    return price_f, pe_f, dy_f


def build_telecom_summary_md(stocks: list[str]) -> str:
    lines: list[str] = []
    lines.append("# 电信行业入口页（Telecom Summary）")
    lines.append("")
    lines.append(f"- 更新时间：{date.today()}")
    lines.append("")
    lines.append("| stock | 总灯 | 报告期 | P | PE | dy | 一句话结论 |")
    lines.append("|---|---|---|---:|---:|---:|---|")

    for stock in stocks:
        t = str(stock).zfill(6)
        sc = _pick_telecom_scorecard_path(t)
        text = sc.read_text(encoding="utf-8") if sc and sc.exists() else ""
        report_date, total_light, conclusion = _extract_fields_from_scorecard(text)
        cleaned_conclusion = _normalize_summary_text(str(conclusion) if conclusion is not None else "NA")

        p, pe, dy = _load_market_snapshot(t)
        lines.append(
            f"| {t} | {total_light} | {report_date} | {_fmt_num(p,2)} | {_fmt_num(pe,2)} | {_fmt_pct(dy,2)} | {cleaned_conclusion} |"
        )

    lines.append("")
    md = "\n".join(lines)
    md = _final_normalize_markdown_tables(md)
    return md
