from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path
from typing import Optional

import pandas as pd


MARTS_DIR = Path("data") / "marts"


def _fmt_pct(x: Optional[float], digits: int = 1) -> str:
    if x is None or pd.isna(x):
        return "NA"
    return f"{float(x) * 100:.{digits}f}%"


def _fmt_num(x: Optional[float], digits: int = 2) -> str:
    if x is None or pd.isna(x):
        return "NA"
    return f"{float(x):.{digits}f}"


def _norm_dy_dec(v: Optional[float]) -> Optional[float]:
    if v is None or pd.isna(v):
        return None
    x = float(v)
    if x > 1.0:
        return x / 100.0
    return x


def _extract_from_scorecard(text: str) -> tuple[str, str, str]:
    report_date = "NA"
    total_light = "NA"
    conclusion = "NA"

    m_date = re.search(r"最新报告期：\s*([^\n]+)", text)
    if m_date:
        report_date = m_date.group(1).strip()

    m_light = re.search(r"总灯：\s*([^\s（\n]+)", text)
    if m_light:
        total_light = m_light.group(1).strip()

    m_con = re.search(r"一句话结论：\s*([^\n]+)", text)
    if m_con:
        conclusion = m_con.group(1).strip()

    return report_date, total_light, conclusion


def _load_market_snapshot(stock: str) -> tuple[Optional[float], Optional[float], Optional[float], str]:
    p = MARTS_DIR / f"{stock}_market_snapshot.json"
    if not p.exists():
        return None, None, None, "NA"
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None, None, None, "NA"

    price = pd.to_numeric(obj.get("price"), errors="coerce")
    pe = pd.to_numeric(obj.get("pe_ttm"), errors="coerce")
    dy = pd.to_numeric(obj.get("dividend_yield_ttm"), errors="coerce")
    asof = str(obj.get("asof", "NA"))
    return (
        float(price) if pd.notna(price) else None,
        float(pe) if pd.notna(pe) else None,
        _norm_dy_dec(float(dy)) if pd.notna(dy) else None,
        asof,
    )


def _pick_utilities_scorecard_path(stock: str) -> Optional[Path]:
    pats = sorted(MARTS_DIR.glob(f"{stock}_*_utilities_scorecard.md"))
    return pats[0] if pats else None


def _load_latest_operating_metrics(stock: str) -> tuple[Optional[str], Optional[float]]:
    p = Path("data") / "manual" / "utilities_operating_metrics.csv"
    if not p.exists():
        return None, None
    try:
        df = pd.read_csv(p, dtype=str).copy()
    except Exception:
        return None, None

    ticker_col = "stock" if "stock" in df.columns else ("ticker" if "ticker" in df.columns else None)
    if ticker_col is None:
        return None, None

    date_col = "date" if "date" in df.columns else ("报告期" if "报告期" in df.columns else None)
    if date_col is None:
        return None, None

    def _key(x: object) -> str:
        s = str(x).strip()
        if s.isdigit() and len(s) <= 6:
            return s.zfill(6)
        return s

    target = _key(stock)
    d = df.loc[df[ticker_col].map(_key) == target].copy()
    if d.empty:
        return None, None

    d["_date"] = pd.to_datetime(d[date_col], errors="coerce")
    d = d.dropna(subset=["_date"]).sort_values("_date")
    if d.empty:
        return None, None

    latest = d.iloc[-1]
    inflow = latest.get("inflow_tag") if "inflow_tag" in d.columns else None
    if inflow is not None:
        inflow = str(inflow).strip()
        if inflow == "" or inflow.lower() == "nan":
            inflow = None

    uptime = latest.get("nuclear_uptime") if "nuclear_uptime" in d.columns else None
    uptime_num = pd.to_numeric(uptime, errors="coerce")
    if pd.isna(uptime_num):
        return inflow, None
    v = float(uptime_num)
    if v > 1.0:
        v = v / 100.0
    return inflow, v


def _load_pipeline_metrics(stock: str) -> tuple[Optional[float], Optional[float], Optional[float], bool]:
    p = MARTS_DIR / f"{stock}_metrics.parquet"
    if not p.exists():
        return None, None, None, False
    try:
        m = pd.read_parquet(p).copy()
    except Exception:
        return None, None, None, False
    if "date" not in m.columns:
        return None, None, None, False
    m["date"] = pd.to_datetime(m["date"], errors="coerce")
    m = m.dropna(subset=["date"]).sort_values("date")
    m = m.drop_duplicates(subset=["date"], keep="last")
    has_cols = ("cip" in m.columns) and ("ppe" in m.columns)
    if m.empty or not has_cols:
        return None, None, None, has_cols

    latest = m.iloc[-1]
    cip_latest = pd.to_numeric(latest.get("cip"), errors="coerce")
    ppe_latest = pd.to_numeric(latest.get("ppe"), errors="coerce")
    cip_to_ppe = None
    if pd.notna(cip_latest) and pd.notna(ppe_latest) and float(ppe_latest) != 0:
        cip_to_ppe = float(cip_latest) / float(ppe_latest)

    ppe_yoy = None
    cip_yoy = None
    if len(m) >= 5:
        ppe_prev = pd.to_numeric(m.iloc[-5].get("ppe"), errors="coerce")
        cip_prev = pd.to_numeric(m.iloc[-5].get("cip"), errors="coerce")
        if pd.notna(ppe_latest) and pd.notna(ppe_prev) and float(ppe_prev) != 0:
            ppe_yoy = float(ppe_latest) / float(ppe_prev) - 1.0
        if pd.notna(cip_latest) and pd.notna(cip_prev) and float(cip_prev) != 0:
            cip_yoy = float(cip_latest) / float(cip_prev) - 1.0

    return cip_to_ppe, ppe_yoy, cip_yoy, True


def stocks_missing_cip_ppe(stocks: list[str]) -> list[str]:
    missing: list[str] = []
    for stock in stocks:
        p = MARTS_DIR / f"{stock}_metrics.parquet"
        if not p.exists():
            missing.append(stock)
            continue
        try:
            m = pd.read_parquet(p)
        except Exception:
            missing.append(stock)
            continue
        if "cip" not in m.columns or "ppe" not in m.columns:
            missing.append(stock)
    return missing


def _vlow_anchor(price: Optional[float], dy_dec: Optional[float], y_req: float) -> tuple[str, Optional[float], Optional[float]]:
    y_req_dec = float(y_req) / 100.0
    if y_req_dec <= 0 or price is None or dy_dec is None:
        return "NA", None, None
    if dy_dec >= y_req_dec:
        return "IN", price, 0.0
    p_req = float(price) * float(dy_dec) / float(y_req_dec)
    drop_pct = 1.0 - p_req / float(price)
    return "OUT", p_req, drop_pct


def _md_table_sep(aligns: list[str]) -> str:
    parts: list[str] = []
    for a in aligns:
        if a == "right":
            parts.append("---:")
        else:
            parts.append("---")
    return "|" + "|".join(parts) + "|"


def _cell(v: object) -> str:
    if v is None:
        return "NA"
    try:
        if pd.isna(v):
            return "NA"
    except Exception:
        pass
    s = str(v).strip()
    if not s:
        return "NA"
    s = s.replace("\r", " ").replace("\n", " ")
    # Markdown tables: "\|" is not reliably treated as a literal pipe and may break columns.
    # Use full-width pipe instead.
    s = s.replace("|", "｜")
    return s


def build_utilities_summary_md(stocks: list[str], y_req: float = 5.0) -> str:
    headers = [
        "stock",
        "总灯",
        "报告期",
        "zone",
        "P",
        "dy",
        "PE",
        "y_req",
        "V_low目标价",
        "距离%",
        "CIP/PPE",
        "PPEYoY",
        "CIPYoY",
        "inflow_tag_latest",
        "nuclear_uptime_latest",
        "asof",
        "一句话结论",
    ]
    right_cols = {"P", "dy", "PE", "y_req", "V_low目标价", "距离%", "CIP/PPE", "PPEYoY", "CIPYoY", "nuclear_uptime_latest"}
    aligns = ["right" if h in right_cols else "left" for h in headers]

    rows: list[list[str]] = []
    for stock in stocks:
        sc_path = _pick_utilities_scorecard_path(stock)
        text = sc_path.read_text(encoding="utf-8") if sc_path and sc_path.exists() else ""
        report_date, total_light, conclusion = _extract_from_scorecard(text)

        price, pe_ttm, dy_dec, asof = _load_market_snapshot(stock)
        cip_to_ppe, ppe_yoy, cip_yoy, _ = _load_pipeline_metrics(stock)
        inflow_tag_latest, nuclear_uptime_latest = _load_latest_operating_metrics(stock)
        v_state, p_req, drop_pct = _vlow_anchor(price, dy_dec, y_req=y_req)

        rows.append(
            [
                stock,
                total_light,
                report_date,
                v_state,
                _fmt_num(price, 2),
                _fmt_pct(dy_dec, 2),
                _fmt_num(pe_ttm, 2),
                f"{float(y_req):.1f}%",
                _fmt_num(p_req, 2),
                _fmt_pct(drop_pct, 1),
                _fmt_num(cip_to_ppe, 2),
                _fmt_pct(ppe_yoy, 1),
                _fmt_pct(cip_yoy, 1),
                inflow_tag_latest if inflow_tag_latest is not None else "NA",
                _fmt_pct(nuclear_uptime_latest, 1),
                asof,
                conclusion,
            ]
        )

    out: list[str] = []
    out.append("# 公用事业行业入口页（Utilities Summary）")
    out.append("")
    out.append(f"- 更新时间：{date.today()}")
    out.append(f"- y_req：{float(y_req):.1f}%（统一口径）")
    out.append("")
    out.append("| " + " | ".join(_cell(h) for h in headers) + " |")
    out.append(_md_table_sep(aligns))
    for row in rows:
        out.append("| " + " | ".join(_cell(c) for c in row) + " |")
    out.append("")
    return "\n".join(out)


def build_utilities_industry_card_md(stocks: list[str]) -> str:
    lines = []

    lines.append("# 公用事业行业入口")
    lines.append("")
    lines.append("## 公司列表")
    lines.append("")

    for s in stocks:
        ticker = str(s).zfill(6)
        lines.append(f"- [[{ticker}_utilities_obsidian_card]]")

    lines.append("")
    lines.append("## 行业 summary")
    lines.append("")
    lines.append("- [[utilities_summary]]")

    return "\n".join(lines)
