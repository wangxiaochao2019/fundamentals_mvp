from __future__ import annotations

import csv
import json
import math
from pathlib import Path
from statistics import median

from fmvp.valuation_watch import (
    MARTS_DIR,
    SUPPORTED_WATCHES,
    _fmt_date,
    _fmt_dividend_yield,
    _fmt_number,
    _load_json,
)


SUPPORTED_PERCENTILES = {
    "002270": SUPPORTED_WATCHES["002270"],
    "688676": SUPPORTED_WATCHES["688676"],
}
HISTORY_DIR = Path("data") / "history"
MANUAL_DIR = Path("data") / "manual"
MIN_HISTORY_SAMPLES = 5


def _text(value: object) -> str:
    return str(value or "").strip()


def _number(value: object) -> float | None:
    text = _text(value).replace("%", "").replace(",", "")
    if not text or text == "暂缺":
        return None
    try:
        value_num = float(text)
    except (TypeError, ValueError):
        return None
    if math.isnan(value_num) or math.isinf(value_num):
        return None
    return value_num


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    except Exception:
        return []


def _read_history_rows(stock: str) -> list[dict]:
    rows = []
    for path in sorted((HISTORY_DIR / stock).glob("*.json")):
        try:
            rows.append(json.loads(path.read_text(encoding="utf-8")))
        except Exception:
            pass
    return rows


def _history_values(rows: list[dict], field: str) -> list[float]:
    values = []
    for row in rows:
        value = _number(row.get(field))
        if value is not None:
            values.append(value)
    return values


def _manual_values(rows: list[dict[str, str]], field: str) -> list[float]:
    values = []
    for row in rows:
        value = _number(row.get(field))
        if value is not None:
            values.append(value)
    return values


def _percentile(values: list[float], current: float) -> str:
    if len(values) < MIN_HISTORY_SAMPLES:
        return "暂缺"
    rank = sum(1 for value in values if value <= current) / len(values)
    return f"{rank * 100:.1f}%"


def _sample_mid(values: list[float], fmt: str) -> str:
    if len(values) < MIN_HISTORY_SAMPLES:
        return "暂缺"
    return fmt.format(median(values))


def _exists_text(path: Path) -> str:
    return "是" if path.exists() else "否"


def build_valuation_percentile(stock: str = "002270", name: str = "华明装备") -> str:
    """
    生成估值历史分位 v1，并只使用本地数据。
    """
    ticker = str(stock).zfill(6)
    if ticker not in SUPPORTED_PERCENTILES:
        supported = "、".join(f"{code} {company}" for code, company in SUPPORTED_PERCENTILES.items())
        raise ValueError(f"valuation percentile v1 目前只支持 {supported}")

    company = name or SUPPORTED_PERCENTILES[ticker]
    market_path = MARTS_DIR / f"{ticker}_market_snapshot.json"
    mart_history_path = MARTS_DIR / f"{ticker}_valuation_history.csv"
    manual_history_path = MANUAL_DIR / f"{ticker}_valuation_history.csv"
    market = _load_json(market_path)
    manual_rows = _read_csv_rows(manual_history_path)
    snapshot_rows = _read_history_rows(ticker)

    manual_pe = _manual_values(manual_rows, "pe_ttm")
    manual_pb = _manual_values(manual_rows, "pb")
    manual_dy = _manual_values(manual_rows, "dividend_yield")
    history_pe = _history_values(snapshot_rows, "pe_ttm")
    history_dy = _history_values(snapshot_rows, "dividend_yield")
    pe_samples = manual_pe + history_pe
    pb_samples = manual_pb
    dy_samples = manual_dy + history_dy

    price = _fmt_number(market.get("price"))
    pe_ttm = _fmt_number(market.get("pe_ttm"))
    pb = _fmt_number(market.get("pb"))
    dividend_yield = _fmt_dividend_yield(market.get("dividend_yield_ttm", market.get("dividend_yield")))
    data_sufficient = all(len(values) >= MIN_HISTORY_SAMPLES for values in [pe_samples, pb_samples, dy_samples])
    if ticker == "688676":
        conclusion_lines = [
            f"- 当前 PE_TTM {pe_ttm}。",
            f"- 当前股息率为 {dividend_yield}。",
            "- 当前金盘估值压力明显高于华明，但是否“贵”仍需要历史分位验证。",
            f"- 本地历史数据{'已足够' if data_sufficient else '不足'}计算完整估值分位。"
            + (" 当前不能判断真实历史分位。" if not data_sufficient else ""),
            "- 当前不进入 candidate-watch，不写 decision_log。",
        ]
        impact_lines = [
            "- 如果 PE 分位偏高，金盘不能进入候选池。",
            "- 如果股息率分位偏低，安全边际不足。",
            "- 如果历史分位暂缺，不能用“便宜”作为理由。",
            "- 金盘当前仍是待补数观察，不进入 candidate-watch。",
            "- 当前不写 decision_log。",
        ]
        next_lines = [
            "1. 补 3-5 年 PE_TTM 历史序列。",
            "2. 补 PB 历史序列。",
            "3. 补股息率历史序列。",
            "4. 补每日或每月估值快照样本。",
            "5. 补数据中心订单质量。",
            "6. 补经营现金流与应收账款趋势。",
        ]
        impact_title = "## 4. 对金盘观察层判断的影响"
    else:
        conclusion_lines = [
            f"- 当前 PE_TTM {pe_ttm}。",
            f"- 当前股息率为 {dividend_yield}。",
            f"- 本地历史数据{'已足够' if data_sufficient else '不足'}计算完整估值分位。",
            "- 当前不能判断“贵/便宜”，除非补齐可比 PE、PB 和股息率历史序列。"
            if not data_sufficient
            else "- 当前可先用本地样本分位作估值观察，不替代后续深度估值。",
        ]
        impact_lines = [
            "- 如果 PE 分位偏高，则只能继续观察，不能进入买入决策。",
            "- 如果股息率分位偏高，说明股息率有一定吸引力，但仍要结合现金流和分红持续性。",
            "- 当前若历史分位暂缺，则不能用“便宜”作为理由。",
            "- 华明当前仍是候选池观察，不进入 decision_log 买入审查。",
        ]
        next_lines = [
            "1. 补 3-5 年 PE_TTM 历史序列。",
            "2. 补 PB 历史序列。",
            "3. 补股息率历史序列。",
            "4. 补每日或每月行情与估值快照。",
            "5. 接入候选池观察页。",
        ]
        impact_title = "## 4. 对候选池判断的影响"

    lines = [
        f"# {ticker} {company}｜估值历史分位 v1",
        "",
        "## 0. 一句话结论",
        "",
        *conclusion_lines,
        *(
            ["- 因历史分位数据不足，不能用“便宜”作为理由。", ""]
            if ticker == "688676" and not data_sufficient
            else [""]
        ),
        "## 1. 当前估值快照",
        "",
        "| 指标 | 当前值 |",
        "|---|---:|",
        f"| 最新价格 | {price} |",
        f"| PE_TTM | {pe_ttm} |",
        f"| PB | {pb} |",
        f"| 股息率 | {dividend_yield} |",
        f"| 数据日期 | {_fmt_date(market.get('asof', market.get('created_at')))} |",
        f"| 数据来源 | {_text(market.get('source')) or '暂缺'} |",
        "",
        "## 2. 本地历史数据检查",
        "",
        "| 数据文件 | 是否存在 | 是否足够计算分位 | 说明 |",
        "|---|---|---|---|",
        f"| `data/marts/{ticker}_market_snapshot.json` | {_exists_text(market_path)} | 否 | 单点当前估值快照。 |",
        f"| `data/marts/{ticker}_valuation_history.csv` | {_exists_text(mart_history_path)} | 否 | 当前未找到本地 marts 历史估值表。 |",
        f"| `data/manual/{ticker}_valuation_history.csv` | {_exists_text(manual_history_path)} | {'是' if len(pe_samples) >= MIN_HISTORY_SAMPLES and len(pb_samples) >= MIN_HISTORY_SAMPLES and len(dy_samples) >= MIN_HISTORY_SAMPLES else '否'} | 已录入有效估值观察点：PE {len(manual_pe)}、PB {len(manual_pb)}、股息率 {len(manual_dy)}。 |",
        f"| `data/history/{ticker}/*.json` | {'是' if snapshot_rows else '否'} | 否 | snapshot 共 {len(snapshot_rows)} 条，有效 PE {len(history_pe)}、有效股息率 {len(history_dy)}。 |",
        "",
        "## 3. 估值分位结果",
        "",
    ]
    if data_sufficient:
        pe_current = _number(market.get("pe_ttm"))
        pb_current = _number(market.get("pb"))
        dy_current = _number(_fmt_dividend_yield(market.get("dividend_yield_ttm", market.get("dividend_yield"))))
        lines.extend([
            "| 指标 | 当前值 | 历史样本数 | 历史中位数 | 当前分位 | 初步判断 |",
            "|---|---:|---:|---:|---:|---|",
            f"| PE_TTM | {pe_ttm} | {len(pe_samples)} | {_sample_mid(pe_samples, '{:.2f}')} | {_percentile(pe_samples, pe_current or 0)} | 本地样本观察 |",
            f"| PB | {pb} | {len(pb_samples)} | {_sample_mid(pb_samples, '{:.2f}')} | {_percentile(pb_samples, pb_current or 0)} | 本地样本观察 |",
            f"| 股息率 | {dividend_yield} | {len(dy_samples)} | {_sample_mid(dy_samples, '{:.2f}%')} | {_percentile(dy_samples, dy_current or 0)} | 本地样本观察 |",
        ])
    else:
        lines.extend([
            "| 指标 | 当前值 | 历史样本数 | 当前分位 | 说明 |",
            "|---|---:|---:|---:|---|",
            f"| PE_TTM | {pe_ttm} | 暂缺 | 暂缺 | 本地历史数据不足 |",
            f"| PB | {pb} | 暂缺 | 暂缺 | 本地历史数据不足 |",
            f"| 股息率 | {dividend_yield} | 暂缺 | 暂缺 | 本地历史数据不足 |",
        ])
    lines.extend([
        "",
        impact_title,
        "",
        *impact_lines,
        "",
        "## 5. 下一步补数建议",
        "",
        *next_lines,
        "",
    ])
    return "\n".join(lines)


def save_valuation_percentile(stock: str = "002270", name: str = "华明装备") -> Path:
    ticker = str(stock).zfill(6)
    company = name or SUPPORTED_PERCENTILES.get(ticker, ticker)
    out_path = MARTS_DIR / f"{ticker}_{company}_valuation_percentile.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(build_valuation_percentile(ticker, company), encoding="utf-8")
    return out_path
