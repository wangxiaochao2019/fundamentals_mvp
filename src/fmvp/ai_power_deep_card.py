from __future__ import annotations

import math
from pathlib import Path
from typing import Optional

import pandas as pd


MARTS_DIR = Path("data") / "marts"
STD_DIR = Path("data") / "std"

SUPPORTED_CARDS = {
    "002270": "华明装备",
    "000400": "许继电气",
    "600312": "平高电气",
    "688676": "金盘科技",
}
SUPPORTED_STOCK = "002270"
SUPPORTED_NAME = SUPPORTED_CARDS[SUPPORTED_STOCK]


def _metrics_path(stock: str) -> Path:
    return MARTS_DIR / f"{stock}_metrics.parquet"


def _balance_path(stock: str) -> Path:
    return STD_DIR / f"{stock}_balance_std.parquet"


def _out_path(stock: str, name: str) -> Path:
    return MARTS_DIR / f"{stock}_{name}_ai_power_deep_card.md"


def _coerce_number(value: object) -> Optional[float]:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(number) or math.isinf(number):
        return None
    return number


def _safe_div(numerator: object, denominator: object) -> Optional[float]:
    num = _coerce_number(numerator)
    den = _coerce_number(denominator)
    if num is None or den is None or den == 0:
        return None
    return num / den


def _fmt_amount(value: object) -> str:
    number = _coerce_number(value)
    if number is None:
        return "暂缺"
    return f"{number / 1e8:.2f}亿"


def _fmt_pct(value: object) -> str:
    number = _coerce_number(value)
    if number is None:
        return "暂缺"
    return f"{number * 100:.1f}%"


def _fmt_date(value: object) -> str:
    if value is None:
        return "暂缺"
    parsed = pd.to_datetime(value, errors="coerce")
    if pd.isna(parsed):
        text = str(value).strip()
        return text or "暂缺"
    return str(parsed.date())


def _load_metrics(stock: str) -> pd.DataFrame:
    metrics_path = _metrics_path(stock)
    balance_path = _balance_path(stock)
    if not metrics_path.exists():
        return pd.DataFrame()
    try:
        metrics = pd.read_parquet(metrics_path)
    except Exception:
        return pd.DataFrame()
    if metrics.empty:
        return metrics
    metrics = metrics.copy()
    metrics["_sort_date"] = pd.to_datetime(metrics.get("date"), errors="coerce")
    if balance_path.exists():
        try:
            balance = pd.read_parquet(balance_path)
            balance = balance[["date", "total_assets", "total_liabilities"]].copy()
            metrics = metrics.merge(balance, on="date", how="left")
        except Exception:
            pass
    metrics = metrics.sort_values("_sort_date")
    return metrics.tail(4)


def _quarter_row_cells(row: pd.Series) -> list[str]:
    revenue = row.get("revenue_q", row.get("revenue"))
    cogs = row.get("cogs_q", row.get("cogs"))
    net_income = row.get("net_income_q", row.get("net_income"))
    ocf = row.get("ocf_q", row.get("ocf"))
    gross_margin = _safe_div(
        (_coerce_number(revenue) or 0) - (_coerce_number(cogs) or 0),
        revenue,
    )
    net_margin = _safe_div(net_income, revenue)
    ocf_to_profit = _safe_div(ocf, net_income)
    debt_to_asset = _safe_div(row.get("total_liabilities"), row.get("total_assets"))
    if debt_to_asset is None:
        debt_to_asset = _safe_div(
            row.get("interest_bearing_debt"),
            (_coerce_number(row.get("interest_bearing_debt")) or 0) + (_coerce_number(row.get("equity")) or 0),
        )

    return [
        _fmt_date(row.get("date")),
        _fmt_amount(revenue),
        _fmt_amount(net_income),
        _fmt_pct(gross_margin),
        _fmt_pct(net_margin),
        _fmt_amount(ocf),
        _fmt_pct(ocf_to_profit),
        _fmt_amount(row.get("ar")),
        _fmt_amount(row.get("inventory")),
        _fmt_pct(debt_to_asset),
    ]


def _latest_metrics_summary(metrics: pd.DataFrame) -> dict[str, str]:
    if metrics.empty:
        return {
            "report_date": "暂缺",
            "revenue": "暂缺",
            "net_income": "暂缺",
            "gross_margin": "暂缺",
            "net_margin": "暂缺",
            "roe": "暂缺",
            "ocf": "暂缺",
            "ocf_to_profit": "暂缺",
            "ar": "暂缺",
            "inventory": "暂缺",
            "debt_to_asset": "暂缺",
            "ttm_ocf_to_profit": "暂缺",
            "ttm_fcf_to_profit": "暂缺",
        }

    latest = metrics.iloc[-1]
    revenue = latest.get("revenue_q", latest.get("revenue"))
    cogs = latest.get("cogs_q", latest.get("cogs"))
    net_income = latest.get("net_income_q", latest.get("net_income"))
    ocf = latest.get("ocf_q", latest.get("ocf"))
    fcf_to_profit = _safe_div(latest.get("fcf_ttm"), latest.get("net_income_ttm"))
    roe = _safe_div(latest.get("net_income_ttm"), latest.get("equity"))
    debt_to_asset = _safe_div(latest.get("total_liabilities"), latest.get("total_assets"))
    if debt_to_asset is None:
        debt_to_asset = _safe_div(
            latest.get("interest_bearing_debt"),
            (_coerce_number(latest.get("interest_bearing_debt")) or 0) + (_coerce_number(latest.get("equity")) or 0),
        )

    return {
        "report_date": _fmt_date(latest.get("date")),
        "revenue": _fmt_amount(revenue),
        "net_income": _fmt_amount(net_income),
        "gross_margin": _fmt_pct(_safe_div((_coerce_number(revenue) or 0) - (_coerce_number(cogs) or 0), revenue)),
        "net_margin": _fmt_pct(_safe_div(net_income, revenue)),
        "roe": _fmt_pct(roe),
        "ocf": _fmt_amount(ocf),
        "ocf_to_profit": _fmt_pct(_safe_div(ocf, net_income)),
        "ar": _fmt_amount(latest.get("ar")),
        "inventory": _fmt_amount(latest.get("inventory")),
        "debt_to_asset": _fmt_pct(debt_to_asset),
        "ttm_ocf_to_profit": _fmt_pct(latest.get("ocf_to_ni_ttm")),
        "ttm_fcf_to_profit": _fmt_pct(fcf_to_profit),
    }


def _append_financial_tables(lines: list[str], metrics: pd.DataFrame) -> None:
    summary = _latest_metrics_summary(metrics)
    lines.extend([
        "### 最近一期初筛",
        "",
        "| 指标 | 数值 |",
        "|---|---:|",
        f"| 报告期 | {summary['report_date']} |",
        f"| 营业收入（单季） | {summary['revenue']} |",
        f"| 归母净利润（单季） | {summary['net_income']} |",
        f"| 毛利率（单季） | {summary['gross_margin']} |",
        f"| 净利率（单季） | {summary['net_margin']} |",
        f"| ROE（TTM净利 / 最新权益，初筛） | {summary['roe']} |",
        f"| 经营现金流净额（单季） | {summary['ocf']} |",
        f"| 经营现金流 / 归母净利润（单季） | {summary['ocf_to_profit']} |",
        f"| 应收账款 | {summary['ar']} |",
        f"| 存货 | {summary['inventory']} |",
        f"| 资产负债率 | {summary['debt_to_asset']} |",
        "",
        "### 最近若干期财务指标",
        "",
        "| 报告期 | 营业收入（单季） | 归母净利润（单季） | 毛利率 | 净利率 | 经营现金流净额 | OCF/归母净利 | 应收账款 | 存货 | 资产负债率 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
    ])

    if metrics.empty:
        lines.append("| 暂缺 | 暂缺 | 暂缺 | 暂缺 | 暂缺 | 暂缺 | 暂缺 | 暂缺 | 暂缺 | 暂缺 |")
    else:
        for _, row in metrics.iterrows():
            lines.append("| " + " | ".join(_quarter_row_cells(row)) + " |")

    lines.extend([
        "",
        "### 现金流质量判断",
        "",
        f"- 最新 TTM OCF/归母净利：{summary['ttm_ocf_to_profit']}；最新 TTM FCF/归母净利：{summary['ttm_fcf_to_profit']}。",
        "- 如果经营现金流持续覆盖利润，说明盈利含现金量较好；若单季或 TTM 现金流转弱，要优先核对回款、应收和项目交付节奏。",
        "",
    ])


def build_ai_power_deep_card(stock: str = SUPPORTED_STOCK, name: str = SUPPORTED_NAME) -> str:
    ticker = str(stock).zfill(6)
    if ticker == "688676":
        return _build_jinpan_deep_card(ticker)
    if ticker == "600312":
        return _build_pinggao_deep_card(ticker)
    if ticker == "000400":
        return _build_xuji_deep_card(ticker)
    if ticker != SUPPORTED_STOCK:
        supported = "、".join(f"{code} {company}" for code, company in SUPPORTED_CARDS.items())
        raise ValueError(f"ai power deep card v1 目前只支持 {supported}")

    metrics = _load_metrics(ticker)
    lines = [
        "# 002270 华明装备｜AI 算力能源底座深卡 v1",
        "",
        "## 0. 一句话结论",
        "",
        "- 华明装备更像电网与变压器链条上的硬件受益者，不是直接卖算力的资产。",
        "- 它的核心抓手是变压器分接开关及相关电力设备，研究重点应落在电网投资、变压器需求、海外业务和现金兑现。",
        "- AI 算力负荷提升能强化用电与配电升级的背景，但不能把它直接改写成纯 AI 叙事股。",
        "- 当前动作是可继续深挖：先验证壁垒、订单、毛利率和回款，再讨论价格与仓位。",
        "",
        "## 1. 公司到底做什么",
        "",
        "- 用普通话说，华明装备卖的是变压器里用于调节电压档位的关键开关和相关输配电设备。",
        "- 核心产品重点看变压器有载分接开关、无励磁分接开关，以及围绕变压器和电网运行的配套产品与服务。",
        "- 下游更接近电网、变压器厂、电力工程和工业用电场景，海外输配电需求也会影响订单结构。",
        "- 数据中心用电增长不会直接等于华明收入增长，但更高的电力负荷、配电可靠性和变压器需求，会让它进入算力能源底座的间接受益观察框架。",
        "",
        "## 2. 和 AI 算力能源底座的关系",
        "",
        "| 层级 | 判断 | 说明 |",
        "|---|---|---|",
        "| 直接算力资产 | 否 | 不直接卖服务器、芯片或 IDC 机柜。 |",
        "| 算力电力配套 | 是 | 受电网、变压器、配电可靠性和电力设备投资拉动。 |",
        "| 纯 AI 叙事 | 否 | 研究应落回电力设备订单、壁垒和现金流，不应只看概念映射。 |",
        "",
        "硬判断：华明装备不是直接算力资产，而是算力电力配套链条中的间接受益资产。",
        "",
        "## 3. 财务质量初筛",
        "",
        "- 本段优先读取项目本地 `002270_metrics.parquet`；缺失字段统一显示为 `暂缺`。",
        "",
    ]
    _append_financial_tables(lines, metrics)
    lines.extend([
        "## 4. 增长假设",
        "",
        "### 假设 1：国内电网与变压器投资继续支撑需求",
        "- 为什么可能成立：电网扩容、设备更新和供电可靠性要求都会传导到变压器及关键部件需求。",
        "- 需要验证：国内订单、中标或客户交付节奏，收入与应收账款是否同步健康。",
        "- 证伪条件：电网投资放缓，订单不足，或者收入增长只换来应收和现金流恶化。",
        "",
        "### 假设 2：海外电力设备需求带来第二增长曲线",
        "- 为什么可能成立：海外电网改造和供配电投入可能提升分接开关及服务需求。",
        "- 需要验证：海外收入占比、订单持续性、毛利率、汇率与回款表现。",
        "- 证伪条件：海外订单波动大、交付受阻，或海外增长未能转成利润与现金。",
        "",
        "### 假设 3：AI 与数据中心用电扩张形成间接需求背景",
        "- 为什么可能成立：算力基础设施需要更稳定的供电、变压器与配电系统，能源底座投资会被抬高。",
        "- 需要验证：公司披露的数据中心、电网或变压器链客户需求是否真实增加。",
        "- 证伪条件：只剩主题映射，无法在订单、收入、客户场景中看到电力配套需求。",
        "",
        "## 5. 主要风险",
        "",
        "- 估值可能已经提前反映电力设备和 AI 用电叙事。",
        "- 电网投资节奏低于预期，项目交付或订单兑现放慢。",
        "- 海外业务受需求、贸易、汇率和回款周期影响。",
        "- 产品结构或竞争变化导致毛利率回落。",
        "- 应收账款抬升、经营现金流恶化，削弱利润质量。",
        "- AI 叙事过度映射，把间接受益资产误当直接算力资产。",
        "",
        "## 6. 当前动作",
        "",
        "- 当前动作：可继续深挖",
        "- 理由：华明装备处在变压器关键部件与电力设备链条，和 AI 算力能源底座有可验证的间接关系；但研究必须先落回订单、海外业务、毛利率、应收与现金流。",
        "- 这不是投资建议，也不是买入评级，只是 Investor OS 当前研究动作。",
        "",
        "## 7. 后续验证清单",
        "",
        "1. 分接开关业务在收入和利润中的核心占比是否稳定？",
        "2. 国内电网、变压器厂与工业客户的需求驱动分别是什么？",
        "3. 海外收入、海外订单和海外毛利率是否形成持续增量？",
        "4. 毛利率优势来自产品壁垒、结构升级还是阶段性景气？",
        "5. 应收账款、账期和经营现金流是否与利润增长匹配？",
        "6. 存货变化反映备货、交付还是需求放慢？",
        "7. 公司是否披露与数据中心、AI 用电或高可靠配电相关的具体订单场景？",
        "8. 竞争格局里国产替代、海外对手和价格压力怎么变化？",
        "9. 当前估值隐含了多高的订单和利润增长预期？",
        "10. 哪些指标一旦恶化就应从“可继续深挖”降为“等待”？",
        "",
    ])
    return "\n".join(lines)


def _build_xuji_deep_card(stock: str) -> str:
    metrics = _load_metrics(stock)
    lines = [
        "# 000400 许继电气｜AI 算力能源底座深卡 v1",
        "",
        "## 0. 一句话结论",
        "",
        "- 许继电气不是直接卖服务器、芯片或 IDC 的算力资产，而是电网系统设备和智能化链条上的硬件与系统受益者。",
        "- 它更偏电网自动化、特高压直流输电、配网和智能电网需求，研究逻辑应先落到电网投资和订单兑现。",
        "- AI 数据中心负荷增长会抬高对输配电可靠性与电网升级的要求，但这仍是电力配套的间接受益，不是纯 AI 叙事。",
        "- 当前动作是可继续深挖：先验证国网/南网订单、特高压业务、毛利率和现金回款，再判断赔率。",
        "",
        "## 1. 公司到底做什么",
        "",
        "- 用普通话说，许继电气主要给电网和电力系统提供设备、控制保护系统和智能化方案，让电能更稳定地输送、变换和分配。",
        "- 核心观察点包括特高压直流输电相关设备与控制保护、电网自动化、变配电和配网智能化等电力系统环节。",
        "- 下游客户和应用场景更接近国家电网、南方电网、电站、电网工程、变电站、配网升级和工业供电可靠性建设。",
        "- 数据中心用电需求增长并不直接等于公司收入增长，但会强化电网投资、变电站扩容、配网升级和调度智能化的验证价值。",
        "",
        "## 2. 和 AI 算力能源底座的关系",
        "",
        "| 层级 | 判断 | 说明 |",
        "|---|---|---|",
        "| 直接算力资产 | 否 | 不直接卖服务器、芯片或 IDC。 |",
        "| 算力电力配套 | 是 | 受益于电网、变电站、配网、调度与输电可靠性需求。 |",
        "| 纯 AI 叙事 | 否 | 研究应回到电网系统设备订单、交付和现金兑现。 |",
        "",
        "硬判断：许继电气不是直接算力资产，而是算力电力配套链条中的电网系统设备与智能化受益资产。",
        "",
        "## 3. 财务质量初筛",
        "",
        "- 本段优先读取项目本地 `000400_metrics.parquet`；缺失字段统一显示为 `暂缺`。",
        "",
    ]
    _append_financial_tables(lines, metrics)
    lines.extend([
        "## 4. 增长假设",
        "",
        "### 假设 1：国内电网投资继续形成设备需求底座",
        "- 为什么可能成立：电力负荷、供电可靠性和新能源消纳要求提升，电网扩容和改造会带来系统设备需求。",
        "- 需要验证：电网投资计划、国网/南网招标中标、公司订单交付与收入确认节奏。",
        "- 证伪条件：电网投资放缓，订单无法转成收入利润，或收入增长伴随回款质量恶化。",
        "",
        "### 假设 2：特高压与直流输电项目拉动核心环节",
        "- 为什么可能成立：跨区域电力输送与新能源基地外送需要特高压和直流输电能力。",
        "- 需要验证：特高压相关中标金额、产品结构、项目执行周期以及毛利率贡献。",
        "- 证伪条件：特高压招标节奏明显弱于预期，或项目放量但利润率与现金流未改善。",
        "",
        "### 假设 3：配网升级和智能电网带来持续迭代",
        "- 为什么可能成立：负荷分布变化、分布式能源和可靠供电要求提高，会推动配网与自动化改造。",
        "- 需要验证：配网、自动化和智能化业务收入增速，招标口径和项目落地情况。",
        "- 证伪条件：配网业务只停留在政策叙事，未在订单、交付和利润中体现。",
        "",
        "### 假设 4：AI 与数据中心用电形成间接背景增量",
        "- 为什么可能成立：算力负荷增加需要更稳定的输配电、调度与变电能力，抬高电力系统建设关注度。",
        "- 需要验证：公司订单是否出现与高可靠供电、变电站扩容或数据中心周边电网相关的真实场景。",
        "- 证伪条件：只有 AI 概念映射，看不到项目、客户和现金兑现的直接证据。",
        "",
        "## 5. 主要风险",
        "",
        "- 电网投资节奏低于预期，订单和交付放慢。",
        "- 国网/南网订单集中度高，招标时间和项目结构波动影响业绩节奏。",
        "- 产品结构、招投标竞争或成本变化导致毛利率承压。",
        "- 应收账款抬升、经营现金流恶化，利润兑现质量下降。",
        "- AI 叙事过度映射，把电网配套受益误判为直接算力增长。",
        "- 估值已经提前反映电网投资和算力用电预期。",
        "",
        "## 6. 当前动作",
        "",
        "- 当前动作：可继续深挖",
        "- 理由：许继电气位于电网系统设备、特高压和智能化链条，研究入口清晰；下一步要先核实业务结构、订单质量、毛利率与现金流，而不是直接用 AI 概念下结论。",
        "- 这不是投资建议，也不是买入评级，只是 Investor OS 当前研究动作。",
        "",
        "## 7. 后续验证清单",
        "",
        "1. 最近三年收入结构变化里，电网自动化、特高压直流、配网和其他业务各自怎么变？",
        "2. 国网/南网订单占比、招标中标情况和项目交付节奏是否可持续？",
        "3. 特高压相关业务占比、订单金额和利润贡献分别是多少？",
        "4. 配网升级与智能电网业务增长是否体现在收入、订单和现金流？",
        "5. 经营现金流与应收账款质量是否匹配利润增长？",
        "6. 毛利率变化来自产品结构、招投标价格、成本还是项目确认节奏？",
        "7. 当前估值分位隐含了多高的订单和利润增长预期？",
        "8. 与平高电气、国电南瑞、华明装备相比，许继的环节、壁垒和现金质量差异是什么？",
        "9. 数据中心或 AI 用电负荷是否能找到对应的电网项目和客户验证？",
        "10. 哪些指标恶化后应从“可继续深挖”下调为“等待更好价格”？",
        "",
    ])
    return "\n".join(lines)


def _build_pinggao_deep_card(stock: str) -> str:
    metrics = _load_metrics(stock)
    lines = [
        "# 600312 平高电气｜AI 算力能源底座深卡 v1",
        "",
        "## 0. 一句话结论",
        "",
        "- 平高电气不是直接卖服务器、芯片或 IDC 的算力资产，而是高压开关、GIS 和特高压设备链条上的电网硬件资产。",
        "- 它更偏高压开关、变电站和特高压建设受益环节，研究逻辑要先落回电网扩容、招投标和设备交付。",
        "- 数据中心与 AI 用电提升可以强化电力基础设施需求背景，但不能把高压设备公司直接写成纯 AI 叙事股。",
        "- 当前动作是可继续深挖：先验证业务结构、订单兑现、毛利率和现金回款，再决定研究升级幅度。",
        "",
        "## 1. 公司到底做什么",
        "",
        "- 用普通话说，平高电气主要做电网里承载高电压切换、隔离和保护的设备，让电能在高压和超高压场景下安全传输。",
        "- 核心产品重点看高压开关、GIS 组合电器、特高压相关开关设备，以及变电站和输配电场景的配套设备。",
        "- 下游客户和应用场景更接近国家电网、南方电网、电力工程、变电站建设、高压输电和设备更新。",
        "- 数据中心用电增长不会直接等于公司收入增长，但更高负荷与更可靠供电要求，会增加对电网扩容、变电站和高压设备需求的验证价值。",
        "",
        "## 2. 和 AI 算力能源底座的关系",
        "",
        "| 层级 | 判断 | 说明 |",
        "|---|---|---|",
        "| 直接算力资产 | 否 | 不直接卖服务器、芯片或 IDC。 |",
        "| 算力电力配套 | 是 | 受益于高压开关、变电站、特高压和电网扩容需求。 |",
        "| 纯 AI 叙事 | 否 | 研究应回到设备订单、项目交付和现金流，不应只做概念映射。 |",
        "",
        "硬判断：平高电气不是直接算力资产，而是算力电力配套链条中的高压开关与特高压设备受益资产。",
        "",
        "## 3. 财务质量初筛",
        "",
        "- 本段优先读取项目本地 `600312_metrics.parquet`；缺失字段统一显示为 `暂缺`。",
        "",
    ]
    _append_financial_tables(lines, metrics)
    lines.extend([
        "## 4. 增长假设",
        "",
        "### 假设 1：国内电网投资继续支撑高压设备需求",
        "- 为什么可能成立：负荷增长、新能源消纳和供电可靠性要求会推动输配电与变电站投入。",
        "- 需要验证：电网投资计划、开关设备招标、中标金额、交付节奏和收入兑现。",
        "- 证伪条件：电网投资节奏放缓，订单无法转成利润和现金。",
        "",
        "### 假设 2：特高压建设带来结构性项目增量",
        "- 为什么可能成立：跨区域输电和新能源基地外送需要特高压网络及相应设备。",
        "- 需要验证：特高压相关订单、产品占比、项目交付周期和毛利率贡献。",
        "- 证伪条件：特高压建设低于预期，或项目放量但盈利质量弱化。",
        "",
        "### 假设 3：变电站与高压开关设备需求维持迭代",
        "- 为什么可能成立：设备更新、变电站扩容和安全可靠运行要求会持续拉动高压开关和 GIS。",
        "- 需要验证：高压开关 / GIS 业务收入、订单储备、毛利率和存货变化。",
        "- 证伪条件：订单积压不转收入，存货和应收上升但现金流没有改善。",
        "",
        "### 假设 4：AI 与数据中心用电形成间接受益背景",
        "- 为什么可能成立：算力负荷增加会提高对供电容量、变电站和电网稳定性的要求。",
        "- 需要验证：相关区域电网扩容、变电站项目和公司订单中是否出现可追踪场景。",
        "- 证伪条件：只剩 AI 用电叙事，看不到高压设备订单或项目兑现。",
        "",
        "## 5. 主要风险",
        "",
        "- 电网投资节奏低于预期，设备订单和收入确认放慢。",
        "- 特高压建设节奏波动，项目型收入与利润弹性不稳定。",
        "- 国网/南网订单集中度与招标周期波动影响交付和回款。",
        "- 招投标竞争、成本变化或产品结构变化导致毛利率承压。",
        "- 应收账款抬升、经营现金流恶化，削弱利润质量。",
        "- AI 叙事过度映射，把高压电力设备间接受益误判成直接算力增长。",
        "- 估值已经提前反映电网建设和特高压预期。",
        "",
        "## 6. 当前动作",
        "",
        "- 当前动作：可继续深挖",
        "- 理由：平高电气在高压开关、GIS 和特高压设备链条位置清晰，适合补足 AI 算力能源底座里的高压设备样本；但研究要先验证订单、毛利率、应收和现金流。",
        "- 这不是投资建议，也不是买入评级，只是 Investor OS 当前研究动作。",
        "",
        "## 7. 后续验证清单",
        "",
        "1. 最近三年收入结构变化里，高压设备、配套业务和其他业务分别怎么变？",
        "2. 高压开关 / GIS / 特高压相关业务占比和盈利贡献分别是多少？",
        "3. 国网/南网订单或中标情况是否能验证需求持续性？",
        "4. 毛利率变化来自产品结构、招投标价格、成本还是项目交付节奏？",
        "5. 经营现金流与应收账款质量是否匹配利润增长？",
        "6. 存货变化对应备货、在手订单还是交付放缓？",
        "7. 当前估值分位隐含了多少特高压和电网建设预期？",
        "8. 与华明装备、许继电气相比，平高的环节、壁垒和现金兑现差异是什么？",
        "9. 数据中心用电背景能否映射到变电站或高压设备项目验证？",
        "10. 哪些订单、现金流或毛利率变化会让当前研究动作降级？",
        "",
    ])
    return "\n".join(lines)


def _build_jinpan_deep_card(stock: str) -> str:
    metrics = _load_metrics(stock)
    lines = [
        "# 688676 金盘科技｜AI 算力能源底座深卡 v1",
        "",
        "## 0. 一句话结论",
        "",
        "- 金盘科技不是直接卖服务器、芯片或 IDC 的算力资产，而是变压器、数据中心供配电和新能源电力配套链条上的设备资产。",
        "- 它更偏干式变压器、数据中心电力设备和新能源配套，研究逻辑要回到产品结构、订单兑现、毛利率和现金回款。",
        "- AI 算力扩张会提高高可靠供配电与用电基础设施关注度，但不能把间接受益直接写成纯 AI 叙事。",
        "- 当前动作是可继续深挖：先核实数据中心订单、新能源暴露、海外业务和经营现金流，再评估研究升级。",
        "",
        "## 1. 公司到底做什么",
        "",
        "- 用普通话说，金盘科技做的是变压器和供配电相关设备，帮助电能在工业、数据中心、新能源和电网场景中安全转换与分配。",
        "- 核心产品观察点包括干式变压器、配电设备，以及与新能源、储能和数字化电力设备相关的解决方案。",
        "- 下游客户和应用场景覆盖电网及工业供电、新能源项目、储能配套、数据中心供配电和海外电力设备需求。",
        "- 数据中心和 AI 用电需求增长并不直接等于公司利润增长，但会提高对变压器、供配电可靠性和电力设备交付能力的验证价值。",
        "",
        "## 2. 和 AI 算力能源底座的关系",
        "",
        "| 层级 | 判断 | 说明 |",
        "|---|---|---|",
        "| 直接算力资产 | 否 | 不直接卖服务器、芯片或 IDC。 |",
        "| 算力电力配套 | 是 | 受益于数据中心供配电、变压器、新能源配套和电网扩容需求。 |",
        "| 纯 AI 叙事 | 否 | 研究应回到设备订单、客户场景、毛利率和现金流验证。 |",
        "",
        "硬判断：金盘科技不是直接算力资产，而是算力电力配套链条中的干式变压器与数据中心供配电受益资产。",
        "",
        "## 3. 财务质量初筛",
        "",
        "- 本段优先读取项目本地 `688676_metrics.parquet`；缺失字段统一显示为 `暂缺`。",
        "",
    ]
    _append_financial_tables(lines, metrics)
    lines.extend([
        "## 4. 增长假设",
        "",
        "### 假设 1：数据中心供配电需求带来新增场景",
        "- 为什么可能成立：算力负荷扩大后，数据中心需要可靠的变压器、供配电和电能转换设备。",
        "- 需要验证：数据中心客户、订单或收入披露，相关项目毛利率以及回款质量。",
        "- 证伪条件：数据中心需求只停留在概念映射，看不到订单、收入或客户场景。",
        "",
        "### 假设 2：干式变压器需求维持设备底座",
        "- 为什么可能成立：工业、电网和高可靠供电场景持续需要变压器设备升级与扩容。",
        "- 需要验证：干式变压器收入、产能利用、毛利率和竞争格局变化。",
        "- 证伪条件：收入增长依赖低价抢单，毛利率和现金流同步转弱。",
        "",
        "### 假设 3：新能源和储能配套提供第二需求来源",
        "- 为什么可能成立：新能源并网、储能和电能转换链条会拉动电力设备配套。",
        "- 需要验证：新能源 / 储能相关业务占比、订单持续性、毛利率和存货周转。",
        "- 证伪条件：相关业务投入抬高存货与资本开支，但未形成利润和现金兑现。",
        "",
        "### 假设 4：海外业务或全球客户拓展形成增量",
        "- 为什么可能成立：海外电力基础设施升级和客户拓展可能放大设备出口与服务需求。",
        "- 需要验证：海外收入占比与增速、客户结构、汇率影响和回款表现。",
        "- 证伪条件：海外增长波动大，或收入扩张伴随应收、存货和现金流恶化。",
        "",
        "## 5. 主要风险",
        "",
        "- 数据中心需求被高估，相关收入和订单验证不足。",
        "- AI 叙事过度映射，把电力配套受益误判成直接算力资产。",
        "- 原材料价格波动影响成本和报价能力。",
        "- 产品结构、竞争或项目价格变化导致毛利率承压。",
        "- 应收账款抬升、经营现金流恶化，利润质量下降。",
        "- 存货增加可能反映备货，也可能暴露订单或交付节奏风险。",
        "- 估值已经提前反映数据中心、新能源和海外增长预期。",
        "- 海外业务受需求、贸易、认证、汇率和回款周期影响。",
        "",
        "## 6. 当前动作",
        "",
        "- 当前动作：可继续深挖",
        "- 理由：金盘科技补足了变压器、数据中心供配电和新能源配套样本；下一步要先拆清业务结构、订单场景、现金流和估值预期，而不是直接把数据中心叙事当结论。",
        "- 这不是投资建议，也不是买入评级，只是 Investor OS 当前研究动作。",
        "",
        "## 7. 后续验证清单",
        "",
        "1. 最近三年收入结构变化里，变压器、新能源、储能和其他业务分别怎么变？",
        "2. 干式变压器业务收入、毛利率和竞争壁垒是否稳定？",
        "3. 数据中心客户或订单线索能否验证供配电需求受益？",
        "4. 新能源 / 储能相关业务占比、利润贡献和资本开支压力分别是多少？",
        "5. 海外收入占比与增速是否能形成持续增量？",
        "6. 毛利率变化来自产品结构、原材料、价格竞争还是客户结构？",
        "7. 经营现金流与应收账款质量是否匹配利润增长？",
        "8. 存货变化反映在手订单、提前备货还是交付节奏风险？",
        "9. 当前估值分位隐含了多高的数据中心和新能源增长预期？",
        "10. 与华明装备相比，金盘的环节、聚焦度、毛利率和现金兑现差异是什么？",
        "",
    ])
    return "\n".join(lines)


def save_ai_power_deep_card(stock: str = SUPPORTED_STOCK, name: str = SUPPORTED_NAME) -> Path:
    ticker = str(stock).zfill(6)
    output_name = name or SUPPORTED_CARDS.get(ticker, ticker)
    text = build_ai_power_deep_card(stock=ticker, name=output_name)
    out_path = _out_path(ticker, output_name)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(text, encoding="utf-8")
    return out_path
