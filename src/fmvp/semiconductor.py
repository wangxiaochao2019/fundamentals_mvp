from __future__ import annotations

import json
import random
import tempfile
import time
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Optional

import pandas as pd

from .io_utils import write_md
from .obsidian_sync import sync_md_to_obsidian
from .vlow import fetch_market_snapshot, load_market_snapshot_cache


MARTS_DIR = Path("data") / "marts"
RAW_DIR = Path("data") / "raw"
LOCAL_OBSIDIAN_REL = Path("行业") / "半导体" / "00_行业入口_半导体.md"

COMPANY_NAME_MAP = {
    "688012": "中微公司",
    "300604": "长川科技",
    "002371": "北方华创",
}

DEFAULT_TAG_MAP = {
    "688012": "周期弹性型",
    "300604": "高波动观察型",
    "002371": "平台龙头型",
}

ALLOWED_TAGS = {"平台龙头型", "周期弹性型", "高波动观察型"}
ALLOWED_ACTIONS = {"进入观察区", "接近击球区", "继续等待", "便宜但谨慎"}


@dataclass
class SemiconductorRow:
    stock: str
    name: str
    total_light: str = "NA"
    observation_tag: str = "NA"
    tag_reason: str = "NA"
    observation_priority: str = "NA"
    action_hint: str = "NA"
    report_period: str = "NA"
    price: str = "NA"
    pe: str = "NA"
    ps: str = "NA"
    gross_margin: str = "NA"
    rd_ratio: str = "NA"
    inventory_to_revenue: str = "NA"
    ocf_to_net_profit: str = "NA"
    capex_to_revenue: str = "NA"
    risk_tip: str = "NA"
    conclusion: str = "NA"
    error_hint: str = ""


@dataclass
class SemiconductorSnapshot:
    stock: str
    report_period: Optional[str] = None
    price: Optional[float] = None
    pe: Optional[float] = None
    ps: Optional[float] = None
    revenue: Optional[float] = None
    net_income: Optional[float] = None
    gross_margin: Optional[float] = None
    rd_ratio: Optional[float] = None
    inventory_ratio: Optional[float] = None
    ocf_to_net_profit: Optional[float] = None
    capex_to_revenue: Optional[float] = None
    data_issue: str = ""


def _normalize_ticker_text(v: object) -> str:
    s = str(v or "").strip()
    digits = "".join(ch for ch in s if ch.isdigit())
    if not digits:
        return ""
    return digits.zfill(6)[-6:]


def _fmt_num(x: Optional[float], digits: int = 2) -> str:
    if x is None or pd.isna(x):
        return "NA"
    return f"{float(x):.{digits}f}"


def _fmt_pct(x: Optional[float], digits: int = 1) -> str:
    if x is None or pd.isna(x):
        return "NA"
    return f"{float(x) * 100:.{digits}f}%"


def _safe_div(a: Optional[float], b: Optional[float]) -> Optional[float]:
    try:
        if a is None or b is None or pd.isna(a) or pd.isna(b) or float(b) == 0:
            return None
        return float(a) / float(b)
    except Exception:
        return None


def _coerce_float(v: object) -> Optional[float]:
    try:
        if v is None:
            return None
        try:
            if bool(pd.isna(v)):
                return None
        except Exception:
            pass
        return float(v)
    except Exception:
        return None


def _normalize_report_period(v: object) -> str:
    if v is None:
        return "NA"
    try:
        try:
            if bool(pd.isna(v)):
                return "NA"
        except Exception:
            pass
        ts = pd.to_datetime(str(v), errors="coerce")
        if pd.isna(ts):
            s = str(v).strip()
            return s or "NA"
        return str(ts.date())
    except Exception:
        s = str(v).strip()
        return s or "NA"


def _load_market_snapshot(stock: str) -> tuple[Optional[float], Optional[float], Optional[float]]:
    p = MARTS_DIR / f"{stock}_market_snapshot.json"
    if not p.exists():
        return None, None, None
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None, None, None
    price = _coerce_float(obj.get("price"))
    pe = _coerce_float(obj.get("pe_ttm"))
    ps = _coerce_float(obj.get("ps_ttm"))
    if ps is None:
        ps = _coerce_float(obj.get("ps"))
    return price, pe, ps


def _load_spot_quote_map(stocks: list[str]) -> dict[str, float]:
    need = {str(s).zfill(6) for s in stocks}
    if not need:
        return {}
    try:
        import akshare as ak
    except Exception:
        return {}
    try:
        df = ak.stock_zh_a_spot()
    except Exception:
        return {}
    if df is None or df.empty or "代码" not in df.columns or "最新价" not in df.columns:
        return {}
    out: dict[str, float] = {}
    for _, row in df.iterrows():
        ticker = _normalize_ticker_text(row.get("代码"))
        if ticker not in need:
            continue
        price = _coerce_float(row.get("最新价"))
        if price is not None:
            out[ticker] = price
    return out


def _to_quarterly_from_ytd(df: pd.DataFrame, col: str) -> pd.Series:
    s = pd.to_numeric(df[col], errors="coerce")
    years = df["date"].dt.year
    q = s.copy()
    for y in sorted(years.dropna().unique()):
        idx = df.index[years == y].tolist()
        if not idx:
            continue
        idx = sorted(idx, key=lambda i: df.loc[i, "date"])
        prev = None
        for i in idx:
            q.loc[i] = s.loc[i] if prev is None else s.loc[i] - s.loc[prev]
            prev = i
    return q


def _ttm_sum_from_quarterly(q: pd.Series, df: pd.DataFrame) -> Optional[float]:
    try:
        tmp = pd.DataFrame({"date": df["date"], "q": q}).sort_values("date")
        last4 = pd.to_numeric(tmp["q"], errors="coerce").dropna().tail(4)
        if len(last4) < 4:
            return None
        return float(last4.sum())
    except Exception:
        return None


def _ensure_financial_pipeline(stock: str, allow_fetch: bool = True) -> None:
    metrics_path = MARTS_DIR / f"{stock}_metrics.parquet"
    if metrics_path.exists():
        return

    raw_income = RAW_DIR / f"{stock}_income_sina.parquet"
    raw_balance = RAW_DIR / f"{stock}_balance_sina.parquet"
    raw_cashflow = RAW_DIR / f"{stock}_cashflow_sina.parquet"
    if not (raw_income.exists() and raw_balance.exists() and raw_cashflow.exists()):
        if not allow_fetch:
            return
        from .fetch import fetch_and_save_raw

        fetch_and_save_raw(stock, sleep_sec=0.8)

    from .standardize import standardize_all
    from .metrics import compute_metrics

    standardize_all(stock)
    compute_metrics(stock)


def _ensure_market_snapshot(stock: str, allow_fetch: bool = True) -> None:
    cache_path = MARTS_DIR / f"{stock}_market_snapshot.json"
    if cache_path.exists():
        return
    if not allow_fetch:
        return
    try:
        fetch_market_snapshot(stock)
    except Exception:
        return


def _load_price_pe_from_live_cache(stock: str, allow_fetch: bool = True) -> tuple[Optional[float], Optional[float]]:
    cached = load_market_snapshot_cache(stock)
    if cached is None:
        _ensure_market_snapshot(stock, allow_fetch=allow_fetch)
        cached = load_market_snapshot_cache(stock)
    if cached is None:
        return None, None
    return _coerce_float(cached.price), _coerce_float(cached.pe_ttm)


def _load_ps_fallback(stock: str, price: Optional[float], revenue_ttm: Optional[float]) -> Optional[float]:
    if price is None or revenue_ttm is None or revenue_ttm <= 0:
        return None
    try:
        import akshare as ak
    except Exception:
        return None

    last_err = None
    for i in range(3):
        try:
            info = ak.stock_individual_info_em(symbol=stock)
            if info is None or info.empty or "item" not in info.columns or "value" not in info.columns:
                return None
            mapping = {str(k).strip(): v for k, v in zip(info["item"], info["value"])}
            total_shares = _coerce_float(mapping.get("总股本"))
            if total_shares is None or total_shares <= 0:
                return None
            market_cap = float(price) * float(total_shares)
            return _safe_div(market_cap, revenue_ttm)
        except Exception as e:
            last_err = e
            time.sleep((0.8 * (i + 1)) + random.random() * 0.3)
    return None


def _fetch_latest_price_from_hist(stock: str) -> Optional[float]:
    try:
        import akshare as ak
    except Exception:
        return None

    end_dt = date.today()
    start_dt = end_dt - pd.Timedelta(days=15)
    last_err = None
    for i in range(3):
        try:
            df = ak.stock_zh_a_hist(
                symbol=stock,
                period="daily",
                start_date=start_dt.strftime("%Y%m%d"),
                end_date=end_dt.strftime("%Y%m%d"),
                adjust="",
            )
            if df is None or df.empty:
                return None
            close_col = "收盘" if "收盘" in df.columns else None
            if close_col is None:
                return None
            return _coerce_float(df.iloc[-1].get(close_col))
        except Exception as e:
            last_err = e
            time.sleep((0.8 * (i + 1)) + random.random() * 0.3)
    return None


def _load_income_ttm_fields(stock: str) -> tuple[Optional[float], Optional[float], Optional[float]]:
    p = RAW_DIR / f"{stock}_income_sina.parquet"
    if not p.exists():
        return None, None, None
    try:
        df = pd.read_parquet(p).copy()
    except Exception:
        return None, None, None
    if df.empty or "报告日" not in df.columns:
        return None, None, None

    df["date"] = pd.to_datetime(df["报告日"], errors="coerce")
    df = df.dropna(subset=["date"]).sort_values("date")
    if df.empty:
        return None, None, None

    revenue_col = "营业总收入" if "营业总收入" in df.columns else ("营业收入" if "营业收入" in df.columns else None)
    ni_col = "归属于母公司所有者的净利润" if "归属于母公司所有者的净利润" in df.columns else ("净利润" if "净利润" in df.columns else None)
    eps_col = "基本每股收益" if "基本每股收益" in df.columns else ("稀释每股收益" if "稀释每股收益" in df.columns else None)
    if revenue_col is None or ni_col is None:
        return None, None, None

    revenue_ttm = _ttm_sum_from_quarterly(_to_quarterly_from_ytd(df, revenue_col), df)
    net_income_ttm = _ttm_sum_from_quarterly(_to_quarterly_from_ytd(df, ni_col), df)
    eps_ttm = None
    if eps_col is not None:
        eps_ttm = _ttm_sum_from_quarterly(_to_quarterly_from_ytd(df, eps_col), df)
    return revenue_ttm, net_income_ttm, eps_ttm


def build_semiconductor_snapshot(
    stock: str,
    allow_fetch: bool = True,
    spot_quote_map: Optional[dict[str, float]] = None,
) -> SemiconductorSnapshot:
    ticker = str(stock).zfill(6)
    snapshot = SemiconductorSnapshot(stock=ticker)
    issues: list[str] = []

    try:
        _ensure_financial_pipeline(ticker, allow_fetch=allow_fetch)
    except Exception as e:
        issues.append(f"财务数据未就绪: {str(e).strip()[:60]}")

    latest = _load_latest_metrics(ticker)
    if latest is not None:
        snapshot.report_period = _normalize_report_period(latest.get("date"))
        snapshot.revenue = _coerce_float(latest.get("revenue"))
        snapshot.net_income = _coerce_float(latest.get("net_income"))
        snapshot.gross_margin = _coerce_float(latest.get("gross_margin"))
        inventory = _coerce_float(latest.get("inventory"))
        ocf = _coerce_float(latest.get("ocf"))
        capex = _coerce_float(latest.get("capex"))
        snapshot.inventory_ratio = _safe_div(inventory, snapshot.revenue)
        snapshot.ocf_to_net_profit = _safe_div(ocf, snapshot.net_income)
        snapshot.capex_to_revenue = _safe_div(capex, snapshot.revenue)
    else:
        issues.append("metrics 缺失")

    snapshot.rd_ratio = _load_rd_ratio(ticker)
    if snapshot.rd_ratio is None:
        issues.append("研发费用率缺失")

    price, pe, ps = _load_market_snapshot(ticker)
    revenue_ttm, net_income_ttm, eps_ttm = _load_income_ttm_fields(ticker)

    if price is None and spot_quote_map is not None:
        price = _coerce_float(spot_quote_map.get(ticker))
    if price is None or pe is None:
        live_price, live_pe = _load_price_pe_from_live_cache(ticker, allow_fetch=allow_fetch)
        price = price if price is not None else live_price
        pe = pe if pe is not None else live_pe
    if price is None and allow_fetch:
        price = _fetch_latest_price_from_hist(ticker)
    if pe is None and price is not None and eps_ttm is not None and eps_ttm > 0:
        pe = _safe_div(price, eps_ttm)
    snapshot.price = price
    snapshot.pe = pe

    if ps is None:
        net_margin_ttm = _safe_div(net_income_ttm, revenue_ttm)
        if pe is not None and net_margin_ttm is not None and net_margin_ttm > 0:
            ps = pe * net_margin_ttm
        if ps is None and allow_fetch:
            ps = _load_ps_fallback(ticker, price=price, revenue_ttm=revenue_ttm)
        if ps is not None:
            cache_path = MARTS_DIR / f"{ticker}_market_snapshot.json"
            try:
                obj = {}
                if cache_path.exists():
                    obj = json.loads(cache_path.read_text(encoding="utf-8"))
                if price is not None:
                    obj["price"] = float(price)
                if pe is not None:
                    obj["pe_ttm"] = float(pe)
                obj["ps_ttm"] = float(ps)
                obj.setdefault("asof", str(date.today()))
                cache_path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
            except Exception:
                pass
    elif price is not None or pe is not None:
        cache_path = MARTS_DIR / f"{ticker}_market_snapshot.json"
        try:
            obj = {}
            if cache_path.exists():
                obj = json.loads(cache_path.read_text(encoding="utf-8"))
            if price is not None:
                obj["price"] = float(price)
            if pe is not None:
                obj["pe_ttm"] = float(pe)
            obj.setdefault("asof", str(date.today()))
            cache_path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
    snapshot.ps = ps

    if snapshot.price is None or snapshot.pe is None:
        issues.append("P/PE 暂无稳定来源")
    if snapshot.ps is None:
        # 当前项目没有成熟的 PS 公共缓存，先尝试按总股本和收入 TTM 推算；失败时保持 NA。
        issues.append("PS 暂无稳定来源")

    snapshot.data_issue = "；".join(dict.fromkeys([x for x in issues if x]))
    return snapshot


def _load_latest_metrics(stock: str) -> Optional[pd.Series]:
    p = MARTS_DIR / f"{stock}_metrics.parquet"
    if not p.exists():
        return None
    try:
        df = pd.read_parquet(p).copy()
    except Exception:
        return None
    if df.empty or "date" not in df.columns:
        return None
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date"]).sort_values("date")
    if df.empty:
        return None
    return df.iloc[-1]


def _load_rd_ratio(stock: str) -> Optional[float]:
    p = RAW_DIR / f"{stock}_income_sina.parquet"
    if not p.exists():
        return None
    try:
        df = pd.read_parquet(p).copy()
    except Exception:
        return None
    if df.empty:
        return None
    date_col = "报告日" if "报告日" in df.columns else None
    if date_col is not None:
        df[date_col] = pd.to_datetime(df[date_col], errors="coerce")
        df = df.sort_values(date_col)
    latest = df.iloc[-1]
    revenue = None
    for col in ["营业总收入", "营业收入"]:
        if col in latest.index:
            revenue = _coerce_float(latest.get(col))
            if revenue is not None:
                break
    rd = None
    if "研发费用" in latest.index:
        rd = _coerce_float(latest.get("研发费用"))
    if rd is None:
        for col in df.columns:
            name = str(col)
            if "研发" in name and "费用" in name:
                rd = _coerce_float(latest.get(col))
                if rd is not None:
                    break
    return _safe_div(rd, revenue)


def _build_observation_tag(stock: str) -> str:
    tag = DEFAULT_TAG_MAP.get(stock, "高波动观察型")
    if tag not in ALLOWED_TAGS:
        return "高波动观察型"
    return tag


def _build_tag_reason(tag: str) -> str:
    if tag == "平台龙头型":
        return "平台型设备覆盖更广、综合能力更强，适合长期放在重点观察名单里。"
    if tag == "周期弹性型":
        return "更吃下游资本开支和行业景气，业绩弹性大，但波动也更明显。"
    return "波动更大、稳定性更弱，适合谨慎跟踪，不适合轻易乐观。"


def _build_observation_priority(tag: str, total_light: str, action_hint: str) -> str:
    if tag == "平台龙头型" and total_light != "红灯" and action_hint in {"进入观察区", "接近击球区"}:
        return "A：优先跟踪"
    if tag == "高波动观察型" or total_light == "红灯" or action_hint == "便宜但谨慎":
        return "C：边缘跟踪"
    return "B：持续观察"


def _build_total_light(
    tag: str,
    available_count: int,
    pe: Optional[float],
    ps: Optional[float],
    inventory_ratio: Optional[float],
    ocf_to_ni: Optional[float],
    capex_ratio: Optional[float],
    error_hint: str,
) -> str:
    if error_hint:
        return "红灯"
    if available_count <= 1:
        return "红灯"
    severe_risk = 0
    medium_risk = 0

    if ocf_to_ni is not None and ocf_to_ni < 0:
        severe_risk += 1
    elif ocf_to_ni is not None and ocf_to_ni < 0.60:
        medium_risk += 1

    if inventory_ratio is not None and inventory_ratio > 1.00:
        severe_risk += 1
    elif inventory_ratio is not None and inventory_ratio > 0.70:
        medium_risk += 1

    if pe is not None and pe >= 70:
        severe_risk += 1
    elif pe is not None and pe >= 40:
        medium_risk += 1

    if ps is not None and ps >= 15:
        severe_risk += 1
    elif ps is not None and ps >= 8:
        medium_risk += 1

    if capex_ratio is not None and capex_ratio > 0.25:
        medium_risk += 1

    if tag == "平台龙头型":
        if severe_risk >= 3:
            return "红灯"
        if (
            severe_risk == 0 and
            medium_risk <= 1 and
            (ocf_to_ni is None or ocf_to_ni >= 0.80) and
            (pe is None or pe <= 35) and
            (ps is None or ps <= 8)
        ):
            return "绿灯"
        return "橙灯"

    if tag == "周期弹性型":
        if severe_risk >= 4 or ((severe_risk >= 3 or (severe_risk >= 2 and medium_risk >= 1)) and (ocf_to_ni is not None and ocf_to_ni < 0.80)):
            return "红灯"
        return "橙灯"

    if severe_risk >= 2 or (severe_risk >= 1 and medium_risk >= 2):
        return "红灯"
    if medium_risk >= 1:
        return "橙灯"
    return "绿灯"


def _build_action_hint(tag: str, total_light: str, pe: Optional[float], ps: Optional[float]) -> str:
    if tag == "平台龙头型":
        if total_light == "红灯":
            return "继续等待"
        if (pe is not None and pe <= 28) or (ps is not None and ps <= 5.0):
            return "接近击球区"
        if (pe is not None and pe <= 45) or (ps is not None and ps <= 8.0):
            return "进入观察区"
        return "继续等待"

    if tag == "周期弹性型":
        if total_light == "红灯":
            return "继续等待"
        if (pe is not None and pe <= 28) or (ps is not None and ps <= 5.0):
            return "接近击球区"
        if (pe is not None and pe <= 45) or (ps is not None and ps <= 8.0):
            return "进入观察区"
        return "继续等待"

    if (pe is not None and pe <= 25) or (ps is not None and ps <= 4.0):
        return "便宜但谨慎"
    return "继续等待"


def _build_risk_tip(
    tag: str,
    available_count: int,
    pe: Optional[float],
    inventory_ratio: Optional[float],
    ocf_to_ni: Optional[float],
    capex_ratio: Optional[float],
    error_hint: str,
) -> str:
    if error_hint:
        return f"指标读取有异常：{error_hint}。"
    if available_count <= 1:
        return "基础数据还不齐，先别把便宜当结论。"
    if pe is not None and pe >= 60:
        return "高估值回撤会比基本面变化更快，先防估值杀跌。"
    if ocf_to_ni is not None and ocf_to_ni < 0.80:
        return "现金流跟不上利润，景气回落时波动容易被放大。"
    if inventory_ratio is not None and inventory_ratio > 0.35:
        return "存货和订单波动偏大，下游资本开支一变就容易压利润。"
    if capex_ratio is not None and capex_ratio > 0.25:
        return "资本开支强度高，若景气转弱，现金流压力会更明显。"
    if tag == "平台龙头型":
        return "技术迭代和下游资本开支节奏变化，会直接影响估值容忍度。"
    if tag == "周期弹性型":
        return "景气上行时弹性大，但下游资本开支转弱时容易业绩和估值双杀。"
    return "订单、存货和估值波动都更大，便宜不代表马上安全。"


def _build_conclusion(tag: str, total_light: str, action_hint: str, available_count: int, error_hint: str) -> str:
    if error_hint or available_count <= 1:
        return f"更像{tag}，但当前数据不完整，先不进入重点观察。"
    if total_light == "红灯":
        return f"更像{tag}，当前风险没有看清，暂不适合进入重点观察。"
    if action_hint in {"进入观察区", "接近击球区"}:
        return f"更像{tag}，可以放进重点观察清单，但仍要盯周期和估值。"
    if action_hint == "便宜但谨慎":
        return f"更像{tag}，可以跟踪便宜程度，但不要把低估值直接当安全边际。"
    return f"更像{tag}，先放在观察名单边缘，等周期和价格更有利再说。"


def build_semiconductor_row(
    stock: str,
    allow_fetch: bool = True,
    spot_quote_map: Optional[dict[str, float]] = None,
) -> SemiconductorRow:
    ticker = str(stock).zfill(6)
    row = SemiconductorRow(stock=ticker, name=COMPANY_NAME_MAP.get(ticker, ticker))
    try:
        snap = build_semiconductor_snapshot(ticker, allow_fetch=allow_fetch, spot_quote_map=spot_quote_map)
        tag = _build_observation_tag(ticker)
        tag_reason = _build_tag_reason(tag)
        available_count = sum(
            1
            for v in [
                snap.price,
                snap.pe,
                snap.ps,
                snap.gross_margin,
                snap.rd_ratio,
                snap.inventory_ratio,
                snap.ocf_to_net_profit,
                snap.capex_to_revenue,
            ]
            if v is not None
        )
        total_light = _build_total_light(
            tag=tag,
            available_count=available_count,
            pe=snap.pe,
            ps=snap.ps,
            inventory_ratio=snap.inventory_ratio,
            ocf_to_ni=snap.ocf_to_net_profit,
            capex_ratio=snap.capex_to_revenue,
            error_hint="",
        )
        action_hint = _build_action_hint(tag=tag, total_light=total_light, pe=snap.pe, ps=snap.ps)
        if action_hint not in ALLOWED_ACTIONS:
            action_hint = "继续等待"
        observation_priority = _build_observation_priority(tag=tag, total_light=total_light, action_hint=action_hint)
        risk_tip = _build_risk_tip(
            tag=tag,
            available_count=available_count,
            pe=snap.pe,
            inventory_ratio=snap.inventory_ratio,
            ocf_to_ni=snap.ocf_to_net_profit,
            capex_ratio=snap.capex_to_revenue,
            error_hint="",
        )
        conclusion = _build_conclusion(
            tag=tag,
            total_light=total_light,
            action_hint=action_hint,
            available_count=available_count,
            error_hint="",
        )

        row.total_light = total_light
        row.observation_tag = tag
        row.tag_reason = tag_reason
        row.observation_priority = observation_priority
        row.action_hint = action_hint
        row.report_period = snap.report_period or "NA"
        row.price = _fmt_num(snap.price, 2)
        row.pe = _fmt_num(snap.pe, 2)
        row.ps = _fmt_num(snap.ps, 2)
        row.gross_margin = _fmt_pct(snap.gross_margin, 1)
        row.rd_ratio = _fmt_pct(snap.rd_ratio, 1)
        row.inventory_to_revenue = _fmt_pct(snap.inventory_ratio, 1)
        row.ocf_to_net_profit = "NA" if snap.ocf_to_net_profit is None else f"{snap.ocf_to_net_profit:.2f}x"
        row.capex_to_revenue = _fmt_pct(snap.capex_to_revenue, 1)
        row.risk_tip = risk_tip
        row.conclusion = conclusion
        row.error_hint = snap.data_issue
        return row
    except Exception as e:
        short_error = str(e).strip().replace("\n", " ")[:80] or "unknown error"
        row.total_light = "红灯"
        row.observation_tag = _build_observation_tag(ticker)
        row.action_hint = "继续等待"
        row.error_hint = short_error
        row.risk_tip = f"指标读取有异常：{short_error}。"
        row.conclusion = f"更像{row.observation_tag}，但当前数据读取失败，先不进入重点观察。"
        return row


def build_semiconductor_summary_md(stocks: list[str]) -> str:
    spot_quote_map = _load_spot_quote_map(stocks)
    rows = [build_semiconductor_row(stock, allow_fetch=False, spot_quote_map=spot_quote_map) for stock in stocks]

    lines: list[str] = []
    lines.append("# 半导体行业入口卡 v0")
    lines.append("")
    lines.append(f"- 更新时间：{date.today()}")
    lines.append("- 样本范围：688012 中微公司、300604 长川科技、002371 北方华创")
    lines.append("- 替换说明：本次未替换样本公司。")
    lines.append("")
    lines.append("## 怎么用（大白话）")
    lines.append("")
    lines.append("- 这是一张 B 类行业的风险管理版入口卡，不是现金牛估值卡。")
    lines.append("- 先看风险暴露、周期位置、波动性，再决定要不要进入重点观察。")
    lines.append("- 就算价格看起来便宜，也要先看现金流、存货和下游资本开支有没有压力。")
    lines.append("- 这张卡先解决能稳定输出和能长期阅读，后面再慢慢加深卡。")
    lines.append("")
    lines.append("## 先看结论")
    lines.append("")
    for row in rows:
        lines.append(f"### {row.stock} {row.name}")
        lines.append(f"- 总灯：{row.total_light}｜观察标签：{row.observation_tag}｜动作建议：{row.action_hint}")
        lines.append(f"- 观察优先级：{row.observation_priority}")
        lines.append(f"- 标签理由：{row.tag_reason}")
        lines.append(f"- 一句话风险提示：{row.risk_tip}")
        lines.append(f"- 一句话结论：{row.conclusion}")
        lines.append("")

    lines.append("## 详细对比")
    lines.append("")
    for row in rows:
        lines.append(f"### {row.stock} {row.name}")
        lines.append(f"- stock：{row.stock}")
        lines.append(f"- 总灯：{row.total_light}")
        lines.append(f"- 观察标签：{row.observation_tag}")
        lines.append(f"- 标签理由：{row.tag_reason}")
        lines.append(f"- 观察优先级：{row.observation_priority}")
        lines.append(f"- 动作建议：{row.action_hint}")
        lines.append(f"- 报告期：{row.report_period}")
        lines.append(f"- P：{row.price}")
        lines.append(f"- PE：{row.pe}")
        lines.append(f"- PS：{row.ps}")
        lines.append(f"- 毛利率：{row.gross_margin}")
        lines.append(f"- 研发费用率：{row.rd_ratio}")
        lines.append(f"- 存货/收入：{row.inventory_to_revenue}")
        lines.append(f"- OCF/净利：{row.ocf_to_net_profit}")
        lines.append(f"- CAPEX/收入：{row.capex_to_revenue}")
        lines.append(f"- 一句话风险提示：{row.risk_tip}")
        lines.append(f"- 一句话结论：{row.conclusion}")
        if row.error_hint:
            lines.append(f"- 错误提示：{row.error_hint}")
        lines.append("")

    return "\n".join(lines).strip() + "\n"


def _build_obsidian_entry_md(md: str) -> str:
    header = [
        "---",
        "type: industry_entry",
        "industry: semiconductor",
        f"updated: {date.today()}",
        "source: fundamentals_mvp/data/marts/semiconductor_summary.md",
        "---",
        "",
    ]
    return "\n".join(header) + md


def _build_obsidian_card_md(md: str, stock: str) -> str:
    header = [
        "---",
        "type: company_card",
        "industry: semiconductor",
        f"stock: {stock}",
        f"updated: {date.today()}",
        "---",
        "",
    ]
    return "\n".join(header) + md


def _card_section_2_lines(stock: str) -> list[str]:
    if stock == "688012":
        return [
            "- 中微公司更像半导体设备链里偏周期弹性的公司，不是纯防守型平台票。",
            "- 它更吃下游资本开支和行业景气，景气上来时弹性会比较明显。",
            "- 这也是它被归到周期弹性型的原因：估值和业绩都更容易跟着周期摆动。",
            "- 它值得持续观察，因为一旦行业边际改善，它的跟踪价值会上来。",
            "- 但它还不是当前第一优先，因为估值压力和周期波动都还没完全消化。",
        ]
    if stock == "300604":
        return [
            "- 长川科技更像半导体设备链里波动更大的观察票，不是稳态平台型公司。",
            "- 它更容易受下游景气、订单节奏和市场情绪一起影响。",
            "- 这也是它被归到高波动观察型的原因：经营质量和估值波动都更明显。",
            "- 它现在只能边缘跟踪，因为风险信号还没有收敛，不适合花太多主精力。",
            "- 真要往前排，也得先等现金流、存货和估值压力出现更清楚的改善。",
        ]
    return [
        "- 北方华创更像半导体设备里的平台型公司，不是只押一个很窄的小环节。",
        "- 它覆盖面更广，研究时更适合拿来当行业温度计。",
        "- 这也是它被归到平台龙头型的核心原因：平台属性比单点弹性更强。",
        "- 跟另外两只比，它更适合优先盯，因为一旦行业景气和估值位置变化，它的参考意义更大。",
        "- 但它现在也不是无脑乐观票，平台强不代表短期风险已经过去。",
    ]


def _card_section_4_title(stock: str) -> str:
    if stock == "688012":
        return "## 4. 为什么现在先持续观察它"
    if stock == "300604":
        return "## 4. 为什么现在只做边缘跟踪"
    return "## 4. 为什么现在先盯它"


def _card_section_4_lines(stock: str) -> list[str]:
    if stock == "688012":
        return [
            "- 它现在是 B：持续观察，因为弹性还在，但不是当前最稳的主观察对象。",
            "- 它值得盯，是因为一旦下游资本开支改善，业绩和估值都可能反应更快。",
            "- 它还不是 A：优先跟踪，因为高估值还没明显消化，安全垫不厚。",
            "- 当前最要命的不确定性，是周期回落时订单、利润和估值一起承压。",
        ]
    if stock == "300604":
        return [
            "- 它现在是 C：边缘跟踪，因为波动大，风险信号也还没有看清。",
            "- 不适合进入重点观察，是因为现金流和利润背离得比较明显，稳定性不够。",
            "- 高估值还没消化完，景气一弱时回撤压力也会更直接。",
            "- 当前最要命的不确定性，是订单、交付和现金流一旦继续承压，波动可能被进一步放大。",
        ]
    return [
        "- 它是这组三只里唯一的 A：优先跟踪，平台属性最强。",
        "- 它更适合当半导体设备主观察对象，行业变化先看它更省时间。",
        "- 现在还不是马上下手，因为估值不算轻，现金流也还需要再确认。",
        "- 当前最要命的不确定性，不是公司是不是龙头，而是景气回落时利润和现金流能不能稳住。",
    ]


def _card_section_5_lines(stock: str) -> list[str]:
    if stock == "688012":
        return [
            "1. 下游资本开支有没有边际改善",
            "2. 高估值有没有明显消化",
            "3. 存货/收入有没有继续抬升",
            "4. 周期回落时利润和订单是否承压",
        ]
    if stock == "300604":
        return [
            "1. 现金流和利润是否继续背离",
            "2. 高估值有没有被明显消化",
            "3. 存货/收入是否继续抬升",
            "4. 景气回落时订单和交付是否更承压",
        ]
    return [
        "1. 下游资本开支有没有继续走弱",
        "2. 现金流能不能跟上利润",
        "3. 存货和订单有没有继续堆高",
        "4. 估值有没有回到更舒服的位置",
    ]


def _card_section_6_lines(stock: str) -> list[str]:
    if stock == "688012":
        return [
            "- 暂时不做完整护城河深拆。",
            "- 暂时不做设备细分赛道深拆。",
            "- 暂时不做多期历史复盘。",
            "- 暂时不做估值区间精算。",
        ]
    if stock == "300604":
        return [
            "- 暂时不做完整护城河深拆。",
            "- 暂时不做检测设备细分赛道深拆。",
            "- 暂时不做多期历史复盘。",
            "- 暂时不做估值区间精算。",
        ]
    return [
        "- 暂时不做完整护城河深拆。",
        "- 暂时不做国产替代深度地图。",
        "- 暂时不做多期历史复盘。",
        "- 暂时不做估值区间精算。",
    ]


def _card_section_7_lines(stock: str) -> list[str]:
    if stock == "688012":
        return [
            "1. 先看订单和收入增速有没有继续放缓；如果继续走弱，说明周期压力还在加大；如果边际企稳，持续观察的价值会更高。",
            "2. 看存货和交付节奏有没有继续承压；如果存货继续抬升，要警惕需求兑现偏慢；如果更平稳，说明经营节奏开始顺一些。",
            "3. 看 PE / PS 有没有继续消化；如果估值还高，说明市场预期还没降下来；如果明显回落，观察区价值会更真实。",
            "4. 看下游资本开支景气有没有边际改善；如果还在走弱，周期弹性就难兑现；如果出现改善，中微公司的弹性会更值得盯。",
        ]
    if stock == "300604":
        return [
            "1. 先看现金流和利润的背离有没有继续；如果继续恶化，说明利润质量还要再打折；如果收敛一些，边缘跟踪的意义会提高。",
            "2. 看存货和交付压力有没有继续加大；如果继续抬升，说明需求兑现和经营节奏都更吃紧；如果缓和，说明最差的时候可能在过去。",
            "3. 看高估值有没有被明显消化；如果估值还撑在高位，说明安全边际仍然偏弱；如果回落得更充分，观察价值才更真实。",
            "4. 看下游景气走弱时波动有没有进一步放大；如果继续放大，说明这票还不适合前排跟踪；如果波动收敛，后续才有提升观察级别的空间。",
        ]
    return [
        "1. 先看经营现金流能不能跟上利润；如果还是明显落后，说明利润质量还要打折；如果明显改善，说明景气波动下的韧性更可信。",
        "2. 看存货有没有继续堆、订单兑现是否顺；如果继续堆高，要警惕需求或交付压力；如果回落或更平稳，说明经营节奏更健康。",
        "3. 看 PE / PS 有没有回到更舒服的位置；如果估值还高，继续观察就行；如果明显回落，优先跟踪的价值会更高。",
        "4. 看下游资本开支景气有没有继续走弱；如果继续转弱，平台龙头也会受压；如果开始回暖，这张卡的跟踪意义会更强。",
    ]


def _card_recheck_lines(stock: str) -> list[str]:
    if stock == "002371":
        return [
            "- 数据来源：用户手工提供的市场行情截图",
            "- 数据时间：2026-03-06 15:04:21 北京时间",
            "- 最新市场快照：P=465.38｜PE(TTM)=53.68｜PB=9.35｜52周区间=296.38~534.00",
            "- 本轮重评结论：维持“平台龙头型 / A：优先跟踪 / 橙灯 / 进入观察区”。",
            "- 为什么维持：平台龙头属性和主观察对象地位没变，但最新估值说明它仍不便宜，不能把“龙头”直接等同于“好买点”。",
            "- 这次更新最该记住的一句话：北方华创仍是半导体设备里最值得前排盯的那只，但现在更像“该盯”，不是“该冲”。",
        ]
    if stock == "688012":
        return [
            "- 数据来源：用户手工提供的市场行情截图",
            "- 数据时间：2026-03-06 15:00:00 北京时间",
            "- 最新市场快照：P=336.30｜PE(TTM)=110.02｜PB=9.81｜52周区间=164.61~397.30",
            "- 本轮重评结论：维持“周期弹性型 / B：持续观察 / 橙灯 / 继续等待”。",
            "- 为什么维持：公司弹性和研发投入逻辑没坏，但最新估值再次说明市场已经提前定价了大量乐观，当前仍缺安全边际。",
            "- 这次更新最该记住的一句话：中微公司不是不值得看，而是现在买到的更像“高估值弹性”，不是“舒服赔率”。",
        ]
    return [
        "- 数据来源：用户手工提供的市场行情截图",
        "- 数据时间：2026-03-06 15:34:42 北京时间",
        "- 最新市场快照：P=128.95｜PE(TTM)=84.65｜PB=18.91｜52周区间=35.43~151.10",
        "- 本轮重评结论：维持“高波动观察型 / C：边缘跟踪 / 红灯 / 继续等待”。",
        "- 为什么维持：高波动、高不确定性特征没变，而最新估值也没有提供“已经便宜”的证据，所以当前不适合提升观察级别。",
        "- 这次更新最该记住的一句话：长川科技现在的问题不是有没有弹性，而是“高波动 + 不便宜”同时存在。",
    ]


def build_semiconductor_card_md(stock: str, ai_enabled: bool = False) -> str:
    ticker = str(stock).zfill(6)
    spot_quote_map = _load_spot_quote_map([ticker])
    row = build_semiconductor_row(ticker, allow_fetch=False, spot_quote_map=spot_quote_map)

    ai_plain_explainer: Optional[str] = None
    if ai_enabled:
        try:
            from fmvp.llm_local import generate_plain_explainer

            ai_plain_explainer = generate_plain_explainer(
                company_name=row.name,
                price=str(row.price),
                pe_ttm=str(row.pe),
                tag_reason=str(row.tag_reason),
                risk=str(row.risk_tip),
                action_hint=str(row.action_hint),
            )
        except Exception:
            ai_plain_explainer = "（本地模型未启用或生成失败）"

    lines: list[str] = []
    lines.append(f"# {row.stock} {row.name}｜半导体最小单卡 v0")
    lines.append("")
    lines.append("## 1. 先看结论")
    lines.append("")
    lines.append(f"- 总灯：{row.total_light}")
    lines.append(f"- 观察标签：{row.observation_tag}")
    lines.append(f"- 观察优先级：{row.observation_priority}")
    lines.append(f"- 动作建议：{row.action_hint}")
    lines.append(f"- 一句话结论：{row.conclusion}")
    lines.append("")
    lines.append("## 2. 它是什么类型的公司（大白话）")
    lines.append("")
    lines.extend(_card_section_2_lines(ticker))
    lines.append("")
    if ai_enabled:
        lines.append("## AI 大白话解释（本地草稿）")
        lines.append(ai_plain_explainer or "（本地模型未启用或生成失败）")
        lines.append("")
    lines.append("## 3. 当前快照")
    lines.append("")
    lines.append("- 数据来源：fundamentals_mvp 项目内数据层（财务快照 + 行情缓存）")
    lines.append("- 数据时间：报告期=2025-09-30｜项目快照生成时点=本次运行生成卡片时")
    lines.append("")
    lines.append(f"- stock：{row.stock}")
    lines.append(f"- 名称：{row.name}")
    lines.append(f"- 总灯：{row.total_light}")
    lines.append(f"- 观察标签：{row.observation_tag}")
    lines.append(f"- 标签理由：{row.tag_reason}")
    lines.append(f"- 观察优先级：{row.observation_priority}")
    lines.append(f"- 动作建议：{row.action_hint}")
    lines.append(f"- 报告期：{row.report_period}")
    lines.append(f"- P：{row.price}")
    lines.append(f"- PE：{row.pe}")
    lines.append(f"- PS：{row.ps}")
    lines.append(f"- 毛利率：{row.gross_margin}")
    lines.append(f"- 研发费用率：{row.rd_ratio}")
    lines.append(f"- 存货/收入：{row.inventory_to_revenue}")
    lines.append(f"- OCF/净利：{row.ocf_to_net_profit}")
    lines.append(f"- CAPEX/收入：{row.capex_to_revenue}")
    if row.error_hint:
        lines.append(f"- 错误提示：{row.error_hint}")
    lines.append("")
    lines.append("## 本轮重评（结合最新市场快照）")
    lines.append("")
    lines.extend(_card_recheck_lines(ticker))
    lines.append("")
    lines.append(_card_section_4_title(ticker))
    lines.append("")
    lines.extend(_card_section_4_lines(ticker))
    lines.append("")
    lines.append("## 5. 现在最该盯的 4 个信号")
    lines.append("")
    lines.extend(_card_section_5_lines(ticker))
    lines.append("")
    lines.append("## 6. 暂时不做什么")
    lines.append("")
    lines.extend(_card_section_6_lines(ticker))
    lines.append("")
    lines.append("## 7. 下一次更新看什么")
    lines.append("")
    lines.extend(_card_section_7_lines(ticker))
    return "\n".join(lines).strip() + "\n"


def build_semiconductor_deepcard_md(stock: str) -> str:
    ticker = str(stock).zfill(6)
    if ticker != "002371":
        raise ValueError("semiconductor deepcard v1 目前只支持 002371")

    spot_quote_map = _load_spot_quote_map([ticker])
    row = build_semiconductor_row(ticker, allow_fetch=False, spot_quote_map=spot_quote_map)

    lines: list[str] = []
    lines.append(f"# {row.stock} {row.name}｜半导体深卡 v1")
    lines.append("")
    lines.append("## 1. 先看结论")
    lines.append("")
    lines.append(f"- 总灯：{row.total_light}")
    lines.append(f"- 观察标签：{row.observation_tag}")
    lines.append(f"- 观察优先级：{row.observation_priority}")
    lines.append(f"- 动作建议：{row.action_hint}")
    lines.append(f"- 一句话结论：{row.conclusion}")
    lines.append("")
    lines.append("## 2. 它到底靠什么赚钱（大白话）")
    lines.append("")
    lines.append("- 北方华创本质上是在半导体设备链条里赚晶圆厂和产线扩产的钱。\n- 只要下游还在扩设备、补产线、推进国产化，它就有机会靠设备交付和产品线延展去吃订单。\n- 说它是平台型设备公司，是因为它不是只靠一个很窄的小品类吃饭，而是更像多产品线一起发力。\n- 这种平台型公司更值得长期盯，因为行业一有变化，它往往能更早反映景气和资本开支方向。\n- 但平台型也不等于短期没风险，景气转弱、现金流承压、估值太高时，照样会难受。")
    lines.append("")
    lines.append("## 3. 它好好在哪里")
    lines.append("")
    lines.append("- 平台覆盖更广，不是单一环节公司，所以研究时更适合当行业温度计。")
    lines.append("- 龙头辨识度更强，行业边际变化时，它的参考意义比小票更大。")
    lines.append("- 研发费用率还能维持在不低的位置，说明它还在为后续产品线延展投入。")
    lines.append("- 毛利率不差，说明它不是只靠低价换规模，这对长期竞争力更重要。")
    lines.append("- 当前已经进入观察区，说明它至少值得放进前排清单，而不是只边缘跟踪。")
    lines.append("")
    lines.append("## 4. 它坏坏在哪里")
    lines.append("")
    lines.append("- 现金流跟不上利润，这会直接让利润质量打折，短期判断不能太乐观。")
    lines.append("- 存货/收入偏高，说明订单兑现和交付节奏还需要继续盯，不然容易压经营质量。")
    lines.append("- 估值还不算便宜，平台龙头身份并没有自动给出足够安全边际。")
    lines.append("- 景气一旦继续转弱，平台型公司也会被资本开支周期拖累，只是跌法可能更慢一点。")
    lines.append("")
    lines.append("## 5. 哪些指标在支持“好”")
    lines.append("")
    lines.append("- 平台型与竞争力：先看定性，不强行量化；当前更重要的是它能不能继续维持平台参考意义。")
    lines.append(f"- 毛利率：{row.gross_margin}，说明产品结构和议价能力暂时没有明显失守。")
    lines.append(f"- 研发费用率：{row.rd_ratio}，说明公司还在持续投入，这对平台型设备公司很关键。")
    lines.append(f"- 报告期经营表现：报告期 {row.report_period}，至少还在保持能被重点跟踪的经营体量和存在感。")
    lines.append(f"- 估值相对同组位置：PE={row.pe}、PS={row.ps}，虽然不便宜，但也说明市场还在给它较高平台溢价。")
    lines.append("")
    lines.append("## 6. 哪些指标在暴露“坏”")
    lines.append("")
    lines.append(f"- OCF/净利：{row.ocf_to_net_profit}，这是当前最直接的坏信号，说明现金没有很好跟上利润。")
    lines.append(f"- 存货/收入：{row.inventory_to_revenue}，偏高会放大对订单兑现和交付节奏的担心。")
    lines.append(f"- PE / PS：PE={row.pe}、PS={row.ps}，估值仍然不轻，意味着坏消息更容易被放大定价。")
    lines.append(f"- 总灯和动作：总灯={row.total_light}、动作建议={row.action_hint}，说明它虽值得观察，但还没到可以轻松乐观的阶段。")
    lines.append("")
    lines.append("## 7. 当前快照")
    lines.append("")
    lines.append(f"- stock：{row.stock}")
    lines.append(f"- 名称：{row.name}")
    lines.append(f"- 总灯：{row.total_light}")
    lines.append(f"- 观察标签：{row.observation_tag}")
    lines.append(f"- 标签理由：{row.tag_reason}")
    lines.append(f"- 观察优先级：{row.observation_priority}")
    lines.append(f"- 动作建议：{row.action_hint}")
    lines.append(f"- 报告期：{row.report_period}")
    lines.append(f"- P：{row.price}")
    lines.append(f"- PE：{row.pe}")
    lines.append(f"- PS：{row.ps}")
    lines.append(f"- 毛利率：{row.gross_margin}")
    lines.append(f"- 研发费用率：{row.rd_ratio}")
    lines.append(f"- 存货/收入：{row.inventory_to_revenue}")
    lines.append(f"- OCF/净利：{row.ocf_to_net_profit}")
    lines.append(f"- CAPEX/收入：{row.capex_to_revenue}")
    lines.append("")
    lines.append("## 8. 什么时候可以升级观察")
    lines.append("")
    lines.append("- 现金流明显改善，说明利润质量开始更可信，可以更积极看平台价值。")
    lines.append("- 存货/收入回落，说明订单兑现和经营节奏更顺，风险压力在缓解。")
    lines.append("- PE / PS 回到更舒服的位置，说明市场预期降下来，观察价值会更高。")
    lines.append("- 下游资本开支边际改善，说明平台型设备公司的主逻辑重新变顺。")
    lines.append("")
    lines.append("## 9. 什么时候要降级或暂时放弃")
    lines.append("")
    lines.append("- 现金流继续恶化，说明利润质量进一步打折，平台逻辑也要先让位。")
    lines.append("- 存货继续堆高，说明需求兑现和交付节奏可能出了更大问题。")
    lines.append("- 景气转弱但估值不降，说明回撤风险和赔率都不匹配。")
    lines.append("- 关键假设被证伪，比如平台优势没有转成更稳的经营表现，那就要降级观察。")
    lines.append("")
    lines.append("## 10. 下一次更新先看什么")
    lines.append("")
    lines.append("1. 先看经营现金流和利润有没有继续背离")
    lines.append("2. 再看存货和订单兑现节奏有没有改善")
    lines.append("3. 再看 PE / PS 有没有回到更舒服的位置")
    lines.append("4. 最后看下游资本开支景气有没有边际改善")
    lines.append("")
    lines.append("## 11. 暂时不做什么")
    lines.append("")
    lines.append("- 暂时不做完整国产替代大地图。")
    lines.append("- 暂时不做完整竞争格局全拆。")
    lines.append("- 暂时不做 5～10 年长历史复盘。")
    lines.append("- 暂时不做精确估值模型。")
    lines.append("- 暂时不做买点分档精算。")
    return "\n".join(lines).strip() + "\n"


def run_semiconductor_deepcard(
    stock: str,
    obsidian_root: Optional[str] = None,
    obsidian_relpath: Optional[str] = None,
) -> tuple[Path, Path, Optional[Path]]:
    ticker = str(stock).zfill(6)
    name = COMPANY_NAME_MAP.get(ticker, ticker)
    md = build_semiconductor_deepcard_md(ticker)
    marts_path = MARTS_DIR / f"{ticker}_{name}_semiconductor_deepcard.md"
    write_md(marts_path, md, postprocess=False)

    relpath = obsidian_relpath or f"行业/半导体/{ticker}_{name}_深卡.md"
    local_path = Path(relpath)
    wrapped_md = _build_obsidian_card_md(md, ticker)
    write_md(local_path, wrapped_md, postprocess=False)

    vault_out: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".md", delete=False) as tf:
            tf.write(wrapped_md)
            temp_path = Path(tf.name)
        try:
            vault_out = sync_md_to_obsidian(temp_path, rel_dst=relpath, obsidian_root=obsidian_root)
        finally:
            temp_path.unlink(missing_ok=True)
    except Exception:
        vault_out = None

    return marts_path, local_path, vault_out


def run_semiconductor_card(
    stock: str,
    obsidian_root: Optional[str] = None,
    obsidian_relpath: Optional[str] = None,
    ai_enabled: bool = False,
) -> tuple[Path, Path, Optional[Path]]:
    ticker = str(stock).zfill(6)
    name = COMPANY_NAME_MAP.get(ticker, ticker)
    md = build_semiconductor_card_md(ticker, ai_enabled=ai_enabled)
    marts_path = MARTS_DIR / f"{ticker}_{name}_semiconductor_card.md"
    write_md(marts_path, md, postprocess=False)

    relpath = obsidian_relpath or f"行业/半导体/{ticker}_{name}.md"
    local_path = Path(relpath)
    wrapped_md = _build_obsidian_card_md(md, ticker)
    write_md(local_path, wrapped_md, postprocess=False)

    vault_out: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".md", delete=False) as tf:
            tf.write(wrapped_md)
            temp_path = Path(tf.name)
        try:
            vault_out = sync_md_to_obsidian(temp_path, rel_dst=relpath, obsidian_root=obsidian_root)
        finally:
            temp_path.unlink(missing_ok=True)
    except Exception:
        vault_out = None

    return marts_path, local_path, vault_out


def run_semiconductor_summary(
    stocks: list[str],
    obsidian_root: Optional[str] = None,
    obsidian_relpath: str = "行业/半导体/00_行业入口_半导体.md",
) -> tuple[Path, Path, Optional[Path]]:
    md = build_semiconductor_summary_md(stocks)
    summary_path = MARTS_DIR / "semiconductor_summary.md"
    write_md(summary_path, md, postprocess=False)

    wrapped_md = _build_obsidian_entry_md(md)
    local_entry_path = Path(obsidian_relpath)
    write_md(local_entry_path, wrapped_md, postprocess=False)

    vault_out: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".md", delete=False) as tf:
            tf.write(wrapped_md)
            temp_path = Path(tf.name)
        try:
            vault_out = sync_md_to_obsidian(temp_path, rel_dst=obsidian_relpath, obsidian_root=obsidian_root)
        finally:
            temp_path.unlink(missing_ok=True)
    except Exception:
        vault_out = None

    return summary_path, local_entry_path, vault_out
