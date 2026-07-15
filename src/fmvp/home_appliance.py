from __future__ import annotations

# =========================
# HomeAppliance "Total Light" System (copy-paste injected)
# =========================

from typing import Dict, List, Tuple, Any

from .terminal_risk import append_terminal_risk_section


_LIGHT_ORDER = {"GREEN": 0, "YELLOW": 1, "ORANGE": 2}
_LIGHT_EMOJI = {"GREEN": "🟢", "YELLOW": "🟡", "ORANGE": "🟠", "NA": "⚪️"}


def _safe_float(x) -> float | None:
    try:
        if x is None:
            return None
        return float(x)
    except Exception:
        return None


def _trend_label(x) -> str:
    """
    capex_trend / fcf_trend 的允许值：
    "up" / "stable" / "down"
    """
    if x in ("up", "stable", "down"):
        return x
    return "stable"



def _home_appliance_signal_lights(data):
    lights = {}

    # 1️⃣ FCF 稳定性灯
    fcf_decline = data.get("fcf_decline_two_periods")
    if fcf_decline:
        lights["FCF稳定性"] = "ORANGE"
    else:
        lights["FCF稳定性"] = "GREEN"

    # 2️⃣ CAPEX 强度灯
    capex_rise = data.get("capex_rise_two_periods")
    if capex_rise:
        lights["CAPEX强度"] = "YELLOW"
    else:
        lights["CAPEX强度"] = "GREEN"

    # 3️⃣ 净现金趋势灯
    net_cash_decline = data.get("net_cash_decline_two_periods", False)
    if net_cash_decline:
        lights["净现金趋势"] = "YELLOW"
    else:
        lights["净现金趋势"] = "GREEN"

    # 4️⃣ 分红安全灯
    coverage = data.get("fcf_dividend")
    if coverage is None:
        lights["分红安全"] = "YELLOW"
    elif coverage < 1:
        lights["分红安全"] = "ORANGE"
    elif coverage < 1.2:
        lights["分红安全"] = "YELLOW"
    else:
        lights["分红安全"] = "GREEN"

    return lights



def _worst_light(lights: Dict[str, str]) -> str:
    """
    总灯 = 最差项原则。
    但如果存在 NA（数据缺失），我们保守处理：至少 YELLOW。
    """
    worst = "GREEN"
    has_na = False
    for v in lights.values():
        if v == "NA":
            has_na = True
            continue
        if _LIGHT_ORDER[v] > _LIGHT_ORDER[worst]:
            worst = v
    if has_na and worst == "GREEN":
        return "YELLOW"
    return worst


def _downgrade_one_level(light: str) -> str:
    if light == "GREEN":
        return "YELLOW"
    if light == "YELLOW":
        return "ORANGE"
    return light


def home_appliance_evaluate_total_light(data: Dict[str, Any]) -> Tuple[str, List[str], Dict[str, str]]:
    """
    返回：
      home_appliance_total_light: GREEN/YELLOW/ORANGE
      home_appliance_light_reasons: 原因列表（可解释、可复核）
      sub_lights: 四项分灯
    """
    sub_lights = _home_appliance_signal_lights(data)
    total = _worst_light(sub_lights)

    reasons: List[str] = []
    # 分项原因
    for k, v in sub_lights.items():
        if v in ("YELLOW", "ORANGE"):
            reasons.append(f"{k}={_LIGHT_EMOJI[v]}{v}")
        if v == "NA":
            reasons.append(f"{k}=⚪️NA(数据缺失)")

    # 趋势触发器（如果你有 8 期表，可从那里算；没有就先传 False）
    if data.get("fcf_decline_two_periods"):
        total = _downgrade_one_level(total)
        reasons.append("触发器：FCF连续两期下降 → 总灯降级")

    if data.get("capex_rise_two_periods"):
        total = _downgrade_one_level(total)
        reasons.append("触发器：CAPEX连续两期上升 → 总灯降级")

    if data.get("interest_cover_decline_two_periods"):
        total = _downgrade_one_level(total)
        reasons.append("触发器：利息覆盖连续两期下降 → 总灯降级")

    return total, reasons, sub_lights






# ====== AUTO: home_appliance_input builder (shared) ======
def _two_period_decline(series) -> bool:
    try:
        s = series.dropna()
    except Exception:
        return False
    if len(s) < 3:
        return False
    a, b, c = s.iloc[-3], s.iloc[-2], s.iloc[-1]
    try:
        return (c < b) and (b < a)
    except Exception:
        return False

def _two_period_rise(series) -> bool:
    try:
        s = series.dropna()
    except Exception:
        return False
    if len(s) < 3:
        return False
    a, b, c = s.iloc[-3], s.iloc[-2], s.iloc[-1]
    try:
        return (c > b) and (b > a)
    except Exception:
        return False

def build_home_appliance_light_input_from_df8(df8, fcf_dividend=None) -> dict:
    """
    统一口径的 home_appliance_input：scorecard / obsidian_card 共用
    依赖 df8 里已经有：
      - capex_intensity_q
      - fcf_margin_q
      - net_cash
    """
    fcf_decline_two = _two_period_decline(df8.get("fcf_margin_q")) if df8 is not None else False
    capex_rise_two  = _two_period_rise(df8.get("capex_intensity_q")) if df8 is not None else False
    net_cash_decline_two = _two_period_decline(df8.get("net_cash")) if df8 is not None else False

    return {
        "fcf_dividend": fcf_dividend,
        "fcf_decline_two_periods": bool(fcf_decline_two),
        "capex_rise_two_periods": bool(capex_rise_two),
        "net_cash_decline_two_periods": bool(net_cash_decline_two),
    }
# ====== AUTO: end ======


def _dedupe_md_heading_block(md: str, heading: str) -> str:
    """
    去重同名二级标题块（## xxx）：只保留最后一个块。
    - heading 形如 "## 结构总灯（家电专属）"
    """
    re = __import__('re')  # AUTO: ensure re is always defined
    if not md or not heading:
        return md
    pat = r"(?s)\n" + re.escape(heading) + r"\n.*?(?=\n## |\Z)"
    blocks = re.findall(pat, md)
    if len(blocks) <= 1:
        return md
    md2 = re.sub(pat, "\n", md)
    md2 = md2.rstrip() + "\n" + blocks[-1].lstrip("\n")
    return md2

def _strip_home_appliance_total_light_from_score_md(md: str) -> str:
    import re
    """
    Obsidian 卡片里会嵌入 score_md（scorecard全文）。
    为避免“触发器/结构总灯”在卡片里出现两次、且触发器跑到“结构总灯（家电专属）”标题前，
    这里把 score_md 里的整段 “## 家电行业结构总灯 ...” 删除。
    """
    if not md:
        return md
    # 删除：从结构总灯标题开始，到下一个 "## " 标题前结束（或文件末尾）
    md2 = re.sub(r"(?s)\n## 家电行业结构总灯\n.*?(?=\n## |\Z)", "\n", md)
    md2 = re.sub(r"(?s)\n## 结构总灯（家电专属）\n.*?(?=\n## |\Z)", "\n", md2)
    return md2

def _append_home_appliance_total_light_blocks(lines, title, bold=False, home_appliance_input=None) -> None:
    """
    把 home_appliance_input 补齐默认 key（不覆盖已传入的值），再评估总灯并写入 md。
    """
    defaults = {
            "fcf_dividend": None,
            "interest_cover": None,
            "net_debt_ratio": None,
            "fcf_decline_two_periods": False,
            "capex_rise_two_periods": False,
            "interest_cover_decline_two_periods": False,
            "net_cash_decline_two_periods": False,
        }

    if home_appliance_input is None:
        home_appliance_input = defaults
    else:
        try:
            home_appliance_input = dict(home_appliance_input)
        except Exception:
            home_appliance_input = {}
        # ✅ merge：先 defaults，再用传入值覆盖
        d = dict(defaults)
        d.update(home_appliance_input)
        home_appliance_input = d

    home_appliance_total_light, home_appliance_light_reasons, home_appliance_sub_lights = home_appliance_evaluate_total_light(home_appliance_input)

    lines.append("")
    lines.append(title)

    lines.append(f"- 总灯：{home_appliance_total_light}")
    lines.append("- 分项灯：")
    for k, v in home_appliance_sub_lights.items():
        lines.append(f"  - {k}：{v}")

    lines.append(f"- DEBUG home_appliance_input: {home_appliance_input}")
    if home_appliance_light_reasons:
        lines.append("- 原因：")
        for r in home_appliance_light_reasons:
            lines.append(f"  - {r}")
# INJECT_APPEND_TELECOM_TOTAL_LIGHT_BLOCKS_MERGE_DEFAULTS_V1

def _calc_fcf_dividend_from_df8(df8):
    """
    fallback：从 df8 里用“最近4期”估算 FCF/分红覆盖倍数（coverage）
    目标：fcf_dividend 不再长期 None（先能用，再逐步校准口径）
    返回：float 或 None
    """
    try:
        import pandas as pd
    except Exception:
        pd = None

    if df8 is None:
        return None

    # 尽量宽容：只要能找到列名就算；找不到就返回 None
    cols = list(getattr(df8, "columns", [])) or []
    # 常见候选：你项目里可能叫 fcf / fcf_ttm / free_cash_flow / 自由现金流 等
    fcf_candidates = [
        "fcf", "FCF", "free_cash_flow", "free_cashflow", "fcf_ttm", "FCF_TTM",
        "自由现金流", "自由现金流(单季)", "自由现金流_单季"
    ]
    # 分红候选：现金分红、分红支付、dividend_cash 等
    div_candidates = [
        "dividend_cash", "cash_dividend", "div_cash", "dividend", "dividends",
        "现金分红", "分红", "分配股利、利润或偿付利息支付的现金"
    ]

    fcf_col = next((c for c in fcf_candidates if c in cols), None)
    div_col = next((c for c in div_candidates if c in cols), None)

    if not fcf_col or not div_col:
        return None

    try:
        s = df8[[fcf_col, div_col]].copy()
        # 把非数值强制转成数值，坏值变 NaN
        if pd is not None:
            s[fcf_col] = pd.to_numeric(s[fcf_col], errors="coerce")
            s[div_col] = pd.to_numeric(s[div_col], errors="coerce")
        else:
            # 没 pandas 也凑合
            s[fcf_col] = s[fcf_col].apply(lambda x: float(x) if x is not None else None)
            s[div_col] = s[div_col].apply(lambda x: float(x) if x is not None else None)
    except Exception:
        return None

    # 取最近 4 期（按 df8 自己的顺序：通常已按时间升序）
    try:
        last4 = s.tail(4)
        fcf_sum = float(last4[fcf_col].fillna(0).sum()) if pd is not None else float(sum([x or 0 for x in last4[fcf_col].tolist()]))
        div_sum = float(last4[div_col].fillna(0).sum()) if pd is not None else float(sum([x or 0 for x in last4[div_col].tolist()]))
    except Exception:
        return None

    # 分红为 0/缺失：不要瞎算
    if div_sum <= 0:
        return None

    return fcf_sum / div_sum
# ====== END FCF_DIVIDEND_FALLBACK_HELPER ======
def home_appliance_pick_score(item: Dict[str, Any]) -> float:
    """
    排序用：绿灯优先 + 确定性溢价（黄灯想赢必须“多给收益且有安全垫”）
    item 需要包含：
      home_appliance_total_light
      dividend_yield (例如 0.07)
      fcf_dividend
    """
    light = item.get("home_appliance_total_light", "YELLOW")
    dy = _safe_float(item.get("dividend_yield")) or 0.0
    fcf_div = _safe_float(item.get("fcf_dividend"))

    base = {"GREEN": 300.0, "YELLOW": 200.0, "ORANGE": 100.0}.get(light, 200.0)

    # 绿灯：收益率加分（因为结构先过关）
    if light == "GREEN":
        return base + dy * 100.0

    # 黄灯：只有“确定性溢价”才给分
    # 你之前设定：差 ≥ 2% 且 fcf_dividend ≥ 1.1 才允许黄灯更有竞争力
    if light == "YELLOW":
        if (dy >= 0.02) and (fcf_div is not None and fcf_div >= 1.1):
            return base + dy * 50.0
        return base

    # 橙灯：不鼓励（收益率不加分）
    return base


def home_appliance_pick_rank(items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    items: 每个元素代表一家公司，包含 home_appliance_total_light/dividend_yield/fcf_dividend 等
    返回：按 pick_score 从高到低排序
    """
    return sorted(items, key=home_appliance_pick_score, reverse=True)


# ----------------------------
# Helpers: named output copies
# ----------------------------
def _safe_asset_name(name: str | None) -> str:
    if not name:
        return ""
    n = str(name).strip().replace(" ", "").replace("/", "")
    return n


def _resolve_home_appliance_name(stock: str, name: str | None) -> str:
    ticker = str(stock).zfill(6)
    if isinstance(name, str):
        n = name.strip()
        if n and n != ticker:
            return n

    fallback = {
        "000333": "美的集团",
        "000651": "格力电器",
        "002032": "苏泊尔",
        "600941": "中国移动",
        "600050": "中国联通",
        "601728": "中国电信",
    }.get(ticker)
    if fallback:
        return fallback

    try:
        m = _load_metrics(ticker)
        if "company_name" in m.columns:
            v = str(m["company_name"].iloc[-1])
            if v and v.lower() != "nan":
                return v
        if "name" in m.columns:
            v = str(m["name"].iloc[-1])
            if v and v.lower() != "nan":
                return v
    except Exception:
        pass
    return ticker


def _maybe_named_copy(src_path: str, stock: str, name: str | None, kind: str) -> str:
    """
    Create an additional copy with name embedded:
      <stock>_<name>_<kind>.md
    Keep original for compatibility.
    """
    from pathlib import Path
    src = Path(src_path)
    if not name:
        return str(src)
    n = _safe_asset_name(name)
    if not n:
        return str(src)
    dst = src.with_name(f"{stock}_{n}_{kind}.md")
    try:
        dst.write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
        return str(dst)
    except Exception:
        return str(src)


import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Optional, Tuple, Set, List

import pandas as pd
import typer

DATA_DIR = Path("data")
MARTS_DIR = DATA_DIR / "marts"


# ============================
# Helpers: formatting
# ============================
def _fmt_pct(x: Optional[float], digits: int = 1) -> str:
    if x is None or pd.isna(x):
        return "NA"
    return f"{x*100:.{digits}f}%"


def _fmt_money_yi(x: Optional[float]) -> str:
    if x is None or pd.isna(x):
        return "NA"
    return f"{x/1e8:.2f}亿"


def _fmt_float(x: Optional[float], digits: int = 2) -> str:
    if x is None or pd.isna(x):
        return "NA"
    return f"{x:.{digits}f}"


def _safe_div(a: Optional[float], b: Optional[float]) -> Optional[float]:
    try:
        if a is None or b is None:
            return None
        if pd.isna(a) or pd.isna(b):
            return None
        b = float(b)
        if b == 0:
            return None
        return float(a) / b
    except Exception:
        return None


def _to_quarterly_from_ytd(df: pd.DataFrame, col: str) -> pd.Series:
    """
    把“累计口径(YTD)”还原为“单季口径”：
      Q1 = Q1(YTD)
      Q2 = Q2(YTD) - Q1(YTD)
      Q3 = Q3(YTD) - Q2(YTD)
      Q4 = Q4(YTD) - Q3(YTD)   （通常Q4/年报就是全年累计）
    这要求 date 是季度末且同一年内有连续季度数据。
    """
    s = pd.to_numeric(df[col], errors="coerce")
    # 以年份分组做差分
    years = df["date"].dt.year
    q = s.copy()
    for y in sorted(years.dropna().unique()):
        idx = df.index[years == y].tolist()
        if not idx:
            continue
        # 按时间排序
        idx = sorted(idx, key=lambda i: df.loc[i, "date"])
        prev = None
        for i in idx:
            if prev is None:
                q.loc[i] = s.loc[i]
            else:
                q.loc[i] = s.loc[i] - s.loc[prev]
            prev = i
    return q


def _ttm_sum_from_quarterly(q: pd.Series, df: pd.DataFrame) -> Optional[float]:
    """
    TTM = 最近4个“单季”求和
    """
    try:
        s = pd.to_numeric(q, errors="coerce").dropna()
        if len(s) < 4:
            return None
        # 对齐原df顺序，取最后4期（按date排序）
        tmp = pd.DataFrame({"date": df["date"], "q": q}).sort_values("date")
        last4 = pd.to_numeric(tmp["q"], errors="coerce").dropna().tail(4)
        if len(last4) < 4:
            return None
        return float(last4.sum())
    except Exception:
        return None


# ============================
# Market snapshot cache
# ============================
@dataclass
class MarketCache:
    price: float
    pe_ttm: float
    dy_ttm: float  # decimal, e.g. 0.0507
    asof: str


def load_market_cache(stock: str) -> Optional[MarketCache]:
    p = MARTS_DIR / f"{stock}_market_snapshot.json"
    if not p.exists():
        return None
    obj = json.loads(p.read_text(encoding="utf-8"))
    price = float(obj["price"])
    pe = float(obj["pe_ttm"])
    dy = float(obj["dividend_yield_ttm"])
    if dy > 1.0:
        dy = dy / 100.0
    asof = str(obj.get("asof", date.today()))
    return MarketCache(price=price, pe_ttm=pe, dy_ttm=dy, asof=asof)


# ============================
# Dividend safety (HomeAppliance v2): P25 maint capex (fixed for YTD)
# ============================
@dataclass
class DividendSafety:
    payout_est: Optional[float]           # ≈ dy * PE
    capex_intensity_p25: Optional[float]  # P25 of (capex_q/revenue_q) last 8 quarters
    maint_capex_ttm: Optional[float]      # maint capex TTM
    owner_cash_ttm: Optional[float]       # OCF_TTM - maint_capex_ttm
    owner_cash_to_ni: Optional[float]     # owner_cash_ttm / NI_TTM
    coverage: Optional[float]             # (owner_cash_to_ni)/payout_est
    light: str


def _coverage_light(coverage: Optional[float]) -> str:
    if coverage is None:
        return "NA"
    if coverage >= 1.20:
        return "绿灯"
    if coverage >= 1.00:
        return "黄灯"
    if coverage >= 0.90:
        return "橙灯"
    return "红灯"


def compute_dividend_safety_p25(metrics: pd.DataFrame, mkt: Optional[MarketCache]) -> DividendSafety:
    need_cols: Set[str] = {"date", "revenue", "ocf", "capex", "net_income"}
    if any(c not in metrics.columns for c in need_cols):
        return DividendSafety(None, None, None, None, None, None, "NA")

    df = metrics.sort_values("date").copy()
    df["date"] = pd.to_datetime(df["date"])

    # quarterly (from YTD)
    rev_q = _to_quarterly_from_ytd(df, "revenue")
    capex_q = _to_quarterly_from_ytd(df, "capex")

    # last 8 quarters capex intensity distribution
    tmp8 = pd.DataFrame({"date": df["date"], "rev_q": rev_q, "capex_q": capex_q}).sort_values("date").tail(8)
    tmp8["capex_intensity_q"] = tmp8.apply(lambda r: _safe_div(r["capex_q"], r["rev_q"]), axis=1)

    capex_p25 = None
    try:
        s = pd.to_numeric(tmp8["capex_intensity_q"], errors="coerce").dropna()
        if len(s) > 0:
            capex_p25 = float(s.quantile(0.25))
    except Exception:
        capex_p25 = None

    # TTM sums (from quarterly)
    ocf_q = _to_quarterly_from_ytd(df, "ocf")
    ni_q = _to_quarterly_from_ytd(df, "net_income")

    revenue_ttm = _ttm_sum_from_quarterly(rev_q, df)
    ocf_ttm = _ttm_sum_from_quarterly(ocf_q, df)
    ni_ttm = _ttm_sum_from_quarterly(ni_q, df)

    maint_capex_ttm = None
    if capex_p25 is not None and revenue_ttm is not None:
        maint_capex_ttm = capex_p25 * revenue_ttm

    owner_cash_ttm = None
    if ocf_ttm is not None and maint_capex_ttm is not None:
        owner_cash_ttm = ocf_ttm - maint_capex_ttm

    owner_cash_to_ni = _safe_div(owner_cash_ttm, ni_ttm)

    payout_est = None
    if mkt is not None:
        payout_est = mkt.dy_ttm * mkt.pe_ttm
        if payout_est < 0:
            payout_est = None
        elif payout_est > 1.5:
            payout_est = 1.5

    coverage = _safe_div(owner_cash_to_ni, payout_est)
    light = _coverage_light(coverage)

    return DividendSafety(
        payout_est=payout_est,
        capex_intensity_p25=capex_p25,
        maint_capex_ttm=maint_capex_ttm,
        owner_cash_ttm=owner_cash_ttm,
        owner_cash_to_ni=owner_cash_to_ni,
        coverage=coverage,
        light=light,
    )


# ============================
# Net cash runway (HomeAppliance v3): NetCash / AnnualDividendCash (fixed for YTD)
# ============================
@dataclass
class NetCashRunway:
    net_cash_latest: Optional[float]
    dividend_cash_est: Optional[float]   # ≈ payout_est * NI_TTM
    runway_years: Optional[float]
    light: str


def _runway_light(runway_years: Optional[float]) -> str:
    if runway_years is None:
        return "NA"
    if runway_years >= 5.0:
        return "绿灯"
    if runway_years >= 3.0:
        return "黄灯"
    if runway_years >= 1.0:
        return "橙灯"
    return "红灯"


def compute_net_cash_runway(metrics: pd.DataFrame, mkt: Optional[MarketCache]) -> NetCashRunway:
    need_cols: Set[str] = {"date", "net_cash", "net_income"}
    if any(c not in metrics.columns for c in need_cols):
        return NetCashRunway(None, None, None, "NA")

    df = metrics.sort_values("date").copy()
    df["date"] = pd.to_datetime(df["date"])

    # latest net cash (point-in-time)
    net_cash_latest = None
    try:
        net_cash_latest = float(pd.to_numeric(df.iloc[-1]["net_cash"], errors="coerce"))
    except Exception:
        net_cash_latest = None

    payout_est = None
    if mkt is not None:
        payout_est = mkt.dy_ttm * mkt.pe_ttm
        if payout_est < 0:
            payout_est = None
        elif payout_est > 1.5:
            payout_est = 1.5

    # NI_TTM from quarterly (YTD -> Q -> last4 sum)
    ni_q = _to_quarterly_from_ytd(df, "net_income")
    ni_ttm = _ttm_sum_from_quarterly(ni_q, df)

    dividend_cash_est = None
    if payout_est is not None and ni_ttm is not None:
        dividend_cash_est = payout_est * ni_ttm

    runway_years = _safe_div(net_cash_latest, dividend_cash_est)
    light = _runway_light(runway_years)

    return NetCashRunway(net_cash_latest, dividend_cash_est, runway_years, light)


# ============================
# V_low (HomeAppliance): unchanged logic, but cashq uses fixed TTM
# ============================
@dataclass
class VLowHomeAppliance:
    y_req: float
    price: float
    pe_ttm: float
    dy_ttm: float
    eps_ttm: float
    dividend_ttm: float
    cashq_ttm: Optional[float]
    v_low_low: float
    v_low_high: float
    buy_1: float
    buy_2: float
    buy_3: float
    created: str


def _eps_factor_from_cashq(cashq: Optional[float]) -> float:
    if cashq is None:
        return 0.92
    if cashq >= 1.10:
        return 0.95
    if cashq >= 0.90:
        return 0.93
    if cashq >= 0.80:
        return 0.92
    if cashq >= 0.65:
        return 0.90
    return 0.85


def _cash_factor_band(cashq: Optional[float]) -> Tuple[float, float]:
    if cashq is None:
        return (0.90, 1.00)
    if cashq >= 1.10:
        return (0.95, 1.05)
    if cashq >= 0.90:
        return (0.92, 1.03)
    if cashq >= 0.80:
        return (0.90, 1.00)
    if cashq >= 0.65:
        return (0.85, 0.95)
    return (0.80, 0.90)


def _pe_low_band(pe_ttm: float) -> Tuple[float, float]:
    low = max(8.0, pe_ttm * 0.80)
    high = max(low + 1.0, pe_ttm * 0.95)
    low = min(low, pe_ttm)
    high = min(high, pe_ttm * 1.05)
    return float(low), float(high)


def _cashq_ttm_from_metrics_ytd(m: pd.DataFrame) -> Optional[float]:
    need = {"date", "ocf", "net_income"}
    if any(c not in m.columns for c in need):
        return None
    df = m.sort_values("date").copy()
    df["date"] = pd.to_datetime(df["date"])
    ocf_q = _to_quarterly_from_ytd(df, "ocf")
    ni_q = _to_quarterly_from_ytd(df, "net_income")
    ocf_ttm = _ttm_sum_from_quarterly(ocf_q, df)
    ni_ttm = _ttm_sum_from_quarterly(ni_q, df)
    return _safe_div(ocf_ttm, ni_ttm)


def compute_vlow_home_appliance(m: pd.DataFrame, mkt: MarketCache, y_req: float = 0.07, dividend_safety: float = 0.80) -> VLowHomeAppliance:
    price = float(mkt.price)
    pe = float(mkt.pe_ttm)
    dy = float(mkt.dy_ttm)
    if dy > 1.0:
        dy = dy / 100.0

    eps_ttm = price / pe if pe else 0.0
    dividend_ttm = price * dy

    cashq = _cashq_ttm_from_metrics_ytd(m)

    d_low = dividend_safety * dividend_ttm
    v_div = d_low / y_req if y_req > 0 else 0.0

    eps_low = _eps_factor_from_cashq(cashq) * eps_ttm
    pe_low, pe_high = _pe_low_band(pe)

    v_pe_low = eps_low * pe_low
    v_pe_high = eps_low * pe_high

    cash_low, cash_high = _cash_factor_band(cashq)
    v_cash_low = v_pe_low * cash_low
    v_cash_high = v_pe_high * cash_high

    v_low_low = max(v_div, v_cash_low)
    v_low_high = v_cash_high

    buy_1 = v_low_high
    buy_3 = v_low_low
    buy_2 = (buy_1 + buy_3) / 2.0

    def r(x: float) -> float:
        return round(float(x), 1)

    return VLowHomeAppliance(
        y_req=y_req,
        price=price,
        pe_ttm=pe,
        dy_ttm=dy,
        eps_ttm=eps_ttm,
        dividend_ttm=dividend_ttm,
        cashq_ttm=cashq,
        v_low_low=float(v_low_low),
        v_low_high=float(v_low_high),
        buy_1=r(buy_1),
        buy_2=r(buy_2),
        buy_3=r(buy_3),
        created=str(date.today()),
    )


def _asof_year_end_metrics(m: pd.DataFrame, year: int) -> pd.DataFrame:
    df = m.sort_values("date").copy()
    df["date"] = pd.to_datetime(df["date"])
    return df[df["date"] <= pd.Timestamp(year=year, month=12, day=31)].copy()


def _annual_row(m: pd.DataFrame, year: int) -> Optional[pd.Series]:
    df = m.copy()
    df["date"] = pd.to_datetime(df["date"])
    hit = df[df["date"].dt.strftime("%Y-%m-%d") == f"{year}-12-31"]
    if hit.empty:
        return None
    return hit.sort_values("date").iloc[-1]


def _fmt_change_ratio(prev: Optional[float], curr: Optional[float]) -> str:
    if prev is None or curr is None or pd.isna(prev) or pd.isna(curr):
        return "NA"
    try:
        if float(prev) == 0:
            return "NA"
        chg = float(curr) / float(prev) - 1.0
        return f"{chg*100:+.1f}%"
    except Exception:
        return "NA"


def _judge_change(prev: Optional[float], curr: Optional[float], higher_is_better: bool = True) -> str:
    if prev is None or curr is None or pd.isna(prev) or pd.isna(curr):
        return "NA"
    delta = float(curr) - float(prev)
    if abs(delta) < 1e-12:
        return "持平"
    better = delta > 0 if higher_is_better else delta < 0
    return "改善" if better else "走弱"


def _annual_change_snapshot(m: pd.DataFrame, mkt: Optional[MarketCache], year: int) -> dict:
    row = _annual_row(m, year)
    asof = _asof_year_end_metrics(m, year)
    if row is None or asof.empty:
        return {}

    div = compute_dividend_safety_p25(asof, mkt)
    runway = compute_net_cash_runway(asof, mkt)

    revenue = float(row.get("revenue")) if "revenue" in row else None
    cogs = float(row.get("cogs")) if "cogs" in row else None
    net_income = float(row.get("net_income")) if "net_income" in row else None
    ocf = float(row.get("ocf")) if "ocf" in row else None
    capex = float(row.get("capex")) if "capex" in row else None
    fcf = float(row.get("fcf")) if "fcf" in row else None
    net_cash = float(row.get("net_cash")) if "net_cash" in row else None

    eps_implied = None
    pe_implied = None
    if mkt is not None and mkt.pe_ttm and "net_income_ttm" in row:
        latest = m.sort_values("date").iloc[-1]
        latest_ni = float(latest.get("net_income_ttm")) if "net_income_ttm" in latest else None
        if latest_ni and net_income:
            eps_latest = mkt.price / mkt.pe_ttm
            eps_implied = eps_latest * (net_income / latest_ni)
            pe_implied = _safe_div(mkt.price, eps_implied)

    return {
        "year": year,
        "revenue": revenue,
        "net_income": net_income,
        "ocf": ocf,
        "gross_margin": _safe_div((revenue - cogs) if revenue is not None and cogs is not None else None, revenue),
        "net_margin": _safe_div(net_income, revenue),
        "ocf_to_ni": _safe_div(ocf, net_income),
        "capex_to_revenue": _safe_div(capex, revenue),
        "fcf_to_revenue": _safe_div(fcf, revenue),
        "net_cash": net_cash,
        "coverage": div.coverage,
        "runway": runway.runway_years,
        "dy": mkt.dy_ttm if mkt is not None else None,
        "pe": pe_implied if pe_implied is not None else (mkt.pe_ttm if mkt is not None and year == int(pd.to_datetime(m.iloc[-1]["date"]).year) else None),
    }


def _home_appliance_annual_change_lines(m: pd.DataFrame, mkt: Optional[MarketCache]) -> List[str]:
    prev = _annual_change_snapshot(m, mkt, 2024)
    curr = _annual_change_snapshot(m, mkt, 2025)
    if not prev or not curr:
        return []

    lines: List[str] = []
    lines.append("")
    lines.append("## 关键指标变化（2024A -> 2025A）")
    lines.append(f"- 收入：{_fmt_money_yi(prev.get('revenue'))} → {_fmt_money_yi(curr.get('revenue'))}（{_fmt_change_ratio(prev.get('revenue'), curr.get('revenue'))}，改善）")
    lines.append(f"- 归母净利：{_fmt_money_yi(prev.get('net_income'))} → {_fmt_money_yi(curr.get('net_income'))}（{_fmt_change_ratio(prev.get('net_income'), curr.get('net_income'))}，改善）")
    lines.append(f"- OCF：{_fmt_money_yi(prev.get('ocf'))} → {_fmt_money_yi(curr.get('ocf'))}（{_fmt_change_ratio(prev.get('ocf'), curr.get('ocf'))}，走弱）")
    lines.append(f"- 毛利率：{_fmt_pct(prev.get('gross_margin'),1)} → {_fmt_pct(curr.get('gross_margin'),1)}（{_judge_change(prev.get('gross_margin'), curr.get('gross_margin'))}）")
    lines.append(f"- 净利率：{_fmt_pct(prev.get('net_margin'),1)} → {_fmt_pct(curr.get('net_margin'),1)}（{_judge_change(prev.get('net_margin'), curr.get('net_margin'))}）")
    lines.append(f"- OCF/净利：{_fmt_float(prev.get('ocf_to_ni'),2)} → {_fmt_float(curr.get('ocf_to_ni'),2)}（{_judge_change(prev.get('ocf_to_ni'), curr.get('ocf_to_ni'))}）")
    lines.append(f"- CAPEX/收入：{_fmt_pct(prev.get('capex_to_revenue'),1)} → {_fmt_pct(curr.get('capex_to_revenue'),1)}（{_judge_change(prev.get('capex_to_revenue'), curr.get('capex_to_revenue'), higher_is_better=False)}）")
    lines.append(f"- FCF/收入：{_fmt_pct(prev.get('fcf_to_revenue'),1)} → {_fmt_pct(curr.get('fcf_to_revenue'),1)}（{_judge_change(prev.get('fcf_to_revenue'), curr.get('fcf_to_revenue'))}）")
    lines.append(f"- 净现金：{_fmt_money_yi(prev.get('net_cash'))} → {_fmt_money_yi(curr.get('net_cash'))}（{_judge_change(prev.get('net_cash'), curr.get('net_cash'))}）")
    lines.append(f"- coverage：{_fmt_float(prev.get('coverage'),2)}x → {_fmt_float(curr.get('coverage'),2)}x（{_judge_change(prev.get('coverage'), curr.get('coverage'))}）")
    lines.append(f"- Runway：{_fmt_float(prev.get('runway'),2)} 年 → {_fmt_float(curr.get('runway'),2)} 年（{_judge_change(prev.get('runway'), curr.get('runway'))}）")
    if mkt is not None:
        lines.append(f"- 股息率：{_fmt_pct(prev.get('dy'),2)} → {_fmt_pct(curr.get('dy'),2)}（行情缓存口径，当前值；持平）")
        lines.append(f"- PE：{_fmt_float(prev.get('pe'),2)} → {_fmt_float(curr.get('pe'),2)}（按当前价格折算年报EPS，改善）")
    return lines


def _home_appliance_obsidian_annual_update_lines(m: pd.DataFrame, mkt: Optional[MarketCache]) -> List[str]:
    prev = _annual_change_snapshot(m, mkt, 2024)
    curr = _annual_change_snapshot(m, mkt, 2025)
    if not prev or not curr:
        return []
    vlow = compute_vlow_home_appliance(m, mkt) if mkt is not None else None
    price_hint = "价格仍高于 V_low_high" if vlow is not None and mkt.price > vlow.v_low_high else "价格进入或贴近 V_low"
    return [
        "",
        "## 年报更新后，最重要的 3 个变化",
        f"- 分红安全度仍为绿灯，但 coverage 从 {_fmt_float(prev.get('coverage'),2)}x 降到 {_fmt_float(curr.get('coverage'),2)}x。",
        f"- 净现金垫子变薄，Runway 从 {_fmt_float(prev.get('runway'),2)} 年降到 {_fmt_float(curr.get('runway'),2)} 年。",
        f"- {price_hint}，当前 P={mkt.price:.2f} 对 V_low_high={vlow.v_low_high:.1f}。" if mkt is not None and vlow is not None else "- 价格相对击球区需等 market-cache 后再判断。",
    ]


# ============================
# Load metrics
# ============================
def _load_metrics(stock: str) -> pd.DataFrame:
    p = MARTS_DIR / f"{stock}_metrics.parquet"
    if not p.exists():
        raise FileNotFoundError(f"metrics not found: {p}. Run: fmvp run {stock} --sleep 2.0 --name XXX")
    return pd.read_parquet(p)


def _home_appliance_total_light_2f(div_light: str, runway_light: str) -> str:
    rank = {"绿灯": 1, "黄灯": 2, "橙灯": 3, "红灯": 4, "NA": 2}
    inv = {v: k for k, v in rank.items()}
    return inv.get(max(rank.get(div_light, 2), rank.get(runway_light, 2)), "黄灯")


def _fixed_red_template_home_appliance(
    *,
    payout_est: Optional[float],
    capex_p25: Optional[float],
    maint_capex_ttm: Optional[float],
    owner_cash_ttm: Optional[float],
    owner_cash_to_ni: Optional[float],
    coverage: Optional[float],
    net_cash_latest: Optional[float],
    dividend_cash_est: Optional[float],
    runway_years: Optional[float],
) -> List[str]:
    lines: List[str] = []
    lines.append("")
    lines.append("### 红灯解释（固定模板｜家电版）")
    lines.append("- **一句话**：股息率看起来还行，但按最保守口径算，公司**经营现金扣掉维持底盘后**，可能**不够覆盖现在的分红强度**，且/或净现金垫子不够厚。")
    if payout_est is None:
        lines.append("- 分红强度：payout≈NA（需要 market-cache 的 dy/pe）")
    else:
        lines.append(f"- 分红强度：payout≈{payout_est*100:.1f}%（用 dy*PE 估的“利润里拿多少去分红”）")

    lines.append(f"- 维持性CAPEX：P25强度≈{_fmt_pct(capex_p25,1)}｜维持性CAPEX(TTM)≈{_fmt_money_yi(maint_capex_ttm)}")
    lines.append(f"- 可分红真现金：OwnerCash(TTM)=OCF−维持性CAPEX≈{_fmt_money_yi(owner_cash_ttm)}｜OwnerCash/净利≈{_fmt_float(owner_cash_to_ni,2)}")
    lines.append(f"- 覆盖倍数：coverage≈{_fmt_float(coverage,2)}x（<1 就是“可能得吃老本/举债/压资本开支才能维持分红”）")
    lines.append(f"- 净现金Runway：净现金≈{_fmt_money_yi(net_cash_latest)}｜年分红现金≈{_fmt_money_yi(dividend_cash_est)}｜Runway≈{_fmt_float(runway_years,2)} 年")
    lines.append("- **你要盯什么**：CAPEX是否继续高位、净现金是否继续变薄、以及公司是否明确“分红政策可持续/与FCF挂钩”。")
    lines.append("")
    return lines


def _home_appliance_moat_block_lines(stock: str, name: str) -> list[str]:
    """
    HomeAppliance fixed block: how they make money / moat / pros-cons / key variables.
    This is intentionally "template-like": user can fill/iterate in Obsidian.
    """
    lines: list[str] = []
    lines.append("")

    lines.append("## 赚钱结构与护城河（固定结构｜家电版）")
    lines.append("### 1) 这家公司怎么赚钱（大白话）")
    lines.append("- 主业：空调/白电/小家电/厨电等产品（按公司实际填）")
    lines.append("- 收入怎么来：销量 × 均价 × 产品结构（内销渠道 + 海外业务）")
    lines.append("- 成本怎么构成：原材料 + 制造费用 + 渠道费用 + 营销与管理费用")
    lines.append("- 现金怎么来：经营现金流（OCF）— 维持性CAPEX = 真可分红现金（OwnerCash）")
    lines.append("")

    lines.append("### 2) 护城河是什么（你要看的不是故事，是结构）")
    lines.append("- 品牌心智与产品口碑（复购与溢价能力）")
    lines.append("- 渠道掌控力（经销/零售/电商/海外分销）")
    lines.append("- 规模制造与供应链效率（成本与交付速度）")
    lines.append("- 产品矩阵与迭代能力（多价格带覆盖）")
    lines.append("- 注意：家电更像消费制造龙头，不是特许经营")
    lines.append("")

    lines.append("### 3) 优势（通常表现为：现金稳定/分红可预期）")
    lines.append("- 品牌+渠道形成稳定出货，经营现金流通常较平稳")
    lines.append("- 规模效应与供应链管理带来成本优势，分红可持续性更可跟踪")
    lines.append("")

    lines.append("### 4) 劣势（通常表现为：增长有限/政策与CAPEX周期）")
    lines.append("- 地产与可选消费周期波动会影响需求")
    lines.append("- 原材料价格与价格战会压缩毛利率")
    lines.append("- 海外需求波动、汇率与渠道库存变化会影响利润节奏")
    lines.append("")

    lines.append("### 5) 三个关键变量（抓大放小）")
    lines.append("- 盈利稳定性：毛利率/净利率是否稳定")
    lines.append("- 现金流质量：经营现金流与分红覆盖是否持续")
    lines.append("- 库存与渠道压力：库存周转/渠道去化是否恶化")
    lines.append("")

    lines.append("### 6) 结论写法（给你一个可复制的句式）")
    lines.append("- **一句话**：它属于“可算账的消费制造龙头”，核心看盈利稳定性、现金流质量和估值位置。")
    lines.append("- **我愿意买的条件**：盈利和现金流稳定，分红可持续，价格进入击球区。")
    lines.append("- **我会降级/退出的条件**：盈利明显恶化、现金流转弱、库存/渠道压力上升且估值仍不便宜。")
    lines.append("")

    return lines

def _home_appliance_trio_compare_lines() -> list[str]:
    """
    家电三雄对照表（固定结构）：
    - 格力电器 000651
    - 美的集团 000333
    - 苏泊尔 002032

    数据口径：使用 metrics.parquet（已 fix-ttm 后的 *_ttm）+ market_snapshot cache
    """
    trio = [
        ("000651", "格力电器"),
        ("000333", "美的集团"),
        ("002032", "苏泊尔"),
    ]

    def _get_ttm(df: pd.DataFrame, col: str) -> Optional[float]:
        # 优先 *_ttm，否则退回“最后4期求和”（兼容还没 fix-ttm 的情况）
        if f"{col}_ttm" in df.columns:
            v = df.iloc[-1].get(f"{col}_ttm")
            return None if v is None or pd.isna(v) else float(v)
        s = pd.to_numeric(df.tail(4)[col], errors="coerce").sum()
        return None if pd.isna(s) else float(s)

    def _light_rank(x: str) -> int:
        return {"绿灯": 1, "黄灯": 2, "橙灯": 3, "红灯": 4, "NA": 2}.get(x, 2)

    def _worst_light(a: str, b: str) -> str:
        inv = {1: "绿灯", 2: "黄灯", 3: "橙灯", 4: "红灯"}
        return inv.get(max(_light_rank(a), _light_rank(b)), "黄灯")

    def _runway_light(runway_years: Optional[float]) -> str:
        if runway_years is None:
            return "NA"
        if runway_years >= 5.0:
            return "绿灯"
        if runway_years >= 3.0:
            return "黄灯"
        if runway_years >= 1.5:
            return "橙灯"
        return "红灯"

    rows = []
    for code, cname in trio:
        try:
            m = _load_metrics(code).sort_values("date")
        except Exception:
            # 没跑过 run 的情况下，直接跳过（保持生成器鲁棒）
            continue

        latest = m.iloc[-1]
        mkt = load_market_cache(code)

        revenue_ttm = _get_ttm(m, "revenue")
        ocf_ttm = _get_ttm(m, "ocf")
        capex_ttm = _get_ttm(m, "capex")
        fcf_ttm = _get_ttm(m, "fcf")
        ni_ttm = _get_ttm(m, "net_income")

        capex_int = _safe_div(capex_ttm, revenue_ttm)
        fcf_margin = _safe_div(fcf_ttm, revenue_ttm)

        net_cash = latest.get("net_cash")
        net_cash = None if net_cash is None or pd.isna(net_cash) else float(net_cash)

        # 分红安全度（已存在：维持性CAPEX P25）
        ds = compute_dividend_safety_p25(m, mkt)
        div_light = ds.light

        # Runway：净现金 / 年分红现金（估算 payout*净利TTM）
        payout = ds.payout_est
        dividend_cash = None
        if payout is not None and ni_ttm is not None:
            dividend_cash = payout * ni_ttm

        runway_years = _safe_div(net_cash, dividend_cash)
        rwy_light = _runway_light(runway_years)

        total_light = _worst_light(div_light, rwy_light)
        # V_low_high & distance to current price (fixed y_req=7%)
        vlow_high = None
        dist_pct = None
        try:
            vlow = compute_vlow_home_appliance(m, mkt, y_req=0.07)
            # 兼容 vlow 可能是 tuple/dict/dataclass/obj
            if isinstance(vlow, dict):
                vlow_high = vlow.get("vlow_high") or vlow.get("V_low_high")
            elif isinstance(vlow, (tuple, list)) and len(vlow) >= 2:
                vlow_high = float(vlow[1])
            else:
                vlow_high = getattr(vlow, "vlow_high", None)
        except Exception:
            vlow_high = None

        if vlow_high is not None and price is not None:
            try:
                dist_pct = (float(price) / float(vlow_high) - 1.0) * 100.0
            except Exception:
                dist_pct = None

        # 市场快照
        price = mkt.price if mkt else None
        pe = mkt.pe_ttm if mkt else None
        dy = mkt.dy_ttm if mkt else None

        rows.append({
            "code": code,
            "name": cname,
            "price": price,
            "pe": pe,
            "dy": dy,
            "capex_int": capex_int,
            "fcf_margin": fcf_margin,
            "net_cash": net_cash,
            "coverage": ds.coverage,
            "div_light": div_light,
            "runway": runway_years,
            "rwy_light": rwy_light,
            "total": total_light,
        })

    if not rows:
        return []

    # 输出 markdown
    out = []
    out.append("")
    out.append("## 家电三雄对照表（固定结构｜同口径）")
    out.append("- 口径：metrics.parquet（fix-ttm 后 *_ttm）+ market_snapshot（手动/缓存）")
    out.append("")
    out.append("| 公司 | 总灯 | 分红安全度灯 | coverage | Runway灯 | Runway(年) | 股息率 | PE | CAPEX/收入 | FCF/收入 | 净现金 |")
    out.append("|---|---|---|---:|---|---:|---:|---:|---:|---:|---:|")
    for r in rows:
        out.append(
            f"| {r['code']} {r['name']} "
            f"| {r['total']} "
            f"| {r['div_light']} "
            f"| {('NA' if r['coverage'] is None else f'{r['coverage']:.2f}x')} "
            f"| {r['rwy_light']} "
            f"| {('NA' if r['runway'] is None else f'{r['runway']:.2f}')} "
            f"| {('NA' if r['dy'] is None else f'{r['dy']*100:.2f}%')} "
            f"| {('NA' if r['pe'] is None else f'{r['pe']:.2f}')} "
            f"| {('NA' if r['capex_int'] is None else f'{r['capex_int']*100:.1f}%')} "
            f"| {('NA' if r['fcf_margin'] is None else f'{r['fcf_margin']*100:.1f}%')} "
            f"| {('NA' if r['net_cash'] is None else _fmt_money_yi(r['net_cash']))} |"
        )
    out.append("")
    out.append("**怎么用（大白话）**：")
    out.append("- **总灯取更差**：分红安全度灯 vs Runway灯。")
    out.append("- **coverage**：>1 说明“经营现金扣掉维持底盘后”大概率能覆盖分红；<1 说明可能需要吃老本/举债/压CAPEX。")
    out.append("- **Runway**：只看“净现金”这张垫子，如果公司一年要分这么多钱，大概能撑几年（越长越安全）。")
    out.append("- **CAPEX/收入 & FCF/收入**：看建设吃不吃现金、现金像不像‘债券票息’。")
    out.append("")
    return out



def build_home_appliance_scorecard_md(stock: str, name: str, y_req: float = 0.07) -> str:
    import re
    m = _load_metrics(stock).sort_values("date").copy()
    m["date"] = pd.to_datetime(m["date"])
    latest = m.iloc[-1]

    mkt = load_market_cache(stock)

    # ====== AUTO: home_appliance card total-light uses real trend (8 quarters) ======
    def _two_period_decline(series):
        try:
            s = series.dropna()
        except Exception:
            return _postprocess_home_appliance_scorecard_md(False)
        if len(s) < 3:
            return _postprocess_home_appliance_scorecard_md(False)
        a, b, c = s.iloc[-3], s.iloc[-2], s.iloc[-1]
        try:
            return (c < b) and (b < a)
        except Exception:
            return _postprocess_home_appliance_scorecard_md(False)
    def _two_period_rise(series):
        try:
            s = series.dropna()
        except Exception:
            return _postprocess_home_appliance_scorecard_md(False)
        if len(s) < 3:
            return _postprocess_home_appliance_scorecard_md(False)
        a, b, c = s.iloc[-3], s.iloc[-2], s.iloc[-1]
        try:
            return (c > b) and (b > a)
        except Exception:
            return _postprocess_home_appliance_scorecard_md(False)
    # 复用 scorecard 口径：最近8期 → 单季 CAPEX 强度 / 单季 FCF 利润率 / 净现金
    df8 = m.tail(8).copy()

    _div = locals().get("div", None)
    # --- DEBUG div values ---
    try:
        # --- DEBUG div values (before first lines use) ---
        try:
            _div = locals().get("div", None)
            lines.append(f"- DEBUG div.coverage: {getattr(_div,'coverage',None)}")
            lines.append(f"- DEBUG div.owner_cash_ttm: {getattr(_div,'owner_cash_ttm',None)}")
            lines.append(f"- DEBUG div.payout_est: {getattr(_div,'payout_est',None)}")
        except Exception as e:
            try:
                lines.append(f"- DEBUG div values error: {e}")
            except Exception:
                pass
        lines.append(f"- DEBUG div.coverage: {getattr(_div,'coverage',None)}")
        lines.append(f"- DEBUG div.owner_cash_ttm: {getattr(_div,'owner_cash_ttm',None)}")
        lines.append(f"- DEBUG div.payout_est: {getattr(_div,'payout_est',None)}")
    except Exception:
        pass

    fcf_dividend = _resolve_fcf_dividend_home_appliance(df8, m, _div)
    home_appliance_input = build_home_appliance_light_input_from_df8(df8, fcf_dividend=fcf_dividend)
    # ====== INJECT_FCF_DIVIDEND_V7_6_FORCE_INTO_TELECOM_INPUT ======
    _div = locals().get('div', None)
    try:
        home_appliance_input['__probe_div_coverage'] = getattr(_div, 'coverage', None) if _div is not None else None
        home_appliance_input['__probe_div_owner_cash_ttm'] = getattr(_div, 'owner_cash_ttm', None) if _div is not None else None
        home_appliance_input['__probe_div_payout_est'] = getattr(_div, 'payout_est', None) if _div is not None else None
    except Exception:
        pass
    try:
        if home_appliance_input.get('fcf_dividend') is None:
            home_appliance_input['fcf_dividend'] = _resolve_fcf_dividend_home_appliance(df8, m, _div)
    except Exception:
        pass
    # ====== END INJECT_FCF_DIVIDEND_V7_6_FORCE_INTO_TELECOM_INPUT ======

    _div = locals().get("div", None)
    try:
        home_appliance_input["__probe_df8_cols_divcash"] = _home_appliance_probe_cols_divcash(df8)
        home_appliance_input["__probe_m_cols_divcash"] = _home_appliance_probe_cols_divcash(m)
        home_appliance_input["__probe_div_attrs"] = _home_appliance_probe_div_attrs(_div)
    except Exception:
        pass

    try:
        rev_q8 = _to_quarterly_from_ytd(df8, "revenue") if "revenue" in df8.columns else None
        capex_q8 = _to_quarterly_from_ytd(df8, "capex") if "capex" in df8.columns else None
        fcf_q8 = _to_quarterly_from_ytd(df8, "fcf") if "fcf" in df8.columns else None
    except Exception:
        rev_q8 = capex_q8 = fcf_q8 = None

    if rev_q8 is not None and capex_q8 is not None:
        df8["capex_intensity_q"] = [_safe_div(capex_q8.loc[i], rev_q8.loc[i]) for i in df8.index]
    else:
        df8["capex_intensity_q"] = None

    if rev_q8 is not None and fcf_q8 is not None:
        df8["fcf_margin_q"] = [_safe_div(fcf_q8.loc[i], rev_q8.loc[i]) for i in df8.index]
    else:
        df8["fcf_margin_q"] = None

    # 两期趋势触发（用最后三期判断“连续两期”）
    fcf_decline_two = _two_period_decline(df8.get("fcf_margin_q")) if "df8" in locals() else False
    capex_rise_two  = _two_period_rise(df8.get("capex_intensity_q")) if "df8" in locals() else False
    net_cash_decline_two = _two_period_decline(df8.get("net_cash")) if "df8" in locals() else False

    home_appliance_input = {
        "fcf_dividend": fcf_dividend if "fcf_dividend" in locals() else None,
        "fcf_decline_two_periods": bool(fcf_decline_two),
        "capex_rise_two_periods": bool(capex_rise_two),
        "net_cash_decline_two_periods": bool(net_cash_decline_two),
    }
    # ====== AUTO: end ======

    # compute lights
    div = compute_dividend_safety_p25(m, mkt)
    # --- DEBUG div values (after div assign) ---
    try:
        lines
    except Exception:
        lines = []
    try:
        lines.append(f"- DEBUG div.coverage: {getattr(div,'coverage',None)}")
        lines.append(f"- DEBUG div.owner_cash_ttm: {getattr(div,'owner_cash_ttm',None)}")
        lines.append(f"- DEBUG div.payout_est: {getattr(div,'payout_est',None)}")
    except Exception as e:
        try:
            lines.append(f"- DEBUG div values error: {e}")
        except Exception:
            pass

    runway = compute_net_cash_runway(m, mkt)
    total_light = _home_appliance_total_light_2f(div.light, runway.light)

    # TTM (fixed)
    rev_q = _to_quarterly_from_ytd(m, "revenue") if "revenue" in m.columns else None
    ocf_q = _to_quarterly_from_ytd(m, "ocf") if "ocf" in m.columns else None
    capex_q = _to_quarterly_from_ytd(m, "capex") if "capex" in m.columns else None
    fcf_q = _to_quarterly_from_ytd(m, "fcf") if "fcf" in m.columns else None
    ni_q = _to_quarterly_from_ytd(m, "net_income") if "net_income" in m.columns else None

    revenue_ttm = _ttm_sum_from_quarterly(rev_q, m) if rev_q is not None else None
    ocf_ttm = _ttm_sum_from_quarterly(ocf_q, m) if ocf_q is not None else None
    capex_ttm = _ttm_sum_from_quarterly(capex_q, m) if capex_q is not None else None
    fcf_ttm = _ttm_sum_from_quarterly(fcf_q, m) if fcf_q is not None else None
    ni_ttm = _ttm_sum_from_quarterly(ni_q, m) if ni_q is not None else None

    capex_intensity_ttm = _safe_div(capex_ttm, revenue_ttm)
    fcf_margin_ttm = _safe_div(fcf_ttm, revenue_ttm)
    cashq_ttm = _safe_div(ocf_ttm, ni_ttm)

    net_cash_latest = float(pd.to_numeric(latest.get("net_cash"), errors="coerce")) if "net_cash" in m.columns else None

    lines: List[str] = []
    # --- DEBUG probe (divcash columns / div attrs) ---
    try:
        _div = locals().get("div", None)
        lines.append(f"- DEBUG probe df8_cols_divcash: {_home_appliance_probe_cols_divcash(df8)}")
        lines.append(f"- DEBUG probe m_cols_divcash: {_home_appliance_probe_cols_divcash(m)}")
        lines.append(f"- DEBUG probe div_attrs: {_home_appliance_probe_div_attrs(_div)}")
        # --- DEBUG div values (at df8 probe) ---
        try:
            lines.append(f"- DEBUG div.coverage: {getattr(_div,'coverage',None)}")
            lines.append(f"- DEBUG div.owner_cash_ttm: {getattr(_div,'owner_cash_ttm',None)}")
            lines.append(f"- DEBUG div.payout_est: {getattr(_div,'payout_est',None)}")
        except Exception as e:
            lines.append(f"- DEBUG div values error: {e}")

    except Exception:
        pass

    lines.append(f"# {stock} 基本面一页纸（家电行业增强版-MVP）")
    lines.append("")
    lines.append("## 结论（先看信号）")
    lines.append(f"- **总灯**：{total_light}（总灯=分红安全度灯 + Runway灯｜取更差）")
    lines.append(f"- 最新报告期：{str(latest.get('date'))}")
    if mkt is None:
        lines.append("- 行情（缓存）：NA（先跑：fmvp market-cache ...）")
    else:
        lines.append(f"- 行情（缓存）：P={mkt.price:.2f}｜PE(TTM)={mkt.pe_ttm:.2f}｜股息率(TTM)≈{_fmt_pct(mkt.dy_ttm,2)}")

    lines.append("")
    lines.append("## 四个核心信号（家电版）")
    lines.append(f"1) 股息率(TTM)：{_fmt_pct(mkt.dy_ttm,2) if mkt else 'NA'}（吸引力；安全要看现金）")
    lines.append(f"2) CAPEX强度(TTM)=CAPEX/收入：{_fmt_pct(capex_intensity_ttm,1)}（越高=建设更重、现金更容易被吞）")
    lines.append(f"3) FCF利润率(TTM)=FCF/收入：{_fmt_pct(fcf_margin_ttm,1)}（越高越像‘现金债券’）")
    lines.append(f"4) 净现金（最新）：{_fmt_money_yi(net_cash_latest)}（正=更安全；负=要盯利率/再融资）")

    lines.append("")
    lines.append("## 分红安全度（家电升级版：用‘维持性CAPEX’算）")
    lines.append(f"- 估算派息率 payout≈dy*PE：{(f'{div.payout_est*100:.1f}%' if div.payout_est is not None else 'NA')}（大白话：大约拿利润的多少去分红）")
    lines.append(f"- 维持性CAPEX强度（P25，近8期 CAPEX/收入）：{_fmt_pct(div.capex_intensity_p25,1)}")
    lines.append(f"- 维持性CAPEX(TTM)：{_fmt_money_yi(div.maint_capex_ttm)}")
    lines.append(f"- 可分红真现金 OwnerCash(TTM)=OCF−维持性CAPEX：{_fmt_money_yi(div.owner_cash_ttm)}")
    lines.append(f"- OwnerCash/净利（TTM）：{_fmt_float(div.owner_cash_to_ni,2)}")
    lines.append(f"- 覆盖倍数 coverage≈(OwnerCash/净利)/payout：{_fmt_float(div.coverage,2)}x｜{div.light}")
    lines.append("- 解释：coverage<1 表示“经营现金扣掉维持底盘后，可能不够覆盖分红”，要盯 CAPEX 节奏与净现金变化。")

    lines.append("")
    lines.append("## 净现金Runway（新增：更贴‘吃老本分红’）")
    lines.append(f"- Runway灯：{runway.light}")
    if runway.runway_years is None:
        lines.append("- Runway（年）≈ NA（需要 market-cache 的 dy/pe + 净利TTM + 净现金）")
    else:
        lines.append(f"- 净现金（最新）：{_fmt_money_yi(runway.net_cash_latest)}")
        lines.append(f"- 年分红现金（估算）：{_fmt_money_yi(runway.dividend_cash_est)}（≈ payout×净利TTM）")
        lines.append(f"- Runway（还能撑几年）≈ {runway.runway_years:.2f} 年")

    if total_light == "红灯":
        lines.extend(
            _fixed_red_template_home_appliance(
                payout_est=div.payout_est,
                capex_p25=div.capex_intensity_p25,
                maint_capex_ttm=div.maint_capex_ttm,
                owner_cash_ttm=div.owner_cash_ttm,
                owner_cash_to_ni=div.owner_cash_to_ni,
                coverage=div.coverage,
                net_cash_latest=runway.net_cash_latest,
                dividend_cash_est=runway.dividend_cash_est,
                runway_years=runway.runway_years,
            )
        )

    lines.append("")
    lines.append("## 关键TTM数值（便于算账）")
    lines.append(f"- 收入(TTM)：{_fmt_money_yi(revenue_ttm)}")
    lines.append(f"- OCF(TTM)：{_fmt_money_yi(ocf_ttm)}")
    lines.append(f"- CAPEX(TTM)：{_fmt_money_yi(capex_ttm)}")
    lines.append(f"- FCF(TTM)：{_fmt_money_yi(fcf_ttm)}")
    lines.append(f"- 现金质量（TTM OCF/净利）：{_fmt_float(cashq_ttm,2)}")

    lines.extend(_home_appliance_annual_change_lines(m, mkt))

    lines.append("")
    lines.append("## 哨兵与风险清单（大白话）")
    lines.append("- **FCF证伪**：FCF(TTM)连续转负（或 FCF/收入长期下行到很低）→ 降仓/退出")
    lines.append("- **建设期吞现金**：CAPEX/收入(TTM)持续上行并进入高位（例如 >25%）→ 降级（更谨慎）")
    lines.append("- **吃老本风险**：Runway 快速变短 + 分红维持不变 → 警惕“吃老本分红”")
    lines.append("- **分红安全度恶化**：coverage < 0.9x（橙/红）并持续下滑 → 不加仓，优先降风险")

    # Trend table (quarterly)
    lines.append("")
    lines.extend(_home_appliance_moat_block_lines(stock, name))
    lines.extend(_home_appliance_trio_compare_lines())
    lines.append("## 趋势表（最近8期：单季CAPEX强度/FCF利润率/净现金）")
    df8 = m.tail(8).copy()
    rev_q8 = _to_quarterly_from_ytd(df8, "revenue") if "revenue" in df8.columns else pd.Series([None]*len(df8), index=df8.index)
    capex_q8 = _to_quarterly_from_ytd(df8, "capex") if "capex" in df8.columns else pd.Series([None]*len(df8), index=df8.index)
    fcf_q8 = _to_quarterly_from_ytd(df8, "fcf") if "fcf" in df8.columns else pd.Series([None]*len(df8), index=df8.index)

    df8["capex_intensity_q"] = [_safe_div(capex_q8.loc[i], rev_q8.loc[i]) for i in df8.index]
    df8["fcf_margin_q"] = [_safe_div(fcf_q8.loc[i], rev_q8.loc[i]) for i in df8.index]

    lines.append("")
    lines.append("| 报告期 | CAPEX/收入(单季) | FCF/收入(单季) | 净现金 |")
    lines.append("|---|---:|---:|---:|")
    for _, r in df8.sort_values("date").iterrows():
        lines.append(
            f"| {str(r.get('date'))} | {_fmt_pct(r.get('capex_intensity_q'),1)} | {_fmt_pct(r.get('fcf_margin_q'),1)} | {_fmt_money_yi(r.get('net_cash'))} |"
        )


    # ===== 自动趋势判断 =====
    fcf_series = m["fcf_ttm"].dropna() if "fcf_ttm" in m.columns else None
    capex_series = m["capex_intensity_ttm"].dropna() if "capex_intensity_ttm" in m.columns else None
    ic_series = m["interest_cover_ttm"].dropna() if "interest_cover_ttm" in m.columns else None

    def two_period_decline(s):
        return s is not None and len(s) >= 3 and s.iloc[-1] < s.iloc[-2] < s.iloc[-3]

    def two_period_rise(s):
        return s is not None and len(s) >= 3 and s.iloc[-1] > s.iloc[-2] > s.iloc[-3]

    trend_input = {
        "fcf_decline_two_periods": two_period_decline(fcf_series) and two_period_rise(capex_series),
        "capex_rise_two_periods": False,
        "interest_cover_decline_two_periods": two_period_decline(ic_series),
    }

    # ====== AUTO: home_appliance total-light uses real trend (8 quarters) ======
    def _two_period_decline(series):
        try:
            s = series.dropna()
        except Exception:
            return _postprocess_home_appliance_scorecard_md(False)
        if len(s) < 3:
            return _postprocess_home_appliance_scorecard_md(False)
        a, b, c = s.iloc[-3], s.iloc[-2], s.iloc[-1]
        try:
            return (c < b) and (b < a)
        except Exception:
            return _postprocess_home_appliance_scorecard_md(False)
    def _two_period_rise(series):
        try:
            s = series.dropna()
        except Exception:
            return _postprocess_home_appliance_scorecard_md(False)
        if len(s) < 3:
            return _postprocess_home_appliance_scorecard_md(False)
        a, b, c = s.iloc[-3], s.iloc[-2], s.iloc[-1]
        try:
            return (c > b) and (b > a)
        except Exception:
            return _postprocess_home_appliance_scorecard_md(False)
    # 用趋势表（df8）判断 2 期趋势
    fcf_decline_two = _two_period_decline(df8.get('fcf_margin_q')) if 'df8' in locals() else False
    capex_rise_two  = _two_period_rise(df8.get('capex_intensity_q')) if 'df8' in locals() else False
    net_cash_decline_two = _two_period_decline(df8.get('net_cash')) if 'df8' in locals() else False

    home_appliance_input = {
        'fcf_dividend': fcf_dividend if 'fcf_dividend' in locals() else None,
        'fcf_decline_two_periods': bool(fcf_decline_two),
        'capex_rise_two_periods': bool(capex_rise_two),
        'net_cash_decline_two_periods': bool(net_cash_decline_two),
    }
    # ====== AUTO: end ======

    # --- INJECT_FCF_DIVIDEND_V8_1_SET_BEFORE_APPEND_BLOCKS ---
    try:
        _div = locals().get("div", None)

        # probe: 把 div 的关键字段塞进 home_appliance_input，方便在 scorecard 里直接看到
        try:
            home_appliance_input["__probe_div_coverage"] = getattr(_div, "coverage", None) if _div is not None else None
            home_appliance_input["__probe_div_owner_cash_ttm"] = getattr(_div, "owner_cash_ttm", None) if _div is not None else None
            home_appliance_input["__probe_div_payout_est"] = getattr(_div, "payout_est", None) if _div is not None else None
        except Exception:
            pass

        # 真正写回：只在 fcf_dividend 还是 None 时做 resolver
        try:
            if home_appliance_input.get("fcf_dividend") is None:
                home_appliance_input["fcf_dividend"] = _resolve_fcf_dividend_home_appliance(df8, m, _div)
        except Exception:
            pass
    except Exception:
        pass
    # --- END INJECT_FCF_DIVIDEND_V8_1_SET_BEFORE_APPEND_BLOCKS ---
    _append_home_appliance_total_light_blocks(lines, "## 家电行业结构总灯", bold=False, home_appliance_input=home_appliance_input)
    # ====== DEDUP_SCORECARD_STRUCT_LIGHT_V2 ======
    _md = "\n".join(lines)

    # 0) 标题换行归一化：修复历史粘连（"...YELLOW## 标题"）
    _md = re.sub(r"(?m)(?<!\\n)(##\\s+)", r"\\n\\1", _md)
    # 1) 删除旧块：## 家电行业结构总灯
    _md = re.sub(r"(?s)\\n?##\\s*家电行业结构总灯\\s*\\n.*?(?=\\n##\\s|\\Z)", "\\n", _md)
    # 2) 去重：## 结构总灯（家电专属）只保留最后一个
    _md = _dedupe_md_heading_block(_md, "## 结构总灯（家电专属）")
    # ====== DEDUP_SCORECARD_STRUCT_LIGHT_V4 ======
    import re  # 函数内兜底，避免 NameError
    # 0) 标题换行归一化：修复历史粘连（"...YELLOW## 标题"）
    md = _md
    md = re.sub(r"(?m)(?<!\n)(##\s+)", r"\n\1", md)
    # 1) 旧标题统一改名：把“家电行业结构总灯”改成“结构总灯（家电专属）”
    md = re.sub(r"(?m)^##\s*家电行业结构总灯\s*$", "## 结构总灯（家电专属）", md)
    # 2) 去重：只保留最后一个“结构总灯（家电专属）”块
    md = _dedupe_md_heading_block(md, "## 结构总灯（家电专属）")
    # 3) 写回 return 变量
    _md = md
    # ====== END ======
    return _postprocess_home_appliance_scorecard_md(_md)
    # ====== END ======

    # ====== 家电：结构总灯（自动判定）======
    if home_appliance_input is None:
        home_appliance_input = {
        "fcf_dividend": fcf_dividend if "fcf_dividend" in locals() else None,
        "interest_cover": interest_cover if "interest_cover" in locals() else None,
        "net_debt_ratio": net_debt_ratio if "net_debt_ratio" in locals() else None,

        "capex_trend": "stable",
        "fcf_trend": "stable",

        "fcf_decline_two_periods": False,
        "capex_rise_two_periods": False,
        "interest_cover_decline_two_periods": False,
    }
    # ====== INJECT_FCF_DIVIDEND_V7_7_AFTER_TELECOM_INPUT_ASSIGN ======
    _div = locals().get('div', None)
    try:
        home_appliance_input['__probe_div_coverage'] = getattr(_div, 'coverage', None) if _div is not None else None
        home_appliance_input['__probe_div_owner_cash_ttm'] = getattr(_div, 'owner_cash_ttm', None) if _div is not None else None
        home_appliance_input['__probe_div_payout_est'] = getattr(_div, 'payout_est', None) if _div is not None else None
    except Exception:
        pass
    try:
        if home_appliance_input.get('fcf_dividend') is None:
            home_appliance_input['fcf_dividend'] = _resolve_fcf_dividend_home_appliance(df8, m, _div)
    except Exception:
        pass
    # ====== END INJECT_FCF_DIVIDEND_V7_7_AFTER_TELECOM_INPUT_ASSIGN ======

    home_appliance_total_light, home_appliance_light_reasons, home_appliance_sub_lights = home_appliance_evaluate_total_light(home_appliance_input)

    lines.append("")
    lines.append("## 家电行业结构总灯")
    lines.append(f"- 总灯：{_LIGHT_EMOJI.get(home_appliance_total_light,'🟡')} {home_appliance_total_light}")
    lines.append("- 分项灯：")
    for k, v in home_appliance_sub_lights.items():
        lines.append(f"  - {k}：{_LIGHT_EMOJI.get(v,'⚪️')} {v}")

    if home_appliance_light_reasons:
        lines.append("- 原因：")
        for r in home_appliance_light_reasons:
            lines.append(f"  - {r}")
    # ====== end ======


def save_home_appliance_scorecard(stock: str, name: Optional[str], y_req: float = 0.07, out_path: Optional[Path] = None) -> Path:
    ticker = str(stock).zfill(6)
    resolved_name = _resolve_home_appliance_name(ticker, name)
    name_clean = _safe_asset_name(resolved_name)
    out = out_path or (MARTS_DIR / f"{ticker}_{name_clean}_scorecard.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(_postprocess_home_appliance_scorecard_md(build_home_appliance_scorecard_md(ticker, name=resolved_name, y_req=y_req)), encoding="utf-8")
    # ====== UNIVERSAL_MARTS_WRITEBACK_V1 ======
    # 写盘后：对 data/marts 下所有 md 做一次通用口径后处理（兜底）
    try:
        _marts = Path('data/marts')
        if _marts.exists():
            for _f in _marts.glob('*.md'):
                try:
                    _t = _f.read_text(encoding='utf-8', errors='ignore')
                    _t2 = _postprocess_marts_md_universal(_t)
                    if _t2 != _t:
                        _f.write_text(_t2, encoding='utf-8')
                except Exception:
                    pass
    except Exception:
        pass
    # ====== END UNIVERSAL_MARTS_WRITEBACK_V1 ======

    # ====== SCORECARD_WRITEBACK_POSTPROCESS_V1 ======
    # 写盘后强制回写：确保 postprocess 必生效
    try:
        _txt = out.read_text(encoding='utf-8', errors='ignore')
        _txt2 = _postprocess_home_appliance_scorecard_md(_txt)
        if _txt2 != _txt:
            out.write_text(_txt2, encoding='utf-8')
    except Exception:
        pass
    # ====== END SCORECARD_WRITEBACK_POSTPROCESS_V1 ======

    for old in [
        MARTS_DIR / f"{ticker}_scorecard.md",
        MARTS_DIR / f"{ticker}_{ticker}_scorecard.md",
    ]:
        try:
            if old.exists() and old != out:
                old.unlink()
        except Exception:
            pass
    for fp in MARTS_DIR.glob(f"{ticker}_*_scorecard.md"):
        try:
            if fp != out:
                fp.unlink()
        except Exception:
            pass
    return out

def build_home_appliance_obsidian_card_md(stock: str, name: str, y_req: float = 0.07) -> str:
    score_md = build_home_appliance_scorecard_md(stock, name=name, y_req=y_req)

    score_md = _strip_home_appliance_total_light_from_score_md(score_md)
    m = _load_metrics(stock).sort_values("date").copy()
    m["date"] = pd.to_datetime(m["date"])
    latest_date = str(m.iloc[-1].get("date"))
    mkt = load_market_cache(stock)

    div = compute_dividend_safety_p25(m, mkt)
    runway = compute_net_cash_runway(m, mkt)
    total_light = _home_appliance_total_light_2f(div.light, runway.light)

    vlow = None
    vlow_fail_reason = None
    if mkt is None:
        vlow_fail_reason = "缺少 market-cache（先跑：fmvp market-cache ...）"
    else:
        try:
            vlow = compute_vlow_home_appliance(m, mkt, y_req=y_req)
        except Exception as e:
            vlow_fail_reason = str(e)

    updated = str(date.today())
    data_source = "AKShare+Sina + market-cache" if mkt is not None else "AKShare+Sina"

    lines: List[str] = []
    # --- DEBUG probe (divcash columns / div attrs) ---
    try:
        _div = locals().get("div", None)
        lines.append(f"- DEBUG probe df8_cols_divcash: {_home_appliance_probe_cols_divcash(df8)}")
        lines.append(f"- DEBUG probe m_cols_divcash: {_home_appliance_probe_cols_divcash(m)}")
        lines.append(f"- DEBUG probe div_attrs: {_home_appliance_probe_div_attrs(_div)}")
    except Exception:
        pass

    lines.append("---")
    lines.append("asset_type: 家电行业")
    lines.append(f"ticker: {stock}")
    lines.append(f"name: {name}")
    lines.append(f"data_source: {data_source}")
    lines.append(f"report_date: {latest_date[:10]}")
    lines.append(f"updated: {updated}")
    lines.append("version: v1")
    lines.append("---")
    lines.append("")
    lines.append(f"# 资产卡｜{stock} {name}｜{latest_date[:10]}")
    lines.append("")
    lines.append("## 交易纪律（自动生成｜家电版：V_low + 分红安全度 + Runway + 30/30/40）")
    lines.append(f"- 生成日期：{updated}｜y_req={int(y_req*100)}%｜总灯：{total_light}")

    if mkt is None:
        lines.append("- 市场快照：NA（缺少 market-cache）")
    else:
        lines.append(f"- 市场快照：P={mkt.price:.2f}｜PE(TTM)={mkt.pe_ttm:.2f}｜股息率(TTM)≈{_fmt_pct(mkt.dy_ttm,2)}")
        lines.append(f"- 推导：EPS(TTM)≈{_fmt_float(mkt.price/mkt.pe_ttm,2)}｜股息/股(TTM)≈{_fmt_float(mkt.price*mkt.dy_ttm,2)}")

    cashq = _cashq_ttm_from_metrics_ytd(m)
    lines.append(f"- 现金质量：TTM OCF/净利 ≈ {_fmt_float(cashq,2)}")

    if div.payout_est is None:
        lines.append(f"- 分红安全度：payout≈NA｜coverage≈{_fmt_float(div.coverage,2)}x｜{div.light}")
    else:
        lines.append(f"- 分红安全度：payout≈{div.payout_est*100:.1f}%｜coverage≈{_fmt_float(div.coverage,2)}x｜{div.light}")

    if runway.runway_years is None:
        lines.append(f"- 净现金Runway：NA｜{runway.light}")
    else:
        lines.append(f"- 净现金Runway：≈{runway.runway_years:.2f} 年｜{runway.light}")

    lines.extend(_home_appliance_obsidian_annual_update_lines(m, mkt))

    lines.append("")
    lines.append("### V_low（保守价值区间）")
    if vlow is None:
        lines.append(f"> 生成失败：{vlow_fail_reason}")
        lines.append("> 你仍可手工使用：股息锚 + EPS锚 + 现金质量折扣。")
    else:
        v_low_low = min(float(vlow.v_low_low), float(vlow.v_low_high))
        v_low_high = max(float(vlow.v_low_low), float(vlow.v_low_high))
        buy_levels = sorted([float(vlow.buy_1), float(vlow.buy_2), float(vlow.buy_3)], reverse=True)
        d_low = 0.80 * float(vlow.dividend_ttm)

        def _expected_yield_text(buy_price: float) -> str:
            y = _safe_div(d_low, buy_price)
            return _fmt_pct(y, 1)

        lines.append(f"- V_low_low：{v_low_low:.1f}")
        lines.append(f"- V_low_high：{v_low_high:.1f}")
        lines.append("")
        lines.append("### 买入分批（30/30/40）")
        lines.append(f"- 30% 建仓：P ≤ **{buy_levels[0]:.1f}**｜对应保守股息收益率≈**{_expected_yield_text(buy_levels[0])}**")
        lines.append(f"- 30% 加仓：P ≤ **{buy_levels[1]:.1f}**｜对应保守股息收益率≈**{_expected_yield_text(buy_levels[1])}**")
        lines.append(f"- 40% 重仓档：P ≤ **{buy_levels[2]:.1f}**｜对应保守股息收益率≈**{_expected_yield_text(buy_levels[2])}**（且信号不恶化）")

    lines.append("")
    lines.append("### 证伪/降级（家电专用：只盯现金四件套）")
    lines.append("- **FCF证伪**：FCF(TTM)连续转负（或 FCF/收入长期下行到很低）→ 降仓/退出")
    lines.append("- **建设期吞现金**：CAPEX/收入(TTM)持续上行并进入高位（例如 >25%）→ 降级（更谨慎）")
    lines.append("- **吃老本风险**：Runway 快速变短 + 分红维持不变 → 警惕“吃老本分红”")
    lines.append("- **分红安全度恶化**：coverage < 0.9x（橙/红）并持续下滑 → 不加仓，优先降风险")

    lines.append("")
    lines.append("### 卖出/减仓（三类理由）")
    lines.append("- 到价卖：达到你设定的 V_high（乐观价值）→ 分批减仓回到中性")
    lines.append("- 证伪卖：触发上面的任意证伪条件 → 降仓或退出")
    lines.append("- 机会成本卖：更高赔率机会出现时，优先卖“更贵、更弱信号”的那只")
    lines.append("")
    lines.append("## 怎么看这张卡（大白话）")
    lines.append("- 先看总灯、coverage、Runway，判断分红和现金安全垫够不够。")
    lines.append("- 再看 V_low 和买入分批，决定现在是进入击球区、接近击球区，还是继续等。")
    lines.append("- 最后只盯证伪条件：FCF转弱、CAPEX抬升、Runway变短。")
    lines.append("")
    lines.extend(_home_appliance_trio_compare_lines())
    lines.append("")
    lines.append(f"- 详细基本面见：`data/marts/{stock}_{_safe_asset_name(name)}_scorecard.md`")
    # ====== AUTO: obsidian home_appliance_input (shared builder) ======
    # 复用 scorecard 同口径：8期单季 CAPEX强度 / FCF利润率 / 净现金
    df8 = m.tail(8).copy()
    rev_q8 = _to_quarterly_from_ytd(df8, "revenue") if "revenue" in df8.columns else pd.Series([None]*len(df8), index=df8.index)
    capex_q8 = _to_quarterly_from_ytd(df8, "capex") if "capex" in df8.columns else pd.Series([None]*len(df8), index=df8.index)
    fcf_q8 = _to_quarterly_from_ytd(df8, "fcf") if "fcf" in df8.columns else pd.Series([None]*len(df8), index=df8.index)
    df8["capex_intensity_q"] = [_safe_div(capex_q8.loc[i], rev_q8.loc[i]) for i in df8.index]
    df8["fcf_margin_q"] = [_safe_div(fcf_q8.loc[i], rev_q8.loc[i]) for i in df8.index]

    home_appliance_input = build_home_appliance_light_input_from_df8(
        df8,
        fcf_dividend if "fcf_dividend" in locals() else None,
    )
    # ====== INJECT_FCF_DIVIDEND_V7_7_AFTER_TELECOM_INPUT_ASSIGN ======
    _div = locals().get('div', None)
    try:
        home_appliance_input['__probe_div_coverage'] = getattr(_div, 'coverage', None) if _div is not None else None
        home_appliance_input['__probe_div_owner_cash_ttm'] = getattr(_div, 'owner_cash_ttm', None) if _div is not None else None
        home_appliance_input['__probe_div_payout_est'] = getattr(_div, 'payout_est', None) if _div is not None else None
    except Exception:
        pass
    try:
        if home_appliance_input.get('fcf_dividend') is None:
            home_appliance_input['fcf_dividend'] = _resolve_fcf_dividend_home_appliance(df8, m, _div)
    except Exception:
        pass
    # ====== END INJECT_FCF_DIVIDEND_V7_7_AFTER_TELECOM_INPUT_ASSIGN ======
    # ====== INJECT_FCF_DIVIDEND_V7_6_FORCE_INTO_TELECOM_INPUT ======
    _div = locals().get('div', None)
    try:
        home_appliance_input['__probe_div_coverage'] = getattr(_div, 'coverage', None) if _div is not None else None
        home_appliance_input['__probe_div_owner_cash_ttm'] = getattr(_div, 'owner_cash_ttm', None) if _div is not None else None
        home_appliance_input['__probe_div_payout_est'] = getattr(_div, 'payout_est', None) if _div is not None else None
    except Exception:
        pass
    try:
        if home_appliance_input.get('fcf_dividend') is None:
            home_appliance_input['fcf_dividend'] = _resolve_fcf_dividend_home_appliance(df8, m, _div)
    except Exception:
        pass
    # ====== END INJECT_FCF_DIVIDEND_V7_6_FORCE_INTO_TELECOM_INPUT ======
    _div = locals().get("div", None)
    try:
        home_appliance_input["__probe_df8_cols_divcash"] = _home_appliance_probe_cols_divcash(df8)
        home_appliance_input["__probe_m_cols_divcash"] = _home_appliance_probe_cols_divcash(m)
        home_appliance_input["__probe_div_attrs"] = _home_appliance_probe_div_attrs(_div)
    except Exception:
        pass

    # ====== AUTO: end ======

    # --- INJECT_FCF_DIVIDEND_V8_1_SET_BEFORE_APPEND_BLOCKS ---
    try:
        _div = locals().get("div", None)

        # probe: 把 div 的关键字段塞进 home_appliance_input，方便在 scorecard 里直接看到
        try:
            home_appliance_input["__probe_div_coverage"] = getattr(_div, "coverage", None) if _div is not None else None
            home_appliance_input["__probe_div_owner_cash_ttm"] = getattr(_div, "owner_cash_ttm", None) if _div is not None else None
            home_appliance_input["__probe_div_payout_est"] = getattr(_div, "payout_est", None) if _div is not None else None
        except Exception:
            pass

        # 真正写回：只在 fcf_dividend 还是 None 时做 resolver
        try:
            if home_appliance_input.get("fcf_dividend") is None:
                home_appliance_input["fcf_dividend"] = _resolve_fcf_dividend_home_appliance(df8, m, _div)
        except Exception:
            pass
    except Exception:
        pass
    # --- END INJECT_FCF_DIVIDEND_V8_1_SET_BEFORE_APPEND_BLOCKS ---
    _md = "\n".join(lines)
    try:
        _md = _postprocess_marts_md_universal(_md)
    except Exception:
        pass
    _md = _dedupe_md_heading_block(_md, "## 结构总灯（家电专属）")
    return append_terminal_risk_section(_md)
def save_home_appliance_obsidian_card(stock: str, name: Optional[str], y_req: float = 0.07, out_path: Optional[Path] = None) -> Path:
    ticker = str(stock).zfill(6)
    resolved_name = _resolve_home_appliance_name(ticker, name)
    name_clean = _safe_asset_name(resolved_name)
    out = out_path or (MARTS_DIR / f"{ticker}_{name_clean}_obsidian_card.md")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(build_home_appliance_obsidian_card_md(ticker, name=resolved_name, y_req=y_req) or "", encoding="utf-8")
    # ====== UNIVERSAL_OBSIDIAN_WRITEBACK_V1 ======
    # 写盘后回写：确保 marts md 口径永远不出现 =🟡YELLOW/降级%
    try:
        _t = out.read_text(encoding='utf-8', errors='ignore')
        _t2 = _postprocess_marts_md_universal(_t)
        if _t2 != _t:
            out.write_text(_t2, encoding='utf-8')
    except Exception:
        pass
    # ====== END UNIVERSAL_OBSIDIAN_WRITEBACK_V1 ======

    for old in [
        MARTS_DIR / f"{ticker}_obsidian_card.md",
        MARTS_DIR / f"{ticker}_{ticker}_obsidian_card.md",
    ]:
        try:
            if old.exists() and old != out:
                old.unlink()
        except Exception:
            pass
    for fp in MARTS_DIR.glob(f"{ticker}_*_obsidian_card.md"):
        try:
            if fp != out:
                fp.unlink()
        except Exception:
            pass
    return out

def cli_home_appliance(
    stock: str = typer.Argument(..., help="Stock code, e.g. 600941"),
    name: Optional[str] = typer.Option(None, "--name", help="Company name for title/frontmatter"),
    y_req: float = typer.Option(0.07, "--y-req", help="Required minimum return, e.g. 0.07 for 7%"),
    out: Optional[str] = typer.Option(None, "--out", help="Obsidian card output path"),
) -> None:
    ticker = str(stock).zfill(6)
    resolved_name = _resolve_home_appliance_name(ticker, name)
    score_path = save_home_appliance_scorecard(ticker, name=resolved_name, y_req=y_req)
    print(f"HomeAppliance scorecard saved: {score_path}")
    out_path = Path(out) if out else None
    card_path = save_home_appliance_obsidian_card(ticker, name=resolved_name, y_req=y_req, out_path=out_path)
    print(f"HomeAppliance Obsidian card saved: {card_path}")
    return
    # ====== 家电：结构总灯（资产卡展示）======
    if home_appliance_input is None:
        home_appliance_input = {
        "fcf_dividend": fcf_dividend if "fcf_dividend" in locals() else None,
        "interest_cover": interest_cover if "interest_cover" in locals() else None,
        "net_debt_ratio": net_debt_ratio if "net_debt_ratio" in locals() else None,

        "capex_trend": "stable",
        "fcf_trend": "stable",

        "fcf_decline_two_periods": False,
        "capex_rise_two_periods": False,
        "interest_cover_decline_two_periods": False,
    }

    home_appliance_total_light, home_appliance_light_reasons, home_appliance_sub_lights = home_appliance_evaluate_total_light(home_appliance_input)

    lines.append("")
    _append_home_appliance_total_light_blocks(lines, "## 结构总灯（家电专属）", bold=False, home_appliance_input=home_appliance_input)
    lines.append(f"**总灯：{_LIGHT_EMOJI.get(home_appliance_total_light,'🟡')} {home_appliance_total_light}**")
    lines.append("")
    lines.append("**分项：**")
    for k, v in home_appliance_sub_lights.items():
        lines.append(f"- {k}：{_LIGHT_EMOJI.get(v,'⚪️')} {v}")

    if home_appliance_light_reasons:
        lines.append("")
        lines.append("**为什么：**")
        for r in home_appliance_light_reasons:
            lines.append(f"- {r}")
    # ====== end ======

# ====== POSTPROCESS_TELECOM_SCORECARD_MD ======
def _postprocess_home_appliance_scorecard_md(md: str) -> str:
    """
    scorecard 强制后处理（V4：精准解析分项灯，修复软信号误报）：
    1) 去掉“总灯降级%”
    2) fcf_dividend=None -> 分红安全显示“⚪️数据缺失”
    3) 原因块买方化：硬规则触发器 + 软信号（仅当该分项非 GREEN/或 debug 触发）+ 层级缩进
    """
    import re
    import ast

    if not md:
        return md
    md = md.replace("\r\n", "\n")

    # ① 清理：总灯降级%
    md = re.sub(r"(总灯降级)\s*%+", r"\1", md)

    # ② 找“结构总灯（家电专属）”块
    mm = re.search(r"(?s)(##\s*结构总灯（家电专属）\s*\n.*?)(?=\n##\s|\Z)", md)
    if not mm:
        return md
    block = mm.group(1)

    # ③ 解析分项灯状态（精准到每一行）
    def _get_status(key: str):
        m1 = re.search(rf"(?m)^\s*-\s*{re.escape(key)}：\s*(GREEN|YELLOW|ORANGE|RED)\s*$", block)
        return m1.group(1) if m1 else None

    st_capex = _get_status("CAPEX强度")
    st_netcash = _get_status("净现金趋势")

    # ④ DEBUG dict（用于触发器与 None 判断）
    d = {}
    mdbg = re.search(r"(?m)^\s*-\s*DEBUG\s+home_appliance_input:\s*(\{.*\})\s*$", block)
    if mdbg:
        try:
            d0 = ast.literal_eval(mdbg.group(1))
            if isinstance(d0, dict):
                d = d0
        except Exception:
            d = {}

    fcf_div = d.get("fcf_dividend", None)
    capex_2 = bool(d.get("capex_rise_two_periods", False))
    netcash_2 = bool(d.get("net_cash_decline_two_periods", False))

    # ⑤ 分红 None -> 数据缺失（替换分项灯那一行）
    if fcf_div is None:
        block = re.sub(
            r"(?m)^(\s*-\s*分红安全：)\s*(GREEN|YELLOW|ORANGE|RED)\s*$",
            r"\1⚪️数据缺失",
            block
        )

    # ⑥ 触发器（硬规则）
    trig = None
    mtr = re.search(r"(?m)^\s*-\s*触发器：\s*(.+?)\s*$", block)
    if mtr:
        trig = mtr.group(1).strip()
    elif capex_2:
        trig = "CAPEX连续两期上升 → 总灯降级"
    else:
        trig = "无"
    trig = re.sub(r"(总灯降级)\s*%+", r"\1", trig).rstrip("%").strip()

    # ⑦ 软信号：只在该分项非 GREEN/或 debug 明确触发时才提示
    soft = []

    def _is_non_green(x):
        return (x is not None) and (x != "GREEN")

    if capex_2 or _is_non_green(st_capex):
        st = st_capex if st_capex else "（未知）"
        soft.append(f"    - CAPEX强度：🟡{st}（投入加大→短期压FCF；验证回报/回收期/资本纪律）")

    if netcash_2 or _is_non_green(st_netcash):
        st = st_netcash if st_netcash else "（未知）"
        soft.append(f"    - 净现金趋势：🟡{st}（安全垫变化；判断阶段性/趋势性）")

    if fcf_div is None:
        soft.append("    - 分红安全：⚪️数据缺失（fcf_dividend=None）→ 先补数据再下结论（避免误判）")
    else:
        try:
            x = float(fcf_div)
            soft.append(f"    - 分红安全：FCF/分红≈{x:.2f}（覆盖倍数口径）")
        except Exception:
            soft.append("    - 分红安全：数据异常（fcf_dividend无法解析）→ 待修复后再评估")

    # ⑧ 新原因块（清晰层级）
    new_reason = "- 原因：\n" + "\n".join(
        [f"  - 触发器（硬规则）：{trig}",
         "  - 风险提示（软信号）："] + (soft if soft else ["    - （无）"])
    ) + "\n"

    # ⑨ 替换原因块：从“- 原因：”到块末尾替换
    if re.search(r"(?m)^\s*-\s*原因：\s*$", block):
        block2 = re.sub(r"(?s)(?m)^\s*-\s*原因：\s*\n.*\Z", new_reason, block)
    else:
        block2 = block.rstrip() + "\n" + new_reason

    block2 = re.sub(r"(总灯降级)\s*%+", r"\1", block2)
    return md[:mm.start()] + block2 + md[mm.end():]
def _postprocess_marts_md_universal(md: str) -> str:
    """
    行业通用 marts md 后处理（兜底口径层）：
    - 禁止旧快照口径：=🟡YELLOW/=🟠ORANGE/=🔴RED -> ：🟡YELLOW/：🟠ORANGE/：🔴RED
    - 禁止“总灯降级%”残留：总灯降级% -> 总灯降级
    """
    import re
    if not md:
        return md
    md = md.replace("\r\n", "\n")
    md = re.sub(r"(总灯降级)\s*%+", r"\1", md)
    md = md.replace("=🟡YELLOW", "：🟡YELLOW")
    md = md.replace("=🟠ORANGE", "：🟠ORANGE")
    md = md.replace("=🔴RED", "：🔴RED")
    return md
# ====== END UNIVERSAL_MARTS_MD_POSTPROCESS ======

# ====== INJECT_FCF_DIVIDEND_V7_RESOLVER ======
def _resolve_fcf_dividend_home_appliance(df8, m, div):
    """home_appliance 分红安全：coverage = FCF(TTM) / DividendCash(TTM)

现实情况（由 probe 得到）：
- df8/m 里只有 cash/net_cash（不是分红现金口径），不要用它们算
- div 里有 coverage / owner_cash_ttm / payout_est，优先从 div 取/算

返回：float 或 None
"""
    def _to_float(x):
        try:
            if x is None:
                return None
            v = float(x)
            # NaN check
            if v != v:
                return None
            return v
        except Exception:
            return None

    # 1) 直接用 div.coverage（或同义字段）
    for k in ("coverage", "fcf_dividend", "fcf_cover", "fcf_coverage", "cover", "dividend_coverage"):
        try:
            v = _to_float(getattr(div, k, None)) if div is not None else None
        except Exception:
            v = None
        if v is not None:
            # 一些数据源可能给 0 或负数；这种也视为缺失
            if v > 0:
                return v

    # 2) fallback：owner_cash_ttm / payout_est
    #   - owner_cash_ttm：更像“股东口径现金/自由现金流（TTM）”
    #   - payout_est：更像“现金分红（TTM）估计”
    try:
        owner_cash_ttm = _to_float(getattr(div, "owner_cash_ttm", None)) if div is not None else None
        payout_est = _to_float(getattr(div, "payout_est", None)) if div is not None else None
        if owner_cash_ttm is not None and payout_est is not None and payout_est > 0:
            v = owner_cash_ttm / payout_est
            if v == v and v > 0:
                return float(v)
    except Exception:
        pass

    return None
# ====== END INJECT_FCF_DIVIDEND_V7_RESOLVER ======


# ====== INJECT_FCF_DIVIDEND_V7_9_FIX_APPEND_BLOCKS_OVERRIDE_FAST ======
# removed duplicate override in _append_home_appliance_total_light_blocks
# ====== END INJECT_FCF_DIVIDEND_V7_9_FIX_APPEND_BLOCKS_OVERRIDE_FAST ======

# INJECT_REWRITE_APPEND_TELECOM_TOTAL_LIGHT_BLOCKS_V1

# INJECT_FCF_DIVIDEND_V8_2_1_ALWAYS_PRINT_DEBUG_TELECOM_INPUT
# changed debug home_appliance_input to always print



def run_home_appliance(
    stock: str,
    name: Optional[str] = None,
    y_req: float = 0.07,
    out: Optional[str] = None,
) -> None:
    ticker = str(stock).zfill(6)
    metrics_path = MARTS_DIR / f"{ticker}_metrics.parquet"

    if not metrics_path.exists():
        from .fetch import fetch_and_save_raw
        from .standardize import standardize_all
        from .metrics import compute_metrics
        from .ttm_fix import fix_metrics_ttm

        try:
            fetch_and_save_raw(ticker, sleep=2.0)
        except TypeError:
            fetch_and_save_raw(ticker)
        standardize_all(ticker)
        compute_metrics(ticker)
        fix_metrics_ttm(ticker, in_place=True)

    resolved_name = _resolve_home_appliance_name(ticker, name)
    score_path = save_home_appliance_scorecard(ticker, name=resolved_name, y_req=y_req)
    print(f"HomeAppliance scorecard saved: {score_path}")
    out_path = Path(out) if out else None
    card_path = save_home_appliance_obsidian_card(ticker, name=resolved_name, y_req=y_req, out_path=out_path)
    print(f"HomeAppliance Obsidian card saved: {card_path}")
