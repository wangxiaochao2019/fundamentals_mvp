from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Optional

import pandas as pd

from .terminal_risk import append_terminal_risk_section


MARTS_DIR = Path("data") / "marts"
MANUAL_NAME_CSV = Path("data") / "manual" / "ticker_name.csv"
MANUAL_UTILITIES_PATH = Path("data") / "manual" / "utilities_operating_metrics.csv"
MANUAL_OP_COLS = [
    "generation_kwh",
    "utilization_hours",
    "ongrid_price",
    "inflow_tag",
    "nuclear_uptime",
]

_LIGHT_EMOJI = {
    "绿灯": "🟢",
    "黄灯": "🟡",
    "橙灯": "🟠",
}


def _fmt_pct(x: Optional[float], digits: int = 1) -> str:
    if x is None or pd.isna(x):
        return "NA"
    return f"{float(x) * 100:.{digits}f}%"


def _fmt_mul(x: Optional[float], digits: int = 2) -> str:
    if x is None or pd.isna(x):
        return "NA"
    return f"{float(x):.{digits}f}x"


def _fmt_money_yi(x: Optional[float], digits: int = 2) -> str:
    if x is None or pd.isna(x):
        return "NA"
    return f"{float(x) / 1e8:.{digits}f}亿"


def _safe_div(a: Optional[float], b: Optional[float]) -> Optional[float]:
    if a is None or b is None:
        return None
    if pd.isna(a) or pd.isna(b):
        return None
    if float(b) == 0:
        return None
    return float(a) / float(b)


def _fmt_cell(x) -> str:
    if x is None or pd.isna(x):
        return "NA"
    if isinstance(x, float):
        return f"{x:.2f}"
    return str(x)


def _fmt_price(x: Optional[float]) -> str:
    if x is None or pd.isna(x):
        return "NA"
    return f"{float(x):.2f}"


def _norm_dy_to_decimal(dy: Optional[float]) -> Optional[float]:
    if dy is None or pd.isna(dy):
        return None
    v = float(dy)
    if v > 1.0:
        return v / 100.0
    return v


def _load_market_snapshot(stock: str) -> Optional[dict]:
    p = MARTS_DIR / f"{stock}_market_snapshot.json"
    if not p.exists():
        return None
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None

    price = pd.to_numeric(obj.get("price"), errors="coerce")
    pe_ttm = pd.to_numeric(obj.get("pe_ttm"), errors="coerce")
    dy_raw = pd.to_numeric(obj.get("dividend_yield_ttm"), errors="coerce")
    dy = _norm_dy_to_decimal(float(dy_raw)) if pd.notna(dy_raw) else None
    asof = str(obj.get("asof", "NA"))

    return {
        "price": float(price) if pd.notna(price) else None,
        "pe_ttm": float(pe_ttm) if pd.notna(pe_ttm) else None,
        "dy_ttm": dy,
        "asof": asof,
    }


def _market_line(snapshot: Optional[dict]) -> str:
    if snapshot is None:
        return "- 行情（缓存）：NA（请运行 market-cache 手工录入）"
    return (
        f"- 行情（缓存）：P={_fmt_price(snapshot.get('price'))}｜"
        f"PE(TTM)={_fmt_price(snapshot.get('pe_ttm'))}｜"
        f"股息率(TTM)={_fmt_pct(snapshot.get('dy_ttm'), 2)}｜"
        f"asof={snapshot.get('asof', 'NA')}"
    )


def _build_vlow_dividend_anchor_lines(snapshot: Optional[dict], y_req: float = 5.0, action_style: bool = False) -> list[str]:
    lines: list[str] = []
    title = "## 交易纪律（V_low）" if action_style else "## V_low（股息率锚）"
    lines.append(title)
    y_req_dec = float(y_req) / 100.0
    lines.append(f"- 要求收益率 y_req：{float(y_req):.1f}%")

    if y_req_dec <= 0:
        lines.append("- 结果：NA（y_req 必须大于 0）")
        lines.append("")
        return lines

    if snapshot is None:
        lines.append("- 结果：NA（请先运行 market-cache 手工录入 price/pe/dy）")
        lines.append("")
        return lines

    price = snapshot.get("price")
    dy = snapshot.get("dy_ttm")
    lines.append(f"- 当前：P={_fmt_price(price)}｜股息率(TTM)={_fmt_pct(dy, 2)}")

    if dy is None:
        lines.append("- 结果：NA（缺少股息率字段）")
        lines.append("")
        return lines

    if dy >= y_req_dec:
        if action_style:
            lines.append("- 结论：已进入击球区；可按纪律分步建仓，前提是总灯不恶化。")
        else:
            lines.append("- 结论：已进入击球区。")
        lines.append("")
        return lines

    if price is None:
        lines.append("- 结果：未进入击球区；缺少价格，无法计算目标价。")
        lines.append("")
        return lines

    p_req = float(price) * float(dy) / float(y_req_dec)
    drop_pct = 1.0 - p_req / float(price)
    if action_style:
        lines.append(
            f"- 未进入击球区：目标价约 {_fmt_price(p_req)}，距当前仍需回撤 {_fmt_pct(drop_pct, 1)}；未到价前以观察仓/跟踪为主。"
        )
    else:
        lines.append(f"- 未进入击球区：目标价约 {_fmt_price(p_req)}｜距离约 {_fmt_pct(drop_pct, 1)}")
    lines.append("")
    return lines


def _ttm_sum(df: pd.DataFrame, col: str, offset: int = 0) -> Optional[float]:
    d = df.dropna(subset=["date"]).sort_values("date")
    if col not in d.columns or len(d) < 4:
        return None
    if offset == 0:
        w = d.tail(4)
    else:
        if len(d) < 8:
            return None
        w = d.tail(8).head(4)
    s = pd.to_numeric(w[col], errors="coerce").sum()
    if pd.isna(s):
        return None
    return float(s)


def _ttm_ratio(df: pd.DataFrame, num_col: str, den_col: str, offset: int = 0) -> Optional[float]:
    return _safe_div(_ttm_sum(df, num_col, offset=offset), _ttm_sum(df, den_col, offset=offset))


def _load_metrics(stock: str) -> pd.DataFrame:
    p = MARTS_DIR / f"{stock}_metrics.parquet"
    if not p.exists():
        raise FileNotFoundError(
            f"Metrics file not found: {p}\n"
            f"Please run pipeline first, e.g.:\n"
            f"  fmvp run {stock} --no-card"
        )
    m = pd.read_parquet(p).copy()
    if "date" not in m.columns:
        raise ValueError(f"metrics.parquet missing required column: date ({p})")
    m["date"] = pd.to_datetime(m["date"], errors="coerce")
    m = m.dropna(subset=["date"]).sort_values("date")
    if m.empty:
        raise ValueError(f"No valid dated rows in metrics: {p}")
    return m


def resolve_company_name(ticker: str) -> Optional[str]:
    """
    Resolve company short name for output naming / frontmatter.
    Priority:
      1) data/marts filename inference
      2) data/manual/ticker_name.csv (ticker,name)
      3) fallback: None
    """
    t = str(ticker).strip().zfill(6)
    if not t:
        return None

    marts = Path("data") / "marts"
    patterns = [
        f"{t}_*_scorecard.md",
        f"{t}_*_obsidian_card.md",
        f"{t}_*_utilities_scorecard.md",
        f"{t}_*_utilities_obsidian_card.md",
    ]
    for pat in patterns:
        for p in sorted(marts.glob(pat)):
            stem = p.name
            parts = stem.split("_")
            if len(parts) >= 3 and parts[0] == t:
                cand = parts[1].strip()
                if cand and cand != t and not cand.isdigit():
                    return cand

    if MANUAL_NAME_CSV.exists():
        try:
            df = pd.read_csv(MANUAL_NAME_CSV)
            if "ticker" in df.columns and "name" in df.columns:
                hit = df[df["ticker"].astype(str).str.strip().str.zfill(6) == t]
                if not hit.empty:
                    n = str(hit.iloc[0]["name"]).strip()
                    if n and n.lower() != "nan":
                        return n
        except Exception:
            pass

    return None


def _resolve_company_name(stock: str) -> str:
    """
    Best-effort company short name resolver (local-only).
    Priority:
      1) infer from existing mart filenames: data/marts/{stock}_<中文名>_scorecard.md / *_obsidian_card.md
      2) data/std/{stock}_profile_std.parquet (if exists)
      3) data/marts/{stock}_metrics.parquet (ONLY if contains explicit sec_name/stock_name/company_name columns)
      4) fallback to stock
    """
    ticker = str(stock).zfill(6)
    n = resolve_company_name(ticker)
    if n:
        return n
    import re

    # 1) infer from existing filenames (most reliable in this repo)
    try:
        pats = [
            f"{ticker}_*_scorecard.md",
            f"{ticker}_*_obsidian_card.md",
        ]
        cands: list[str] = []
        for pat in pats:
            for p in MARTS_DIR.glob(pat):
                name_part = p.name
                name_part = re.sub(rf"^{re.escape(ticker)}_", "", name_part)
                name_part = re.sub(r"_(scorecard|obsidian_card)\.md$", "", name_part)
                name_part = name_part.strip()
                if name_part and name_part != ticker and name_part != "utilities":
                    cands.append(name_part)
        for s in cands:
            if re.search(r"[\u4e00-\u9fff]", s):
                return s
        if cands:
            return cands[0]
    except Exception:
        pass

    # 2) profile parquet (std) - optional
    p_path = Path("data") / "std" / f"{ticker}_profile_std.parquet"
    if p_path.exists():
        try:
            p = pd.read_parquet(p_path)
            cand_cols = [
                "company_name",
                "sec_name",
                "stock_name",
                "short_name",
                "证券简称",
                "公司简称",
            ]
            for c in cand_cols:
                if c in p.columns:
                    v = p[c].dropna()
                    if len(v) > 0:
                        s = str(v.iloc[-1]).strip()
                        if s and s.lower() != "nan":
                            return s
        except Exception:
            pass

    # 3) metrics parquet (marts) - ONLY explicit columns (avoid generic 'name' contamination)
    m_path = MARTS_DIR / f"{ticker}_metrics.parquet"
    if m_path.exists():
        try:
            m = pd.read_parquet(m_path)
            cand_cols = [
                "company_name",
                "sec_name",
                "stock_name",
                "short_name",
                "证券简称",
                "公司简称",
            ]
            for c in cand_cols:
                if c in m.columns:
                    v = m[c].dropna()
                    if len(v) > 0:
                        s = str(v.iloc[-1]).strip()
                        if s and s.lower() != "nan":
                            return s
        except Exception:
            pass

    return ticker


def resolve_utilities_name(stock: str) -> str:
    return _resolve_company_name(stock)


def _owner_cash_signal(m: pd.DataFrame) -> tuple[Optional[float], str, str]:
    ocf_ttm = _ttm_sum(m, "ocf")
    if ocf_ttm is None:
        return None, "NA", "缺少 OCF 字段，待补字段映射/口径。"

    capex_ttm = _ttm_sum(m, "capex")
    if capex_ttm is not None:
        return ocf_ttm - capex_ttm, "OCF_TTM - CAPEX_TTM", "主口径。"

    fcf_ttm = _ttm_sum(m, "fcf")
    if fcf_ttm is not None:
        return fcf_ttm, "FCF_TTM", "近似口径（CAPEX缺失，改用FCF）。"

    return None, "NA", "缺少 CAPEX/FCF，待补投资现金流口径。"


def _net_debt_ratio_latest(m: pd.DataFrame) -> tuple[Optional[float], str]:
    required = {"interest_bearing_debt", "cash", "equity"}
    if not required.issubset(set(m.columns)):
        return None, "缺少 interest_bearing_debt/cash/equity，待补字段映射。"
    last = m.iloc[-1]
    debt = pd.to_numeric(last.get("interest_bearing_debt"), errors="coerce")
    cash = pd.to_numeric(last.get("cash"), errors="coerce")
    equity = pd.to_numeric(last.get("equity"), errors="coerce")
    if pd.isna(debt) or pd.isna(cash) or pd.isna(equity) or float(equity) == 0:
        return None, "最新期数值缺失或权益为0，待补核对。"
    return (float(debt) - float(cash)) / float(equity), "(有息债务-现金)/权益（最新）"


def _interest_cover_ttm(m: pd.DataFrame) -> tuple[Optional[float], str]:
    if "ebit" not in m.columns:
        return None, "缺少 ebit，待补字段映射。"
    if "fin_expense" not in m.columns:
        return None, "缺少 fin_expense，待补字段映射。"
    ebit_ttm = _ttm_sum(m, "ebit")
    fin_ttm = _ttm_sum(m, "fin_expense")
    if ebit_ttm is None or fin_ttm is None:
        return None, "TTM 数据不足，待补核对。"
    den = abs(fin_ttm)
    if den == 0:
        return None, "财务费用TTM为0，暂不计算。"
    return float(ebit_ttm) / float(den), "EBIT_TTM/|财务费用TTM|"


def _growth_proxy_ttm(m: pd.DataFrame) -> tuple[Optional[float], str]:
    capex_ttm = _ttm_sum(m, "capex")
    rev_ttm = _ttm_sum(m, "revenue")
    if capex_ttm is not None and rev_ttm is not None and rev_ttm != 0:
        return _safe_div(capex_ttm, rev_ttm), "CAPEX/收入(TTM)（增长管线替代哨兵）"
    return None, "缺少 CAPEX/收入，待补在建工程/固定资产字段映射。"


def _pipeline_real_sentinel(m: pd.DataFrame) -> tuple[Optional[float], Optional[float], Optional[float], str]:
    if "cip" not in m.columns or "ppe" not in m.columns:
        return None, None, None, "缺少 cip/ppe 字段，回退 CAPEX/收入(TTM)。"

    d = m.dropna(subset=["date"]).sort_values("date")
    if d.empty:
        return None, None, None, "无有效报告期数据，回退 CAPEX/收入(TTM)。"

    latest = d.iloc[-1]
    cip_latest = pd.to_numeric(latest.get("cip"), errors="coerce")
    ppe_latest = pd.to_numeric(latest.get("ppe"), errors="coerce")

    cip_to_ppe_latest = None
    if pd.notna(cip_latest) and pd.notna(ppe_latest) and float(ppe_latest) != 0:
        cip_to_ppe_latest = float(cip_latest) / float(ppe_latest)

    ppe_yoy = None
    cip_yoy = None
    if len(d) >= 5:
        ppe_prev = pd.to_numeric(d.iloc[-5].get("ppe"), errors="coerce")
        cip_prev = pd.to_numeric(d.iloc[-5].get("cip"), errors="coerce")

        if pd.notna(ppe_latest) and pd.notna(ppe_prev) and float(ppe_prev) != 0:
            ppe_yoy = float(ppe_latest) / float(ppe_prev) - 1.0
        if pd.notna(cip_latest) and pd.notna(cip_prev) and float(cip_prev) != 0:
            cip_yoy = float(cip_latest) / float(cip_prev) - 1.0

    if cip_to_ppe_latest is not None:
        return cip_to_ppe_latest, ppe_yoy, cip_yoy, "增长管线真实哨兵（cip/ppe）"
    return None, ppe_yoy, cip_yoy, "cip/ppe 不可算，回退 CAPEX/收入(TTM)。"


def _calc_total_light(
    owner_cash_ttm: Optional[float],
    cash_quality_ttm: Optional[float],
    growth_proxy_ttm: Optional[float],
) -> tuple[str, str]:
    if owner_cash_ttm is None or cash_quality_ttm is None:
        return "黄灯", "关键数据缺失，按保守规则默认黄灯。"
    if owner_cash_ttm < 0 and cash_quality_ttm < 0.8:
        return "橙灯", "可分配现金流为负且现金质量偏弱（OCF/净利<0.8）。"
    if owner_cash_ttm < 0 or cash_quality_ttm < 0.8:
        if owner_cash_ttm < 0:
            if growth_proxy_ttm is not None and growth_proxy_ttm >= 0.6:
                return (
                    "黄灯",
                    "扩张期黄灯：CAPEX 高、FCF 为负，属于建设/投产阶段；重点盯杠杆与利息覆盖、投产节奏（核电看利用率/投产），而不是把它当经营恶化。",
                )
            return "黄灯", "恶化型黄灯：FCF 为负但投资强度不高，需排查经营端/回款/成本端问题。"

        return "黄灯", "现金质量黄灯：OCF/净利偏弱，优先排查回款/一次性项目/费用资本化等。"
    return "绿灯", "现金生成与现金质量均未触发预警。"


def _load_operating_manual(stock: str) -> tuple[pd.DataFrame, str]:
    base = pd.DataFrame(columns=["date", *MANUAL_OP_COLS])
    if not MANUAL_UTILITIES_PATH.exists():
        return base, "未填手工数据（文件不存在：data/manual/utilities_operating_metrics.csv）"

    try:
        raw = pd.read_csv(MANUAL_UTILITIES_PATH, dtype={"ticker": str})
    except Exception as e:
        return base, f"未填手工数据（读取失败：{e}）"

    for c in ["ticker", "date", *MANUAL_OP_COLS]:
        if c not in raw.columns:
            raw[c] = pd.NA

    raw["date"] = pd.to_datetime(raw["date"], errors="coerce")
    s = str(stock)
    df = raw.loc[raw["ticker"].astype(str) == s, ["date", *MANUAL_OP_COLS]].copy()
    df = df.dropna(subset=["date"]).sort_values("date")
    if df.empty:
        return base, "未填手工数据（该 ticker 无记录）"

    df = df.drop_duplicates(subset=["date"], keep="last")
    return df, "已合并手工运营数据"


def _build_trend_window_with_operating(m: pd.DataFrame, stock: str) -> tuple[pd.DataFrame, str]:
    d = m.dropna(subset=["date"]).sort_values("date").tail(8).copy()
    op_df, op_note = _load_operating_manual(stock)
    d = d.merge(op_df, on="date", how="left")
    for c in MANUAL_OP_COLS:
        if c not in d.columns:
            d[c] = pd.NA
    d = d.sort_values("date")
    # display-only forward fill for operating sentinel readability
    d[MANUAL_OP_COLS] = d[MANUAL_OP_COLS].ffill()
    return d, op_note


def _build_trend_table_lines(d: pd.DataFrame) -> list[str]:
    lines: list[str] = []
    lines.append("## 趋势表（最近8期）")
    lines.append("| 报告期 | 可分配现金流替代 | 现金质量(OCF/净利) | 净负债率 | 投资强度替代 | cip/ppe |")
    lines.append("|---|---:|---:|---:|---:|---:|")

    for _, r in d.iterrows():
        ocf = pd.to_numeric(r.get("ocf"), errors="coerce") if "ocf" in d.columns else None
        capex = pd.to_numeric(r.get("capex"), errors="coerce") if "capex" in d.columns else None
        fcf = pd.to_numeric(r.get("fcf"), errors="coerce") if "fcf" in d.columns else None
        ni = pd.to_numeric(r.get("net_income"), errors="coerce") if "net_income" in d.columns else None
        debt = pd.to_numeric(r.get("interest_bearing_debt"), errors="coerce") if "interest_bearing_debt" in d.columns else None
        cash = pd.to_numeric(r.get("cash"), errors="coerce") if "cash" in d.columns else None
        equity = pd.to_numeric(r.get("equity"), errors="coerce") if "equity" in d.columns else None
        rev = pd.to_numeric(r.get("revenue"), errors="coerce") if "revenue" in d.columns else None
        cip = pd.to_numeric(r.get("cip"), errors="coerce") if "cip" in d.columns else None
        ppe = pd.to_numeric(r.get("ppe"), errors="coerce") if "ppe" in d.columns else None

        owner_q: Optional[float]
        if ocf is not None and pd.notna(ocf) and capex is not None and pd.notna(capex):
            owner_q = float(ocf) - float(capex)
        elif fcf is not None and pd.notna(fcf):
            owner_q = float(fcf)
        else:
            owner_q = None

        cashq_q = _safe_div(float(ocf), float(ni)) if ocf is not None and ni is not None and pd.notna(ocf) and pd.notna(ni) else None
        ndr_q = _safe_div(float(debt) - float(cash), float(equity)) if debt is not None and cash is not None and equity is not None and pd.notna(debt) and pd.notna(cash) and pd.notna(equity) else None
        capex_int_q = _safe_div(float(capex), float(rev)) if capex is not None and rev is not None and pd.notna(capex) and pd.notna(rev) else None
        cip_to_ppe_q = _safe_div(float(cip), float(ppe)) if cip is not None and ppe is not None and pd.notna(cip) and pd.notna(ppe) else None

        lines.append(
            f"| {r['date'].date()} | {_fmt_money_yi(owner_q)} | {_fmt_mul(cashq_q)} | {_fmt_pct(ndr_q, 1)} | {_fmt_pct(capex_int_q, 1)} | {_fmt_mul(cip_to_ppe_q)} |"
        )
    lines.append("")
    return lines


def _build_operating_sentinel_lines(d: pd.DataFrame, op_note: str) -> list[str]:
    lines: list[str] = []
    lines.append("## 运营哨兵（可选，水电/核电）")
    lines.append(f"- 说明：{op_note}")
    lines.append("| 报告期 | generation_kwh | utilization_hours | ongrid_price | inflow_tag | nuclear_uptime |")
    lines.append("|---|---:|---:|---:|---|---:|")
    for _, r in d.iterrows():
        lines.append(
            f"| {r['date'].date()} | {_fmt_cell(r.get('generation_kwh'))} | {_fmt_cell(r.get('utilization_hours'))} | {_fmt_cell(r.get('ongrid_price'))} | {_fmt_cell(r.get('inflow_tag'))} | {_fmt_cell(r.get('nuclear_uptime'))} |"
        )
    lines.append("")
    return lines


@dataclass
class UtilitiesAnalysis:
    stock: str
    latest_date: str
    total_light: str
    conclusion: str
    market_snapshot: Optional[dict]
    owner_cash_ttm: Optional[float]
    owner_cash_basis: str
    owner_cash_note: str
    cash_quality_ttm: Optional[float]
    net_debt_ratio_latest: Optional[float]
    net_debt_note: str
    interest_cover_ttm: Optional[float]
    interest_cover_note: str
    cip_to_ppe_latest: Optional[float]
    ppe_yoy: Optional[float]
    cip_yoy: Optional[float]
    pipeline_note: str
    growth_proxy_ttm: Optional[float]
    growth_proxy_basis: str
    trend_window: pd.DataFrame
    trend_table_md: list[str]
    operating_sentinel_md: list[str]
    triggers: list[str]


def _build_analysis(stock: str) -> UtilitiesAnalysis:
    m = _load_metrics(stock)
    latest_date = str(m.iloc[-1]["date"].date())
    market_snapshot = _load_market_snapshot(stock)
    trend_window, op_note = _build_trend_window_with_operating(m, stock)

    owner_cash_ttm, owner_cash_basis, owner_cash_note = _owner_cash_signal(m)
    cash_quality_ttm = _ttm_ratio(m, "ocf", "net_income")
    net_debt_ratio_latest, net_debt_note = _net_debt_ratio_latest(m)
    interest_cover_ttm, interest_cover_note = _interest_cover_ttm(m)
    cip_to_ppe_latest, ppe_yoy, cip_yoy, pipeline_note = _pipeline_real_sentinel(m)
    growth_proxy_ttm, growth_proxy_basis = _growth_proxy_ttm(m)
    total_light, conclusion = _calc_total_light(owner_cash_ttm, cash_quality_ttm, growth_proxy_ttm)

    triggers = [
        "- 若 OCF/净利（TTM）< 0.8：现金质量触发黄灯。",
        "- 若 可分配现金流（TTM）< 0：现金分配能力触发黄灯。",
        "- 若两项同时触发：总灯升级为橙灯。",
        "- 若关键字段缺失：按保守规则维持黄灯，并标记待补字段映射/口径。",
        "- 黄灯若为扩张期驱动（CAPEX/收入高）：重点看投产节奏/利用率与融资条件。",
        "- 黄灯若为现金质量驱动（OCF/净利低）：重点看应收与经营现金流的结构性恶化。",
    ]

    return UtilitiesAnalysis(
        stock=stock,
        latest_date=latest_date,
        total_light=total_light,
        conclusion=conclusion,
        market_snapshot=market_snapshot,
        owner_cash_ttm=owner_cash_ttm,
        owner_cash_basis=owner_cash_basis,
        owner_cash_note=owner_cash_note,
        cash_quality_ttm=cash_quality_ttm,
        net_debt_ratio_latest=net_debt_ratio_latest,
        net_debt_note=net_debt_note,
        interest_cover_ttm=interest_cover_ttm,
        interest_cover_note=interest_cover_note,
        cip_to_ppe_latest=cip_to_ppe_latest,
        ppe_yoy=ppe_yoy,
        cip_yoy=cip_yoy,
        pipeline_note=pipeline_note,
        growth_proxy_ttm=growth_proxy_ttm,
        growth_proxy_basis=growth_proxy_basis,
        trend_window=trend_window,
        trend_table_md=_build_trend_table_lines(trend_window),
        operating_sentinel_md=_build_operating_sentinel_lines(trend_window, op_note),
        triggers=triggers,
    )


def build_utilities_scorecard_md(stock: str, name: Optional[str] = None, y_req: float = 5.0) -> str:
    a = _build_analysis(stock)
    lines: list[str] = []
    lines.append(f"# {stock} 基本面一页纸（公用事业增强版-MVP）")
    lines.append("")
    lines.append("## 结论（先看信号）")
    lines.append(f"- 最新报告期：{a.latest_date}")
    lines.append(f"- 总灯：{a.total_light}（{_LIGHT_EMOJI.get(a.total_light, '⚪️')}）")
    lines.append(f"- 一句话结论：{a.conclusion}")
    lines.append(_market_line(a.market_snapshot))
    lines.append("")
    lines.append("## 总灯")
    lines.append(f"- 判定：{a.total_light}")
    lines.append("- 规则：缺关键数据默认黄；可分配现金流<0且OCF/净利<0.8 -> 橙；触发一个 -> 黄；否则绿。")
    lines.append("")
    lines.append("## 四个核心信号（公用事业版）")
    lines.append(
        f"1) 可分配现金流（TTM替代）：{_fmt_money_yi(a.owner_cash_ttm)}｜口径：{a.owner_cash_basis}｜说明：{a.owner_cash_note}"
    )
    lines.append(f"2) 现金质量（TTM OCF/净利）：{_fmt_mul(a.cash_quality_ttm)}")
    lines.append(
        f"3) 杠杆与利息风险：净负债率={_fmt_pct(a.net_debt_ratio_latest,1)}｜利息覆盖={_fmt_mul(a.interest_cover_ttm)}"
    )
    lines.append(f"   - 净负债率说明：{a.net_debt_note}")
    lines.append(f"   - 利息覆盖说明：{a.interest_cover_note}")
    if a.cip_to_ppe_latest is not None:
        lines.append(
            f"4) 增长管线真实哨兵：CIP/PPE(最新)={_fmt_mul(a.cip_to_ppe_latest)}｜PPE同比={_fmt_pct(a.ppe_yoy,1)}｜CIP同比={_fmt_pct(a.cip_yoy,1)}"
        )
        lines.append(f"   - 说明：{a.pipeline_note}")
    else:
        lines.append(
            f"4) 增长管线替代哨兵：{_fmt_pct(a.growth_proxy_ttm,1)}｜口径：{a.growth_proxy_basis}"
        )
        lines.append(f"   - 说明：{a.pipeline_note}")
    lines.append("")
    lines.extend(a.trend_table_md)
    lines.extend(a.operating_sentinel_md)
    lines.extend(_build_vlow_dividend_anchor_lines(a.market_snapshot, y_req=y_req, action_style=False))
    lines.append("## 触发器")
    lines.extend(a.triggers)
    lines.append("")
    return "\n".join(lines)


def build_utilities_obsidian_card_md(stock: str, name: Optional[str] = None, y_req: float = 5.0) -> str:
    ticker = str(stock).zfill(6)
    a = _build_analysis(ticker)
    name_show = name or stock

    lines: list[str] = []
    lines.append("---")
    lines.append("asset_type: 公用事业（水电/核电）")
    lines.append(f"ticker: {ticker}")
    lines.append(f"name: {name_show}")
    lines.append("data_source: metrics.parquet")
    lines.append(f"report_date: {a.latest_date}")
    lines.append(f"updated: {date.today()}")
    lines.append("version: v1")
    lines.append("---")
    lines.append("")
    lines.append(f"# 资产卡｜{ticker} {name_show}｜公用事业增强版｜{a.latest_date}")
    lines.append("")
    lines.append("## 一句话结论")
    lines.append(f"- 总灯：{a.total_light}（{_LIGHT_EMOJI.get(a.total_light, '⚪️')}）")
    lines.append(f"- 结论：{a.conclusion}")
    lines.append("")
    lines.append("## 四个核心信号（公用事业版）")
    lines.append(
        f"- 信号1 可分配现金流（TTM替代）：{_fmt_money_yi(a.owner_cash_ttm)}｜{a.owner_cash_basis}｜{a.owner_cash_note}"
    )
    lines.append(f"- 信号2 现金质量（TTM OCF/净利）：{_fmt_mul(a.cash_quality_ttm)}")
    lines.append(
        f"- 信号3 杠杆与利息风险：净负债率={_fmt_pct(a.net_debt_ratio_latest,1)}｜利息覆盖={_fmt_mul(a.interest_cover_ttm)}"
    )
    lines.append(f"  - 净负债率说明：{a.net_debt_note}")
    lines.append(f"  - 利息覆盖说明：{a.interest_cover_note}")
    if a.cip_to_ppe_latest is not None:
        lines.append(
            f"- 信号4 增长管线真实哨兵：CIP/PPE(最新)={_fmt_mul(a.cip_to_ppe_latest)}｜PPE同比={_fmt_pct(a.ppe_yoy,1)}｜CIP同比={_fmt_pct(a.cip_yoy,1)}"
        )
        lines.append(f"  - 说明：{a.pipeline_note}")
    else:
        lines.append(f"- 信号4 增长管线替代哨兵：{_fmt_pct(a.growth_proxy_ttm,1)}｜{a.growth_proxy_basis}")
        lines.append(f"  - 说明：{a.pipeline_note}")
    lines.append("")
    lines.extend(a.trend_table_md)
    lines.extend(a.operating_sentinel_md)
    lines.extend(_build_vlow_dividend_anchor_lines(a.market_snapshot, y_req=y_req, action_style=True))
    lines.append("## 触发器")
    lines.extend(a.triggers)
    lines.append("")
    lines.append("## 下一步行动 checklist")
    lines.append("- [ ] 补齐利息覆盖字段映射（fin_expense）。")
    lines.append("- [ ] 补齐在建工程/固定资产字段映射，替代增长哨兵。")
    lines.append("- [ ] 接入 utilities 专用 V_low 估值模块。")
    lines.append("- [ ] 与财报披露口径做一次人工对表复核。")
    lines.append("")
    return append_terminal_risk_section("\n".join(lines))
