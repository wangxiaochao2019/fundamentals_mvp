from pathlib import Path
import json
import math

from fmvp.portfolio import load_holdings


def _to_number(value):
    try:
        if value in ("", None):
            return None
        number = float(value)
        if not math.isfinite(number):
            return None
        return number
    except Exception:
        return None


def _fmt_number(value, digits: int = 2) -> str:
    number = _to_number(value)
    if number is None:
        return "暂无"
    text = f"{number:.{digits}f}"
    return text.rstrip("0").rstrip(".")


def _fmt_pct(value) -> str:
    number = _to_number(value)
    if number is None:
        return "暂无"
    return f"{_fmt_number(number)}%"


def _normalize_dividend_yield(value):
    number = _to_number(value)
    if number is None:
        return None
    if abs(number) <= 1:
        return number * 100
    return number


def _load_market_snapshot(stock: str) -> dict:
    path = Path("data/marts") / f"{stock}_market_snapshot.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def build_valuation_status(pe_ttm, dividend_yield) -> tuple[str, str]:
    """
    估值观察层 v1：只用 PE_TTM + 股息率做最小赔率观察。
    """
    pe = _to_number(pe_ttm)
    dy = _normalize_dividend_yield(dividend_yield)
    if pe is None or dy is None:
        return "暂无估值数据", "缺少 PE_TTM 或股息率"
    if pe <= 12 and dy >= 4:
        return "低估观察", "PE_TTM <= 12 且股息率 >= 4%"
    if pe > 25 and dy < 3:
        return "偏贵/暂不追", "PE_TTM > 25 且股息率 < 3%"
    return "正常", "未触发低估或偏贵条件"


def build_valuation_watch() -> str:
    holdings = load_holdings()
    positions = holdings.get("positions", [])
    lines = [
        "# 估值观察层 v1",
        "",
        "| 股票 | 名称 | PE_TTM | 股息率 | 估值状态 | 备注 |",
        "|---|---|---:|---:|---|---|",
    ]
    for p in positions:
        stock = str(p.get("stock", "")).zfill(6)
        name = p.get("name", "")
        market = _load_market_snapshot(stock)
        pe_ttm = market.get("pe_ttm")
        dividend_yield = market.get("dividend_yield_ttm", market.get("dividend_yield"))
        dividend_yield_pct = _normalize_dividend_yield(dividend_yield)
        status, note = build_valuation_status(pe_ttm, dividend_yield)
        lines.append(
            f"| {stock} | {name} | {_fmt_number(pe_ttm)} | {_fmt_pct(dividend_yield_pct)} | {status} | {note} |"
        )
    lines.append("")
    return "\n".join(lines)


def save_valuation_watch() -> Path:
    out_path = Path("data/marts/valuation_watch.md")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(build_valuation_watch(), encoding="utf-8")
    return out_path
