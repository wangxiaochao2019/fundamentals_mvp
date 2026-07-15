from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Optional

import pandas as pd

from fmvp.manual_inputs import load_manual_inputs_snapshot


MARTS_DIR = Path("data") / "marts"
STD_DIR = Path("data") / "std"
SUPPORTED_WATCHES = {
    "002270": "华明装备",
    "688676": "金盘科技",
}


def _number(value: object) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return number


def _safe_div(numerator: object, denominator: object) -> Optional[float]:
    num = _number(numerator)
    den = _number(denominator)
    if num is None or den is None or den == 0:
        return None
    return num / den


def _fmt_number(value: object, digits: int = 2) -> str:
    number = _number(value)
    if number is None:
        return "暂缺"
    return f"{number:.{digits}f}"


def _fmt_amount(value: object) -> str:
    number = _number(value)
    if number is None:
        return "暂缺"
    return f"{number / 1e8:.2f}亿"


def _fmt_pct(value: object) -> str:
    number = _number(value)
    if number is None:
        return "暂缺"
    return f"{number * 100:.1f}%"


def _fmt_dividend_yield(value: object) -> str:
    number = _number(value)
    if number is None:
        return "暂缺"
    if abs(number) <= 1:
        number *= 100
    return f"{number:.2f}%"


def _fmt_date(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return "暂缺"
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        return text
    return str(parsed.date())


def _load_json(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _load_metrics(stock: str) -> pd.DataFrame:
    metrics_path = MARTS_DIR / f"{stock}_metrics.parquet"
    balance_path = STD_DIR / f"{stock}_balance_std.parquet"
    if not metrics_path.exists():
        return pd.DataFrame()
    try:
        metrics = pd.read_parquet(metrics_path).copy()
    except Exception:
        return pd.DataFrame()
    metrics["_sort_date"] = pd.to_datetime(metrics.get("date"), errors="coerce")
    if balance_path.exists():
        try:
            balance = pd.read_parquet(balance_path)
            balance = balance[["date", "total_assets", "total_liabilities"]].copy()
            metrics = metrics.merge(balance, on="date", how="left")
        except Exception:
            pass
    return metrics.sort_values("_sort_date").tail(2)


def _latest_quality(stock: str) -> dict[str, str]:
    metrics = _load_metrics(stock)
    if metrics.empty:
        return {
            "date": "暂缺",
            "roe": "暂缺",
            "gross_margin": "暂缺",
            "net_margin": "暂缺",
            "ocf_to_profit": "暂缺",
            "debt_to_asset": "暂缺",
            "ar_change": "暂缺",
            "inventory_change": "暂缺",
        }

    latest = metrics.iloc[-1]
    prior = metrics.iloc[-2] if len(metrics) > 1 else None
    revenue = latest.get("revenue_q", latest.get("revenue"))
    cogs = latest.get("cogs_q", latest.get("cogs"))
    net_income = latest.get("net_income_q", latest.get("net_income"))
    gross_margin = _safe_div((_number(revenue) or 0) - (_number(cogs) or 0), revenue)
    net_margin = _safe_div(net_income, revenue)
    roe = _safe_div(latest.get("net_income_ttm"), latest.get("equity"))
    debt_to_asset = _safe_div(latest.get("total_liabilities"), latest.get("total_assets"))

    def trend(field: str) -> str:
        latest_text = _fmt_amount(latest.get(field))
        if prior is None:
            return latest_text
        prior_text = _fmt_amount(prior.get(field))
        if latest_text == "暂缺" or prior_text == "暂缺":
            return "暂缺"
        return f"{prior_text} -> {latest_text}"

    return {
        "date": _fmt_date(latest.get("date")),
        "roe": _fmt_pct(roe),
        "gross_margin": _fmt_pct(gross_margin),
        "net_margin": _fmt_pct(net_margin),
        "ocf_to_profit": _fmt_pct(latest.get("ocf_to_ni_ttm")),
        "debt_to_asset": _fmt_pct(debt_to_asset),
        "ar_change": trend("ar"),
        "inventory_change": trend("inventory"),
    }


def _manual_cell(row: dict[str, str], field: str) -> str:
    text = str(row.get(field, "") or "").strip()
    return (text or "暂缺").replace("|", "/")


def _manual_table(
    rows: list[dict[str, str]],
    columns: list[tuple[str, str]],
    empty_message: str,
) -> list[str]:
    if not rows:
        return [f"- {empty_message}", ""]
    lines = [
        "| " + " | ".join(label for _, label in columns) + " |",
        "|" + "|".join("---" for _ in columns) + "|",
    ]
    for row in rows:
        cells = [_manual_cell(row, field) for field, _ in columns]
        lines.append("| " + " | ".join(cells) + " |")
    lines.append("")
    return lines


def build_asset_valuation_watch(stock: str = "002270", name: str = "华明装备") -> str:
    """
    生成单股估值与跟踪层 v1。
    当前最小版本支持 002270 华明装备。
    """
    ticker = str(stock).zfill(6)
    if ticker not in SUPPORTED_WATCHES:
        supported = "、".join(f"{code} {company}" for code, company in SUPPORTED_WATCHES.items())
        raise ValueError(f"asset valuation watch v1 目前只支持 {supported}")

    company = name or SUPPORTED_WATCHES[ticker]
    market = _load_json(MARTS_DIR / f"{ticker}_market_snapshot.json")
    quality = _latest_quality(ticker)
    manual = load_manual_inputs_snapshot(ticker)
    if ticker == "688676":
        return _build_jinpan_valuation_watch(ticker, company, market, quality, manual)
    lines = [
        f"# {ticker} {company}｜估值与跟踪层 v1",
        "",
        "## 0. 一句话结论",
        "",
        "- 华明装备值得进入估值跟踪层：它在电力设备链中业务聚焦，适合作为细分硬资产样本继续验证。",
        "- 当前核心矛盾不是 AI 标签，而是分接开关成长、海外兑现、现金流质量和估值约束能否同时成立。",
        "- 本地估值快照显示 PE_TTM 已不低，成长预期可能已被部分反映，需要防止只因电力设备叙事升级研究动作。",
        "- 当前动作：进入候选池观察。",
        "- 这不是买入动作，而是进入更深一层的估值、现金流、订单和价格跟踪。",
        "",
        "## 1. 当前估值快照",
        "",
        "- 数据来源：本地已有 `data/marts/002270_market_snapshot.json`；缺失字段显示为 `暂缺`。",
        "",
        "| 指标 | 数值 |",
        "|---|---:|",
        f"| 最新价格 | {_fmt_number(market.get('price'))} |",
        f"| 总市值 | {_fmt_amount(market.get('market_cap', market.get('total_market_cap')))} |",
        f"| PE_TTM | {_fmt_number(market.get('pe_ttm'))} |",
        f"| PB | {_fmt_number(market.get('pb'))} |",
        f"| 股息率 | {_fmt_dividend_yield(market.get('dividend_yield_ttm', market.get('dividend_yield')))} |",
        f"| 近一年涨跌幅 | {_fmt_pct(market.get('one_year_return', market.get('return_1y')))} |",
        f"| 数据日期 | {_fmt_date(market.get('asof', market.get('created_at')))} |",
        f"| 数据源标记 | {_fmt_date(market.get('source'))} |",
        "",
        "## 2. 质量与估值匹配",
        "",
        f"- 财务初筛报告期：{quality['date']}。",
        "",
        "| 质量信号 | 当前值 |",
        "|---|---:|",
        f"| ROE（TTM净利 / 最新权益，初筛） | {quality['roe']} |",
        f"| 毛利率（最近单季） | {quality['gross_margin']} |",
        f"| 净利率（最近单季） | {quality['net_margin']} |",
        f"| 经营现金流 / 归母净利润（TTM） | {quality['ocf_to_profit']} |",
        f"| 资产负债率 | {quality['debt_to_asset']} |",
        f"| 应收账款变化（上期 -> 本期） | {quality['ar_change']} |",
        f"| 存货变化（上期 -> 本期） | {quality['inventory_change']} |",
        "",
        "- 当前估值需要由分接开关主业增长、海外增量、稳定毛利率和现金流覆盖利润共同支撑。",
        "- 若经营现金流持续接近或超过利润、应收和存货不过度扩张、毛利率不明显下滑，估值合理性更容易继续验证。",
        "- 若收入叙事升温但应收、存货和估值同步上行，现金流转弱或毛利率下滑，则当前估值可能偏贵。",
        "",
        "## 3. 核心跟踪信号",
        "",
        "1. 分接开关主业收入增速。",
        "2. 海外收入占比与增速。",
        "3. 毛利率趋势。",
        "4. 经营现金流 / 归母净利润。",
        "5. 应收账款增速是否快于收入。",
        "6. 存货变化与交付节奏。",
        "7. 电网投资与变压器需求。",
        "8. 订单或在手订单线索。",
        "9. PE_TTM / 股息率变化。",
        "10. 与许继电气、平高电气的横向比较。",
        "",
        "## 4. 升级 / 降级条件",
        "",
        "### 升级条件",
        "",
        "- 收入和归母净利润继续稳健增长。",
        "- 经营现金流持续接近或超过归母净利润。",
        "- 毛利率保持稳定或提升。",
        "- 海外收入持续增长且没有明显回款恶化。",
        "- 估值回落到更有安全边际的位置。",
        "- 分接开关产品与订单线索继续验证竞争壁垒。",
        "",
        "### 降级条件",
        "",
        "- 应收账款明显快于收入增长。",
        "- 经营现金流明显弱于净利润。",
        "- 毛利率连续下滑。",
        "- 海外增长失速。",
        "- 估值继续上行但基本面没有同步改善。",
        "- AI 电力叙事过度透支。",
        "",
        "## 5. 价格与仓位纪律",
        "",
        "- 不因 AI 叙事追高。",
        "- 不因短期上涨修改买入理由。",
        "- 不在估值、现金流、增长假设未验证前重仓。",
        "- 如果进入观察，只能小仓位或模拟跟踪。",
        "- 真正买入前必须进入 decision_log 审查。",
        "",
        "## 6. 当前研究动作",
        "",
        "- 当前动作：进入候选池观察",
        "- 理由：华明装备已具备继续跟踪的细分资产研究价值，但下一层要先补估值分位、产品拆分、海外兑现、订单和现金流证据。",
        "- 该动作不是买入评级，只是 Investor OS 的候选池研究动作。",
        "",
        "## 7. 下一步补数清单",
        "",
        "1. 最近三年分产品收入。",
        "2. 最近三年海外收入。",
        "3. 最近三年毛利率拆分。",
        "4. 最近三年经营现金流 / 归母净利润。",
        "5. 应收账款周转。",
        "6. 存货周转。",
        "7. PE_TTM 历史分位。",
        "8. 股息率历史分位。",
        "9. 订单 / 中标 / 海外合同线索。",
        "10. 与许继电气、平高电气估值对比。",
        "",
        "## 8. P1 手工补数状态",
        "",
        f"- 数据源模式：{manual['mode']}",
        f"- 当前手工补数状态：{manual['status']}",
        f"- 暂缺字段数：{manual['pending']}",
        f"- 检查报告：`{manual['report_path']}`",
        "",
        "## 9. 三年分产品收入与毛利率",
        "",
    ]
    lines.extend(_manual_table(
        manual["rows"].get("product_revenue", []),
        [
            ("year", "年份"),
            ("product", "产品"),
            ("revenue", "收入"),
            ("gross_margin", "毛利率"),
            ("source", "来源"),
            ("note", "备注"),
        ],
        "分产品收入 CSV 暂缺。",
    ))
    lines.extend([
        "## 10. 三年海外收入与占比",
        "",
    ])
    lines.extend(_manual_table(
        manual["rows"].get("overseas_revenue", []),
        [
            ("year", "年份"),
            ("overseas_revenue", "海外收入"),
            ("total_revenue", "总收入"),
            ("overseas_ratio", "海外占比"),
            ("yoy_growth", "同比增速"),
            ("source", "来源"),
            ("note", "备注"),
        ],
        "海外收入 CSV 暂缺。",
    ))
    return "\n".join(lines)


def _build_jinpan_valuation_watch(
    ticker: str,
    company: str,
    market: dict,
    quality: dict[str, str],
    manual: dict,
) -> str:
    lines = [
        f"# {ticker} {company}｜估值与跟踪层 v1",
        "",
        "## 0. 一句话结论",
        "",
        "- 金盘科技当前不进入候选池，先停留在待补数观察。",
        "- PE_TTM 69.87 偏高，需要更强的基本面验证来支撑后续研究升级。",
        "- 股息率 1.17% 对安全边际约束有限，不能替代估值历史分位判断。",
        "- TTM OCF/归母净利润 45.0%，现金流质量需要重点验证。",
        "- 当前动作：待补数观察。",
        "",
        "## 1. 当前估值快照",
        "",
        f"- 数据来源：本地已有 `data/marts/{ticker}_market_snapshot.json`；缺失字段显示为 `暂缺`。",
        "",
        "| 指标 | 数值 |",
        "|---|---:|",
        f"| 最新价格 | {_fmt_number(market.get('price'))} |",
        f"| PE_TTM | {_fmt_number(market.get('pe_ttm'))} |",
        f"| PB | {_fmt_number(market.get('pb'))} |",
        f"| 股息率 | {_fmt_dividend_yield(market.get('dividend_yield_ttm', market.get('dividend_yield')))} |",
        f"| 数据日期 | {_fmt_date(market.get('asof', market.get('created_at')))} |",
        f"| 数据来源 | {_fmt_date(market.get('source'))} |",
        "",
        "## 2. 质量与估值匹配",
        "",
        f"- 财务初筛报告期：{quality['date']}。",
        "",
        "| 质量信号 | 当前值 |",
        "|---|---:|",
        f"| ROE（TTM净利 / 最新权益，初筛） | {quality['roe']} |",
        f"| 毛利率（最近单季） | {quality['gross_margin']} |",
        f"| 净利率（最近单季） | {quality['net_margin']} |",
        f"| TTM OCF/归母净利润 | {quality['ocf_to_profit']} |",
        f"| 资产负债率 | {quality['debt_to_asset']} |",
        f"| 应收账款变化（上期 -> 本期） | {quality['ar_change']} |",
        f"| 存货变化（上期 -> 本期） | {quality['inventory_change']} |",
        "",
        "- 高 PE 需要高增长、高毛利稳定、现金流改善共同支撑。",
        "- 目前现金流质量不足以直接支持候选池结论，必须继续验证应收、存货和利润含现金量。",
        "- 如果数据中心订单、海外收入和变压器系列质量不能同步兑现，估值约束应优先于主题叙事。",
        "",
        "## 3. P1 手工补数状态",
        "",
        f"- 数据源模式：{manual['mode']}",
        f"- 当前手工补数状态：{manual['status']}",
        f"- 暂缺字段数：{manual['pending']}",
        f"- 检查报告：`{manual['report_path']}`",
        "",
        "## 4. 三年分产品收入与毛利率",
        "",
    ]
    lines.extend(_manual_table(
        manual["rows"].get("product_revenue", []),
        [
            ("year", "年份"),
            ("product", "产品"),
            ("revenue", "收入"),
            ("gross_margin", "毛利率"),
            ("source", "来源"),
            ("note", "备注"),
        ],
        "分产品收入 CSV 暂缺。",
    ))
    lines.extend([
        "## 5. 三年海外收入与占比",
        "",
    ])
    lines.extend(_manual_table(
        manual["rows"].get("overseas_revenue", []),
        [
            ("year", "年份"),
            ("overseas_revenue", "海外收入"),
            ("total_revenue", "总收入"),
            ("overseas_ratio", "海外占比"),
            ("yoy_growth", "同比增速"),
            ("source", "来源"),
            ("note", "备注"),
        ],
        "海外收入 CSV 暂缺。",
    ))
    lines.extend([
        "## 6. 核心跟踪信号",
        "",
        "1. 数据中心订单是否持续。",
        "2. 变压器系列收入和毛利率。",
        "3. 成套系列收入和毛利率。",
        "4. 储能系列毛利率是否继续下滑。",
        "5. 海外收入占比与增速。",
        "6. 经营现金流 / 归母净利润是否改善。",
        "7. 应收账款增速是否快于收入。",
        "8. 存货变化与订单节奏。",
        "9. PE_TTM / PB / 股息率。",
        "10. 估值历史分位。",
        "",
        "## 7. 当前动作",
        "",
        "- 当前动作：待补数观察",
        "- 理由：金盘暂不进入 candidate-watch，不写 decision_log；需要先补估值分位、现金流和数据中心订单质量。",
        "- 这不是买入或建仓建议，只是 Investor OS 当前研究动作。",
        f"- 估值历史分位 v1：`data/marts/{ticker}_{company}_valuation_percentile.md`",
        "",
    ])
    return "\n".join(lines)


def save_asset_valuation_watch(stock: str = "002270", name: str = "华明装备") -> Path:
    ticker = str(stock).zfill(6)
    company = name or SUPPORTED_WATCHES.get(ticker, ticker)
    out_path = MARTS_DIR / f"{ticker}_{company}_valuation_watch.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(build_asset_valuation_watch(ticker, company), encoding="utf-8")
    return out_path
