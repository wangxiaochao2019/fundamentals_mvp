from pathlib import Path
import json
import math


def _total_light_fallback(stock: str) -> str:
    ticker = str(stock).zfill(6)
    if ticker in {"000333", "600690", "000651"}:
        return "未知"
    if ticker == "600900":
        return "观察（公用事业核心经营量/电价/来水数据待接入）"
    return "暂缺"


def _is_missing_total_light(value: str) -> bool:
    value = str(value or "").strip()
    return not value or value == "NA" or value.startswith("NA（")


def _format_total_light_change(old: str, new: str, stock: str) -> str:
    old = str(old or "").strip()
    new = str(new or "").strip()
    fallback = _total_light_fallback(stock)
    old_missing = _is_missing_total_light(old)
    new_missing = _is_missing_total_light(new)
    if old_missing and new_missing:
        return fallback
    if old_missing and not new_missing:
        return new
    if not old_missing and new_missing:
        return fallback
    if old == new:
        return old
    return f"{old} → {new}"


def _to_float(value):
    if value in (None, ""):
        return None
    try:
        number = float(value)
    except Exception:
        return None
    if not math.isfinite(number):
        return None
    return number


def _pct_value(value, *, market_percent: bool = False):
    number = _to_float(value)
    if number is None:
        return None
    if market_percent and abs(number) > 1:
        return number
    return number * 100


def _fmt_pct(value, *, market_percent: bool = False) -> str:
    pct = _pct_value(value, market_percent=market_percent)
    if pct is None:
        return "暂缺"
    return f"{pct:.1f}%"


def _fmt_pct_delta(old, new, *, market_percent: bool = False) -> str:
    old_pct = _pct_value(old, market_percent=market_percent)
    new_pct = _pct_value(new, market_percent=market_percent)
    if old_pct is None or new_pct is None:
        return "暂缺"
    return f"{new_pct - old_pct:+.1f}pct"


def _fmt_yi(value) -> str:
    number = _to_float(value)
    if number is None:
        return "暂缺"
    return f"{number / 1e8:.2f}亿"


def _fmt_yi_delta(old, new) -> str:
    old_number = _to_float(old)
    new_number = _to_float(new)
    if old_number is None or new_number is None:
        return "暂缺"
    return f"{(new_number - old_number) / 1e8:+.2f}亿"


def _interpret_pct(label: str, old, new, *, market_percent: bool = False) -> str:
    old_pct = _pct_value(old, market_percent=market_percent)
    new_pct = _pct_value(new, market_percent=market_percent)
    if old_pct is None or new_pct is None:
        return "暂无可比基准"
    delta = new_pct - old_pct
    if abs(delta) < 0.05:
        stable = {
            "OCF/净利": "现金质量基本稳定",
            "FCF/净利": "自由现金流基本稳定",
            "CAPEX/收入": "资本开支压力基本稳定",
            "资产负债率": "杠杆基本稳定",
            "股息率": "分红吸引力基本稳定",
            "估算分红率": "分红压力基本稳定",
        }
        return stable.get(label, "基本稳定")
    if label == "OCF/净利":
        return "现金质量改善" if delta > 0 else "现金质量走弱"
    if label == "FCF/净利":
        return "自由现金流改善" if delta > 0 else "自由现金流走弱"
    if label == "CAPEX/收入":
        return "资本开支压力下降" if delta < 0 else "资本开支压力上升"
    if label == "资产负债率":
        return "杠杆下降" if delta < 0 else "杠杆上升"
    if label == "股息率":
        return "分红吸引力上升" if delta > 0 else "分红吸引力下降"
    if label == "估算分红率":
        return "分红压力上升" if delta > 0 else "分红压力下降"
    return "变化待解读"


def _interpret_money(label: str, old, new) -> str:
    old_number = _to_float(old)
    new_number = _to_float(new)
    if old_number is None or new_number is None:
        return "暂无可比基准"
    delta = new_number - old_number
    if abs(delta) < 1e6:
        return "债务成本基本稳定" if label == "利息费用" else "净债务基本稳定"
    if label == "利息费用":
        return "债务成本上升" if delta > 0 else "债务成本下降"
    if label == "净现金":
        return "净现金改善" if delta > 0 else "净现金走弱"
    return "变化待解读"


def _ttm_sum(df, col: str):
    if col not in df.columns:
        return None
    d = df.dropna(subset=["date"]).sort_values("date") if "date" in df.columns else df
    w = d.tail(4)
    if len(w) < 4:
        return None
    return w[col].sum()


def _ttm_ratio(df, num_col: str, den_col: str):
    num = _ttm_sum(df, num_col)
    den = _ttm_sum(df, den_col)
    try:
        if num is None or den is None or float(den) == 0:
            return None
        return float(num) / float(den)
    except Exception:
        return None


def _current_utilities_fields(stock: str) -> dict:
    ticker = str(stock).zfill(6)
    if ticker != "600900":
        return {}
    try:
        import pandas as pd

        fields = {}
        metrics_path = Path(f"data/marts/{ticker}_metrics.parquet")
        if metrics_path.exists():
            m = pd.read_parquet(metrics_path)
            if not m.empty:
                m = m.sort_values("date") if "date" in m.columns else m
                last = m.iloc[-1]
                fields["ocf_to_np_ttm"] = _ttm_ratio(m, "ocf", "net_income")
                fields["fcf_to_np"] = _ttm_ratio(m, "fcf", "net_income")
                fields["capex_to_revenue"] = _ttm_ratio(m, "capex", "revenue")
                fields["interest_expense"] = last.get("fin_expense") if "fin_expense" in m.columns else None
                fields["net_cash"] = last.get("net_cash") if "net_cash" in m.columns else None

        balance_path = Path(f"data/std/{ticker}_balance_std.parquet")
        if balance_path.exists():
            bal = pd.read_parquet(balance_path)
            if not bal.empty:
                bal = bal.sort_values("date") if "date" in bal.columns else bal
                row = bal.iloc[-1]
                total_liabilities = row.get("total_liabilities") if "total_liabilities" in bal.columns else None
                total_assets = row.get("total_assets") if "total_assets" in bal.columns else None
                try:
                    if total_liabilities is not None and total_assets is not None and float(total_assets) != 0:
                        fields["debt_to_asset"] = float(total_liabilities) / float(total_assets)
                except Exception:
                    pass

        market_path = Path(f"data/marts/{ticker}_market_snapshot.json")
        if market_path.exists():
            market = json.loads(market_path.read_text(encoding="utf-8"))
            dividend_yield = _to_float(market.get("dividend_yield_ttm", market.get("dividend_yield")))
            pe_ttm = _to_float(market.get("pe_ttm"))
            if dividend_yield is not None:
                fields["dividend_yield_ttm"] = dividend_yield
            if dividend_yield is not None and pe_ttm is not None:
                dividend_yield_ratio = dividend_yield / 100 if abs(dividend_yield) > 1 else dividend_yield
                fields["estimated_payout_ratio"] = dividend_yield_ratio * pe_ttm

        return {k: v for k, v in fields.items() if _to_float(v) is not None}
    except Exception:
        return {}


def _build_utilities_diff_table(prev_data: dict, latest_data: dict, stock: str) -> str:
    current = _current_utilities_fields(stock)
    latest = dict(latest_data)
    for key, value in current.items():
        latest.setdefault(key, value)

    def get_value(data: dict, key: str, aliases: list[str] | None = None):
        aliases = aliases or []
        for candidate in [key] + aliases:
            value = data.get(candidate, "")
            if _to_float(value) is not None:
                return value
        return ""

    pct_fields = [
        ("OCF/净利", "ocf_to_np_ttm", ["ocf_netprofit_ttm"], False),
        ("FCF/净利", "fcf_to_np", [], False),
        ("CAPEX/收入", "capex_to_revenue", [], False),
        ("资产负债率", "debt_to_asset", [], False),
        ("股息率", "dividend_yield_ttm", ["dividend_yield"], True),
        ("估算分红率", "estimated_payout_ratio", [], False),
    ]
    money_fields = [
        ("利息费用", "interest_expense", []),
        ("净现金", "net_cash", []),
    ]
    lines = [
        "### 公用事业核心变化（utilities_diff_v0）",
        "",
        "| 指标 | 上次 | 本次 | 变化 | 初步解读 |",
        "|---|---:|---:|---:|---|",
    ]
    for label, key, aliases, market_percent in pct_fields:
        old = get_value(prev_data, key, aliases)
        new = get_value(latest, key, aliases)
        lines.append(
            f"| {label} | {_fmt_pct(old, market_percent=market_percent)} | "
            f"{_fmt_pct(new, market_percent=market_percent)} | "
            f"{_fmt_pct_delta(old, new, market_percent=market_percent)} | "
            f"{_interpret_pct(label, old, new, market_percent=market_percent)} |"
        )
    for label, key, aliases in money_fields:
        old = get_value(prev_data, key, aliases)
        new = get_value(latest, key, aliases)
        lines.append(
            f"| {label} | {_fmt_yi(old)} | {_fmt_yi(new)} | "
            f"{_fmt_yi_delta(old, new)} | {_interpret_money(label, old, new)} |"
        )
    lines.append("")
    return "\n".join(lines)


def compare_latest(stock: str):
    base_dir = Path("data/history") / stock
    if not base_dir.exists():
        print("[diff] no history found")
        return
    files = sorted(base_dir.glob("*.json"))
    if len(files) < 2:
        print("[diff] not enough history to compare")
        return
    latest = files[-1]
    prev = files[-2]
    with open(latest, "r", encoding="utf-8") as f:
        latest_data = json.load(f)
    with open(prev, "r", encoding="utf-8") as f:
        prev_data = json.load(f)
    print(f"[diff] comparing {prev.name} → {latest.name}")
    fields = ["report_date", "total_light", "price", "pe_ttm", "dividend_yield"]
    for field in fields:
        old = prev_data.get(field, "")
        new = latest_data.get(field, "")
        if old == new:
            print(f"{field}: = {new}")
        else:
            print(f"{field}: {old} → {new}")


def build_scorecard_diff_block(stock: str) -> str:
    """
    生成可插入 scorecard 的历史变化模块。
    v1 只输出 report_date / total_light。
    """
    base_dir = Path("data/history") / stock
    if not base_dir.exists():
        return "## 信号变化（历史快照 diff）\n\n- 暂无历史快照，无法对比。\n"
    files = sorted(base_dir.glob("*.json"))
    if len(files) < 2:
        return "## 信号变化（历史快照 diff）\n\n- 历史快照不足两条，暂无法对比。\n"
    latest = files[-1]
    prev = files[-2]
    with open(latest, "r", encoding="utf-8") as f:
        latest_data = json.load(f)
    with open(prev, "r", encoding="utf-8") as f:
        prev_data = json.load(f)
    old_report_date = prev_data.get("report_date", "")
    new_report_date = latest_data.get("report_date", "")
    old_total_light = prev_data.get("total_light", "")
    new_total_light = latest_data.get("total_light", "")
    lines = [
        "## 信号变化（历史快照 diff）",
        "",
        f"- 对比快照：{prev.name} → {latest.name}",
        f"- 报告期：{old_report_date} → {new_report_date}",
        f"- 总灯：{_format_total_light_change(old_total_light, new_total_light, stock)}",
        ""
    ]
    if str(stock).zfill(6) == "600900":
        lines.append(_build_utilities_diff_table(prev_data, latest_data, stock))
    return "\n".join(lines)
