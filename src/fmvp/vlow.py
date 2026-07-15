from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import date
from pathlib import Path
from typing import Optional, Tuple

import json
import pandas as pd
import time
import random

try:
    import akshare as ak
except Exception:  # pragma: no cover
    ak = None


DATA_DIR = Path("data")
MARTS_DIR = DATA_DIR / "marts"


@dataclass
class MarketSnapshot:
    price: float
    pe_ttm: float
    dividend_yield_ttm: float  # decimal, e.g. 0.0552 for 5.52%
    eps_ttm: float
    dividend_ttm: float
    asof: str
    source: str = "manual/unknown"


@dataclass
class VLowResult:
    y_req: float

    price: float
    pe_ttm: float
    dividend_yield_ttm: float
    eps_ttm: float
    dividend_ttm: float
    cash_quality_ttm: Optional[float]  # OCF/NI TTM

    # Anchors
    v_div: float
    v_pe_low: float
    v_pe_high: float
    v_cash_low: float
    v_cash_high: float

    # Final
    v_low_low: float
    v_low_high: float

    # Trade ladder
    buy_1: float
    buy_2: float
    buy_3: float

    created: str


def _to_float(x) -> Optional[float]:
    try:
        if x is None:
            return None
        if isinstance(x, str):
            x = x.replace("%", "").strip()
        return float(x)
    except Exception:
        return None


def _pick_col(df: pd.DataFrame, candidates: list[str]) -> Optional[str]:
    for c in candidates:
        if c in df.columns:
            return c
    return None


def _cache_path(stock_code: str) -> Path:
    return MARTS_DIR / f"{stock_code}_market_snapshot.json"


def save_market_snapshot_cache(stock_code: str, ms: MarketSnapshot) -> Path:
    p = _cache_path(stock_code)
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("w", encoding="utf-8") as f:
        json.dump(asdict(ms), f, ensure_ascii=False, indent=2)
    return p


def load_market_snapshot_cache(stock_code: str) -> Optional[MarketSnapshot]:
    p = _cache_path(stock_code)
    if not p.exists():
        return None
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        # backward compatible: tolerate missing source
        data.setdefault("source", "cache")
        return MarketSnapshot(**data)
    except Exception:
        return None


def _fetch_spot_with_retry(max_retry: int = 3) -> "pd.DataFrame":
    if ak is None:
        raise RuntimeError("akshare is not installed or failed to import.")

    last_err = None
    for i in range(max_retry):
        try:
            return ak.stock_zh_a_spot_em()
        except Exception as e:
            last_err = e
            time.sleep((1.3 ** i) + random.random() * 0.7)
    raise RuntimeError(f"Failed to fetch spot data after {max_retry} retries: {last_err}")


def fetch_market_snapshot_from_akshare(stock_code: str) -> MarketSnapshot:
    df = _fetch_spot_with_retry()

    code_col = _pick_col(df, ["代码", "code", "股票代码"])
    if code_col is None:
        raise RuntimeError("Cannot find stock code column in spot output.")

    row = df.loc[df[code_col].astype(str) == str(stock_code)]
    if row.empty:
        raise RuntimeError(f"Stock {stock_code} not found in spot data. (Maybe not A-share?)")
    r = row.iloc[0]

    price_col = _pick_col(df, ["最新价", "最新", "现价", "price"])
    pe_ttm_col = _pick_col(df, ["市盈率(TTM)", "市盈率TTM", "市盈率-ttm", "pe_ttm", "市盈率"])
    dy_col = _pick_col(df, ["股息率(TTM)", "股息率TTM", "股息率", "dividend_yield", "股息率-ttm"])

    if price_col is None or pe_ttm_col is None or dy_col is None:
        raise RuntimeError(
            "Cannot locate needed columns in spot data.\n"
            f"Columns seen: {list(df.columns)}"
        )

    price = _to_float(r[price_col])
    pe_ttm = _to_float(r[pe_ttm_col])
    dy = _to_float(r[dy_col])

    if price is None or pe_ttm is None or pe_ttm == 0:
        raise RuntimeError(f"Bad market data for {stock_code}: price={price}, pe_ttm={pe_ttm}")

    if dy is None:
        dy = 0.0
    if dy > 1.0:
        dy = dy / 100.0

    eps_ttm = float(price) / float(pe_ttm)
    dividend_ttm = float(price) * float(dy)

    return MarketSnapshot(
        price=float(price),
        pe_ttm=float(pe_ttm),
        dividend_yield_ttm=float(dy),
        eps_ttm=float(eps_ttm),
        dividend_ttm=float(dividend_ttm),
        asof=str(date.today()),
        source="akshare/eastmoney",
    )


def build_market_snapshot_manual(price: float, pe_ttm: float, dy_ttm: float) -> MarketSnapshot:
    dy = float(dy_ttm)
    if dy > 1.0:
        dy = dy / 100.0
    if pe_ttm == 0:
        raise ValueError("pe_ttm cannot be 0")

    eps_ttm = float(price) / float(pe_ttm)
    dividend_ttm = float(price) * float(dy)

    return MarketSnapshot(
        price=float(price),
        pe_ttm=float(pe_ttm),
        dividend_yield_ttm=float(dy),
        eps_ttm=float(eps_ttm),
        dividend_ttm=float(dividend_ttm),
        asof=str(date.today()),
        source="manual",
    )


def fetch_market_snapshot(stock_code: str) -> MarketSnapshot:
    """
    Priority:
      1) AKShare spot -> success => write cache and return
      2) Cache file (data/marts/<code>_market_snapshot.json)
      3) Raise with hint
    """
    try:
        ms = fetch_market_snapshot_from_akshare(stock_code)
        save_market_snapshot_cache(stock_code, ms)
        return ms
    except Exception as e:
        cached = load_market_snapshot_cache(stock_code)
        if cached is not None:
            # mark source
            cached.source = "cache"
            return cached
        raise RuntimeError(
            f"{e}\n\n"
            "Also no cache found. You can use manual override:\n"
            "  fmvp card <STOCK> --name <NAME> --y-req 0.06 --price <P> --pe-ttm <PE> --dy-ttm <DY>\n"
            "After one successful AKShare fetch, cache will be created under data/marts/."
        )


def load_cash_quality_ttm(stock_code: str) -> Optional[float]:
    """
    Read latest metrics parquet and return cash quality proxy.

    Priority:
      1) ocf_to_ni_ttm (if later you add true TTM column)
      2) ocf_to_ni (current marts metrics uses this as the TTM ratio)
    """
    mp = MARTS_DIR / f"{stock_code}_metrics.parquet"
    if not mp.exists():
        return None

    df = pd.read_parquet(mp).sort_values("date")
    candidates = [
        "ocf_to_ni_ttm",
        "ocf_to_ni_TTM",
        "ocf_to_ni_ttm_ratio",
        "ocf_to_ni",
    ]
    for col in candidates:
        if col in df.columns:
            v = df.iloc[-1][col]
            try:
                return float(v)
            except Exception:
                return None
    return None

    df = pd.read_parquet(p).sort_values("date")
    for col in ["ocf_to_ni_ttm", "ocf_to_ni_TTM", "ocf_to_ni_ttm_ratio"]:
        if col in df.columns:
            v = df.iloc[-1][col]
            try:
                return float(v)
            except Exception:
                return None
    return None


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
    return (float(low), float(high))


def compute_vlow(
    stock_code: str,
    y_req: float = 0.06,
    dividend_safety: float = 0.80,
    market_override: Optional[MarketSnapshot] = None,
) -> VLowResult:
    ms = market_override or fetch_market_snapshot(stock_code)
    cashq = load_cash_quality_ttm(stock_code)

    # Dividend anchor
    d_low = dividend_safety * ms.dividend_ttm
    v_div = d_low / y_req if y_req > 0 else 0.0

    # Profit anchor
    eps_factor = _eps_factor_from_cashq(cashq)
    eps_low = eps_factor * ms.eps_ttm

    pe_low, pe_high = _pe_low_band(ms.pe_ttm)
    v_pe_low = eps_low * pe_low
    v_pe_high = eps_low * pe_high

    # Cash anchor
    cash_low, cash_high = _cash_factor_band(cashq)
    v_cash_low = v_pe_low * cash_low
    v_cash_high = v_pe_high * cash_high

    v_low_low = max(v_div, v_cash_low)
    v_low_high = v_cash_high

    buy_1 = v_low_high
    buy_3 = v_low_low
    buy_2 = (buy_1 + buy_3) / 2.0

    def r(x: float) -> float:
        return round(x, 1)

    created = str(date.today())
    return VLowResult(
        y_req=y_req,
        price=ms.price,
        pe_ttm=ms.pe_ttm,
        dividend_yield_ttm=ms.dividend_yield_ttm,
        eps_ttm=ms.eps_ttm,
        dividend_ttm=ms.dividend_ttm,
        cash_quality_ttm=cashq,
        v_div=v_div,
        v_pe_low=v_pe_low,
        v_pe_high=v_pe_high,
        v_cash_low=v_cash_low,
        v_cash_high=v_cash_high,
        v_low_low=v_low_low,
        v_low_high=v_low_high,
        buy_1=r(buy_1),
        buy_2=r(buy_2),
        buy_3=r(buy_3),
        created=created,
    )


def format_trade_discipline_md(stock_code: str, name: str, res: VLowResult) -> str:
    cq = "NA" if res.cash_quality_ttm is None else f"{res.cash_quality_ttm:.2f}"
    dy = f"{res.dividend_yield_ttm*100:.2f}%"
    lines = []
    lines.append("## 交易纪律（自动生成｜V_low + 30/30/40 分批）")
    lines.append(f"- 生成日期：{res.created}｜y_req={res.y_req*100:.0f}%")
    lines.append(f"- 市场快照：P={res.price:.2f}｜PE(TTM)={res.pe_ttm:.2f}｜股息率(TTM)≈{dy}")
    lines.append(f"- 推导：EPS(TTM)≈{res.eps_ttm:.2f}｜股息/股(TTM)≈{res.dividend_ttm:.2f}")
    lines.append(f"- 现金质量：TTM OCF/净利 ≈ {cq}")
    lines.append("")
    lines.append("### V_low（保守价值区间）")
    lines.append(f"- V_low_low：{res.v_low_low:.1f}")
    lines.append(f"- V_low_high：{res.v_low_high:.1f}")
    lines.append("")
    lines.append("### 仓位分层（基于信号灯）")
    lines.append("- 绿灯：允许正常仓位上限（你自己定）")
    lines.append("- 黄灯：只允许小仓位/试错仓")
    lines.append("- 橙灯：不加仓；优先降风险/减仓")
    lines.append("")
    lines.append("### 买入分批（30/30/40）")
    lines.append(f"- 30% 建仓：P ≤ **{res.buy_1:.1f}**")
    lines.append(f"- 30% 加仓：P ≤ **{res.buy_2:.1f}**")
    lines.append(f"- 40% 重仓档：P ≤ **{res.buy_3:.1f}**（且信号不恶化）")
    lines.append("")
    lines.append("### 卖出/减仓（只用三类理由）")
    lines.append("- 到价卖：达到你设定的 V_high（乐观价值）→ 分批减仓回到中性")
    lines.append("- 证伪卖：现金质量显著走弱 / 预收连续下台阶 / 费用率异常跳升且回款走弱 → 降仓或退出")
    lines.append("- 机会成本卖：更高赔率机会出现时，优先卖“更贵、更弱信号”的那只")
    lines.append("")
    return "\n".join(lines)
