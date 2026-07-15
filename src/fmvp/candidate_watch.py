from __future__ import annotations

from pathlib import Path

from fmvp.manual_inputs import load_manual_inputs_snapshot
from fmvp.valuation_watch import (
    MARTS_DIR,
    SUPPORTED_WATCHES,
    _fmt_date,
    _fmt_dividend_yield,
    _fmt_number,
    _load_json,
    _manual_table,
)


SUPPORTED_CANDIDATES = {"002270": SUPPORTED_WATCHES["002270"]}


def build_candidate_watch(stock: str = "002270", name: str = "华明装备") -> str:
    """
    生成候选池观察结论页 v1。
    当前最小版本支持 002270 华明装备。
    """
    ticker = str(stock).zfill(6)
    if ticker not in SUPPORTED_CANDIDATES:
        supported = "、".join(f"{code} {company}" for code, company in SUPPORTED_CANDIDATES.items())
        raise ValueError(f"candidate watch v1 目前只支持 {supported}")

    company = name or SUPPORTED_CANDIDATES[ticker]
    market = _load_json(MARTS_DIR / f"{ticker}_market_snapshot.json")
    manual = load_manual_inputs_snapshot(ticker)
    price = _fmt_number(market.get("price"))
    pe_ttm = _fmt_number(market.get("pe_ttm"))
    dividend_yield = _fmt_dividend_yield(market.get("dividend_yield_ttm", market.get("dividend_yield")))
    asof = _fmt_date(market.get("asof", market.get("created_at")))
    lines = [
        f"# {ticker} {company}｜候选池观察结论页 v1",
        "",
        "## 0. 一句话结论",
        "",
        "- 华明装备当前保留在候选池观察：电力设备主业与海外收入已有初步补数支撑继续跟踪。",
        "- 当前核心矛盾是业务质量较硬，但估值是否已经反映成长仍需验证。",
        "- 当前动作：保留候选池观察。",
        "- 这不是买入动作，不能替代 decision_log 审查。",
        "",
        "## 1. 当前研究状态",
        "",
        f"- 手工补数状态：{manual['status']}",
        f"- 暂缺字段数：{manual['pending']}",
        "- 当前估值快照：",
        f"  - 最新价格：{price}",
        f"  - PE_TTM：{pe_ttm}",
        f"  - 股息率：{dividend_yield}",
        f"  - 数据日期：{asof}",
        "- 数据缺口：PB、总市值、PE_TTM 历史分位、股息率历史分位、部分分产品毛利率。",
        "- 估值历史分位 v1：`data/marts/002270_华明装备_valuation_percentile.md`",
        "",
        "## 2. 支撑候选池观察的正面信号",
        "",
        "- 电力设备业务 2023-2025 收入从 16.25 亿元提升到 21.02 亿元；仍需验证分接开关主业拆分与收入质量。",
        "- 电力设备业务毛利率已补到 58.49%、58.27%、59.61%，表现较高且稳定；仍需用年报原表和后续报告期复核持续性。",
        "- 海外收入 2023-2025 从 2.74 亿元增至 4.79 亿元；仍需验证海外增长是否可持续、回款是否同步。",
        f"- 股息率 {dividend_yield} 有一定观察价值；仍需补股息率历史分位和分红持续性判断。",
        "- 业务基础比纯 AI 概念更硬，研究锚点在电力设备与变压器配套；仍需避免把 AI 用电叙事直接映射为利润增长。",
        "",
        "## 3. 阻止进入买入决策的关键问题",
        "",
        f"1. PE_TTM {pe_ttm} 不低，赔率约束尚未完成。",
        "2. PE 历史分位暂缺，无法判断当前估值相对历史是否透支。",
        "3. PB 暂缺，总市值口径也未完整接入。",
        "4. 部分分产品毛利率暂缺，数控设备与电力工程的质量仍需核对。",
        "5. 估值是否已经反映海外增长仍不清楚。",
        "6. AI 电力叙事可能放大估值。",
        "7. 现金流与应收账款仍需持续跟踪。",
        "",
        "## 4. 三年业务数据摘要",
        "",
        "### 分产品收入与毛利率",
        "",
    ]
    lines.extend(_manual_table(
        manual["rows"].get("product_revenue", []),
        [
            ("year", "年份"),
            ("product", "产品"),
            ("revenue", "收入"),
            ("gross_margin", "毛利率"),
            ("note", "备注"),
        ],
        "分产品收入 CSV 暂缺。",
    ))
    lines.extend([
        "### 海外收入与占比",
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
            ("note", "备注"),
        ],
        "海外收入 CSV 暂缺。",
    ))
    lines.extend([
        "## 5. 升级到 decision_log 审查的条件",
        "",
        "- PE_TTM 或估值分位回落到更合理区间。",
        "- PE 历史分位补齐并显示估值没有明显透支。",
        "- 电力设备主业继续增长，毛利率保持稳定。",
        "- 海外收入增长不是一次性。",
        "- 经营现金流 / 归母净利润保持健康。",
        "- 应收账款没有明显恶化。",
        "",
        "## 6. 降级或移出候选池条件",
        "",
        "- 估值继续上行但基本面没有同步改善。",
        "- 海外收入增长失速。",
        "- 电力设备毛利率明显下滑。",
        "- 应收账款增速明显快于收入。",
        "- 经营现金流明显弱于净利润。",
        "- AI 电力叙事过度透支。",
        "",
        "## 7. 当前动作",
        "",
        "- 当前动作：保留候选池观察",
        "- 理由：已有业务与海外补数足以支撑持续跟踪，但估值分位、PB、部分产品毛利率与现金流验证还不完整。",
        "- 当前不进入正式买入决策，不写入买入 decision_log，只进入持续跟踪。",
        "",
    ])
    return "\n".join(lines)


def save_candidate_watch(stock: str = "002270", name: str = "华明装备") -> Path:
    ticker = str(stock).zfill(6)
    company = name or SUPPORTED_CANDIDATES.get(ticker, ticker)
    out_path = Path("data") / "marts" / f"{ticker}_{company}_candidate_watch.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(build_candidate_watch(ticker, company), encoding="utf-8")
    return out_path
