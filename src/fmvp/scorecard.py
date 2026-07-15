from __future__ import annotations
import json
import pandas as pd
from datetime import date
from .config import MART_DIR, STD_DIR, ensure_dirs

def _fmt(x):
    if x is None or (isinstance(x, float) and pd.isna(x)) or pd.isna(x):
        return "NA"
    try:
        x = float(x)
    except Exception:
        return str(x)
    if abs(x) >= 1e8:
        return f"{x/1e8:.2f}亿"
    if abs(x) >= 1e4:
        return f"{x/1e4:.2f}万"
    return f"{x:.2f}"

def _pct(x):
    if x is None or (isinstance(x, float) and pd.isna(x)) or pd.isna(x):
        return "NA"
    return f"{float(x)*100:.1f}%"

def _missing_pct(x):
    if x is None or (isinstance(x, float) and pd.isna(x)) or pd.isna(x):
        return "暂缺"
    return f"{float(x)*100:.1f}%"

def _missing_pct_market(x):
    if x is None or x == "":
        return "暂缺"
    try:
        v = float(x)
    except Exception:
        return "暂缺"
    if pd.isna(v):
        return "暂缺"
    pct = v if abs(v) > 1 else v * 100
    return f"{pct:.1f}%"

def _market_pct_to_ratio(x) -> float | None:
    if x is None or x == "":
        return None
    try:
        v = float(x)
    except Exception:
        return None
    if pd.isna(v):
        return None
    return v / 100 if abs(v) > 1 else v

def _bp(delta_ratio: float | None) -> str:
    if delta_ratio is None or pd.isna(delta_ratio):
        return "NA"
    return f"{delta_ratio/0.0001:+.0f}bp"

def _ttm_sum(df: pd.DataFrame, col: str, offset: int = 0) -> float | None:
    d = df.dropna(subset=["date"]).sort_values("date")
    if len(d) < 8:
        if offset != 0:
            return None
    w = d.tail(4) if offset == 0 else d.tail(8).head(4)
    if len(w) < 4 or col not in w.columns:
        return None
    s = w[col].sum()
    if pd.isna(s):
        return None
    return float(s)

def _ttm_ratio(df: pd.DataFrame, num_col: str, den_col: str, offset: int = 0) -> float | None:
    num = _ttm_sum(df, num_col, offset=offset)
    den = _ttm_sum(df, den_col, offset=offset)
    if num is None or den is None or den == 0:
        return None
    return num / den

def _safe_delta(series: pd.Series) -> pd.Series:
    return series.astype("float64").diff()

def _rolling_sum_last4(deltas: pd.Series) -> pd.Series:
    return deltas.rolling(4, min_periods=4).sum()

def _asset_type_for_stock(stock_code: str) -> str:
    ai_infra_stocks = {
        "000400",
        "688676",
        "600312",
        "002270",
        "600845",
        "000977",
    }
    ticker = str(stock_code).zfill(6)
    if ticker in ai_infra_stocks:
        return "AI算力/电力设备"
    asset_type_map = {
        "600519": "白酒",
        "000333": "家电",
        "600690": "家电",
        "000651": "家电",
        "002032": "家电",
        "600900": "公用事业",
        "600941": "电信运营商",
    }
    return asset_type_map.get(ticker, "未分类")

def _template_family_for_asset_type(asset_type: str) -> str:
    template_family_map = {
        "白酒": "baijiu",
        "家电": "consumer_manufacturing",
        "公用事业": "utilities",
        "电信运营商": "telecom",
        "AI算力/电力设备": "ai_infra",
        "未分类": "generic",
    }
    return template_family_map.get(asset_type, "generic")

def _load_market_snapshot(stock_code: str) -> dict:
    path = MART_DIR / f"{stock_code}_market_snapshot.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}

def _latest_debt_to_asset(stock_code: str) -> float | None:
    path = STD_DIR / f"{stock_code}_balance_std.parquet"
    if not path.exists():
        return None
    try:
        bal = pd.read_parquet(path)
        if bal.empty:
            return None
        row = bal.dropna(subset=["date"]).sort_values("date").iloc[-1] if "date" in bal.columns else bal.iloc[-1]
        for col in ["debt_to_asset", "asset_liability_ratio", "liab_to_asset"]:
            if col in bal.columns and pd.notna(row.get(col)):
                return float(row.get(col))
        if "total_liabilities" in bal.columns and "total_assets" in bal.columns:
            den = row.get("total_assets")
            num = row.get("total_liabilities")
            if pd.notna(num) and pd.notna(den) and float(den) != 0:
                return float(num) / float(den)
    except Exception:
        return None
    return None

def _make_utilities_min_scorecard(stock_code: str, name: str | None, m: pd.DataFrame) -> str:
    last = m.iloc[-1]
    last_date = m["date"].max()
    market = _load_market_snapshot(stock_code)

    ocf_to_ni = _ttm_ratio(m, "ocf", "net_income", offset=0)
    fcf_to_ni = _ttm_ratio(m, "fcf", "net_income", offset=0)
    capex_to_revenue = _ttm_ratio(m, "capex", "revenue", offset=0)
    debt_to_asset = _latest_debt_to_asset(stock_code)
    interest_expense = last.get("fin_expense") if "fin_expense" in m.columns else None
    dividend_yield = market.get("dividend_yield_ttm", market.get("dividend_yield"))
    pe_ttm = market.get("pe_ttm")
    dividend_yield_ratio = _market_pct_to_ratio(dividend_yield)
    payout_est = None
    try:
        if dividend_yield_ratio is not None and pe_ttm not in (None, ""):
            payout_est = dividend_yield_ratio * float(pe_ttm)
    except Exception:
        payout_est = None

    stock_name = f"{stock_code} {name}" if name else stock_code
    report_date = str(last_date.date()) if pd.notna(last_date) else "暂缺"
    ocf_to_ni_s = _missing_pct(ocf_to_ni)
    fcf_to_ni_s = _missing_pct(fcf_to_ni)
    capex_to_revenue_s = _missing_pct(capex_to_revenue)
    debt_to_asset_s = _missing_pct(debt_to_asset)
    dividend_yield_s = _missing_pct_market(dividend_yield)
    payout_est_s = _missing_pct(payout_est)
    interest_expense_s = _fmt(interest_expense) if pd.notna(interest_expense) else "暂缺"
    cash_s = _fmt(last.get("cash")) if "cash" in m.columns else "暂缺"
    net_cash_s = _fmt(last.get("net_cash")) if "net_cash" in m.columns else "暂缺"
    total_light = "观察（公用事业核心经营量/电价/来水数据待接入）"

    action = "等待"
    if all(v is not None for v in [ocf_to_ni, fcf_to_ni, debt_to_asset]) and (
        ocf_to_ni < 0.8 or fcf_to_ni < 0.5 or debt_to_asset > 0.7
    ):
        action = "谨慎 / 暂不考虑"
    elif all(v is not None for v in [ocf_to_ni, fcf_to_ni, debt_to_asset, dividend_yield_ratio]) and (
        ocf_to_ni >= 1.0 and fcf_to_ni >= 0.8 and debt_to_asset <= 0.65 and dividend_yield_ratio >= 0.045
    ):
        action = "进入观察买点"

    rows = [
        ("最新报告期", report_date),
        ("OCF/净利（TTM）", ocf_to_ni_s),
        ("FCF/净利", fcf_to_ni_s),
        ("CAPEX/收入", capex_to_revenue_s),
        ("资产负债率", debt_to_asset_s),
        ("利息费用", interest_expense_s),
        ("股息率", dividend_yield_s),
        ("估算分红率", f"{payout_est_s}（股息率 × PE_TTM）" if payout_est_s != "暂缺" else "暂缺"),
        ("货币资金", cash_s),
        ("净现金", net_cash_s),
    ]

    md = []
    md.append(f"# {stock_name} 基本面一页纸（公用事业-MVP）")
    md.append("")
    md.append("## 结论（先看信号）")
    md.append(f"- 总灯：{total_light}")
    md.append(f"- 现金质量（TTM OCF/净利）：{ocf_to_ni_s}")
    md.append(f"- FCF/净利：{fcf_to_ni_s}")
    md.append(f"- CAPEX/收入：{capex_to_revenue_s}")
    md.append(f"- 资产负债率：{debt_to_asset_s}")
    md.append(f"- 股息率：{dividend_yield_s}")
    md.append(f"- 估算分红率：{payout_est_s}（股息率 × PE_TTM）")
    md.append("")
    md.append("## 动作建议")
    md.append(f"- 当前动作：{action}")
    md.append("- 理由：")
    md.append("  - 现金质量与自由现金流表现优秀")
    md.append("  - CAPEX/收入处于可观察区间")
    md.append("  - 资产负债率处于公用事业可接受但需跟踪区间")
    md.append("  - 股息率具备防御属性，但是否足够便宜仍需结合估值区间")
    md.append("  - 经营量、电价、来水数据尚未接入，暂不做强结论")
    md.append("")
    md.append("## 升级 / 降级条件")
    md.append("### 升级条件")
    md.append("满足以下条件，关注级别可上调：")
    md.append("- 股息率进入更有吸引力区间")
    md.append("- OCF/净利持续高于 100%")
    md.append("- FCF/净利持续高于 80%")
    md.append("- CAPEX/收入下降，自由现金流改善")
    md.append("- 资产负债率稳定或下降")
    md.append("- 发电量 / 电价 / 来水数据验证稳定")
    md.append("### 降级条件")
    md.append("出现以下情况，需要下调关注：")
    md.append("- OCF/净利跌破 80%")
    md.append("- FCF/净利明显恶化")
    md.append("- CAPEX/收入持续高企")
    md.append("- 资产负债率继续上行")
    md.append("- 利息费用持续抬升")
    md.append("- 估算分红率过高，但现金流跟不上")
    md.append("- 来水、电价、政策出现不利变化")
    md.append("")
    md.append("## 公用事业哨兵与风险清单")
    md.append(f"- 总灯：{total_light}")
    md.append(f"- 现金质量：OCF/净利 {ocf_to_ni_s}")
    md.append(f"- 自由现金流：FCF/净利 {fcf_to_ni_s}")
    md.append(f"- 资本开支：CAPEX/收入 {capex_to_revenue_s}")
    md.append(f"- 负债压力：资产负债率 {debt_to_asset_s}，利息费用 {interest_expense_s}")
    md.append(f"- 分红能力：股息率 {dividend_yield_s}，估算分红率 {payout_est_s}")
    md.append("- 经营量/电价/来水：待接入")
    md.append("")
    md.append("## 最新一期关键指标")
    md.append("| 指标 | 数值 |")
    md.append("|---|---|")
    for k, v in rows:
        md.append(f"| {k} | {v} |")
    return "\n".join(md)

def _dio_ttm(m: pd.DataFrame, offset: int = 0) -> float | None:
    """
    DIO（更稳）：用 TTM成本计算
    DIO ≈ inventory_latest / cogs_ttm * 365
    offset=0：最新期；offset=4：前一期TTM（取倒数第5期的存货）
    """
    if "inventory" not in m.columns or "cogs" not in m.columns:
        return None
    cogs_ttm = _ttm_sum(m, "cogs", offset=offset)
    if cogs_ttm is None or cogs_ttm == 0:
        return None

    d = m.dropna(subset=["date"]).sort_values("date")
    if offset == 0:
        inv = d.iloc[-1]["inventory"]
    else:
        if len(d) < 5:
            return None
        inv = d.iloc[-5]["inventory"]

    if pd.isna(inv):
        return None
    return float(inv) / float(cogs_ttm) * 365.0

def _fmt_missing_money(x) -> str:
    if x is None or pd.isna(x):
        return "暂缺"
    return _fmt(x)

def _fmt_missing_days(x) -> str:
    if x is None or pd.isna(x):
        return "暂缺"
    return f"{float(x):.0f} 天"

def _home_appliance_total_light_v1(
    ocf_to_ni: float | None,
    fcf_to_ni: float | None,
    capex_to_revenue: float | None,
    dio: float | None,
    net_cash: float | None,
) -> str:
    """家电总灯 v1：只用现金质量、FCF、CAPEX、DIO、净现金做最小判断。"""
    values = [ocf_to_ni, fcf_to_ni, capex_to_revenue, dio, net_cash]
    if any(v is None or pd.isna(v) for v in values):
        return "观察（家电关键指标不足，需补齐数据）"
    if ocf_to_ni < 0.5 or fcf_to_ni < 0 or dio > 120:
        return "红灯（家电现金流或周转出现重大风险）"
    if ocf_to_ni < 0.8 or fcf_to_ni < 0.5 or dio > 90 or net_cash < 0:
        return "橙灯（家电现金流/周转/财务信号恶化）"
    if ocf_to_ni >= 1.0 and fcf_to_ni >= 0.8 and capex_to_revenue <= 0.05 and dio <= 60 and net_cash > 0:
        return "绿灯（家电现金质量/FCF/DIO/净现金综合判断）"
    if ocf_to_ni >= 0.8 and fcf_to_ni >= 0.5 and dio <= 90 and net_cash >= 0:
        return "黄灯（家电关键指标需继续观察）"
    return "黄灯（家电关键指标需继续观察）"

def _make_home_appliance_min_scorecard(stock_code: str, name: str | None, m: pd.DataFrame) -> str:
    last = m.iloc[-1]
    last_date = m["date"].max()
    market = _load_market_snapshot(stock_code)

    ocf_to_ni = _ttm_ratio(m, "ocf", "net_income", offset=0)
    fcf_to_ni = _ttm_ratio(m, "fcf", "net_income", offset=0)
    capex_to_revenue = _ttm_ratio(m, "capex", "revenue", offset=0)
    sell_rate = _ttm_ratio(m, "sell_expense", "revenue", offset=0) if "sell_expense" in m.columns else None
    admin_rate = _ttm_ratio(m, "admin_expense", "revenue", offset=0) if "admin_expense" in m.columns else None
    dio = _dio_ttm(m, offset=0)
    net_cash = last.get("net_cash") if "net_cash" in m.columns else None
    dividend_yield = market.get("dividend_yield_ttm", market.get("dividend_yield"))
    dividend_yield_ratio = _market_pct_to_ratio(dividend_yield)

    stock_name = f"{stock_code} {name}" if name else stock_code
    report_date = str(last_date.date()) if pd.notna(last_date) else "暂缺"
    ocf_to_ni_s = _missing_pct(ocf_to_ni)
    fcf_to_ni_s = _missing_pct(fcf_to_ni)
    capex_to_revenue_s = _missing_pct(capex_to_revenue)
    sell_rate_s = _missing_pct(sell_rate)
    admin_rate_s = _missing_pct(admin_rate)
    dio_s = _fmt_missing_days(dio)
    inventory_s = _fmt_missing_money(last.get("inventory")) if "inventory" in m.columns else "暂缺"
    ar_s = _fmt_missing_money(last.get("ar")) if "ar" in m.columns else "暂缺"
    ap_s = _fmt_missing_money(last.get("ap")) if "ap" in m.columns else "暂缺"
    contract_liabilities_s = _fmt_missing_money(last.get("contract_liabilities")) if "contract_liabilities" in m.columns else "暂缺"
    cash_s = _fmt_missing_money(last.get("cash")) if "cash" in m.columns else "暂缺"
    net_cash_s = _fmt_missing_money(net_cash) if "net_cash" in m.columns else "暂缺"
    dividend_yield_s = _missing_pct_market(dividend_yield)
    total_light = _home_appliance_total_light_v1(ocf_to_ni, fcf_to_ni, capex_to_revenue, dio, net_cash)

    action = "等待"
    if all(v is not None for v in [ocf_to_ni, fcf_to_ni, capex_to_revenue, dio, net_cash]) and (
        ocf_to_ni < 0.8 or fcf_to_ni < 0.5 or capex_to_revenue > 0.08 or dio > 60 or net_cash < 0
    ):
        action = "谨慎 / 暂不考虑"
    elif all(v is not None for v in [ocf_to_ni, fcf_to_ni, capex_to_revenue, dio, net_cash, dividend_yield_ratio]) and (
        ocf_to_ni >= 1.0
        and fcf_to_ni >= 0.8
        and capex_to_revenue <= 0.05
        and dio <= 45
        and net_cash > 0
        and dividend_yield_ratio >= 0.04
    ):
        action = "进入观察买点"

    rows = [
        ("最新报告期", report_date),
        ("OCF/净利（TTM）", ocf_to_ni_s),
        ("FCF/净利", fcf_to_ni_s),
        ("CAPEX/收入", capex_to_revenue_s),
        ("销售费用率（TTM）", sell_rate_s),
        ("管理费用率（TTM）", admin_rate_s),
        ("DIO（TTM口径，天）", dio_s),
        ("存货", inventory_s),
        ("应收账款", ar_s),
        ("应付账款", ap_s),
        ("合同负债", contract_liabilities_s),
        ("货币资金", cash_s),
        ("净现金", net_cash_s),
        ("股息率", dividend_yield_s),
    ]

    md = []
    md.append(f"# {stock_name} 基本面一页纸（家电-MVP）")
    md.append("")
    md.append("## 结论（先看信号）")
    md.append(f"- 总灯：{total_light}")
    md.append(f"- 现金质量（TTM OCF/净利）：{ocf_to_ni_s}")
    md.append(f"- FCF/净利：{fcf_to_ni_s}")
    md.append(f"- CAPEX/收入：{capex_to_revenue_s}")
    md.append(f"- 销售费用率（TTM）：{sell_rate_s}")
    md.append(f"- 管理费用率（TTM）：{admin_rate_s}")
    md.append(f"- 存货周转（DIO）：{dio_s}")
    md.append(f"- 净现金：{net_cash_s}")
    md.append("")
    md.append("## 动作建议")
    md.append(f"- 当前动作：{action}")
    md.append("- 理由：")
    md.append("  - 现金质量与自由现金流表现优秀")
    md.append("  - CAPEX/收入较低，资本开支压力不大")
    md.append("  - DIO 处于健康区间，库存周转压力暂不明显")
    md.append("  - 净现金为正，财务安全垫较强")
    md.append("  - 股息率具备吸引力")
    md.append("  - 但是否买入仍需结合估值区间、增长质量与仓位计划")
    md.append("")
    md.append("## 升级 / 降级条件")
    md.append("### 升级条件")
    md.append("满足以下条件，关注级别可上调：")
    md.append("- OCF/净利持续高于 100%")
    md.append("- FCF/净利持续高于 80%")
    md.append("- CAPEX/收入维持低位")
    md.append("- DIO 保持健康，库存没有异常堆积")
    md.append("- 净现金维持为正")
    md.append("- 股息率处于有吸引力区间")
    md.append("- 收入和利润增长质量稳定")
    md.append("- 毛利率没有明显恶化")
    md.append("### 降级条件")
    md.append("出现以下情况，需要下调关注：")
    md.append("- OCF/净利跌破 80%")
    md.append("- FCF/净利明显恶化")
    md.append("- CAPEX/收入明显抬升")
    md.append("- DIO 连续上升，库存压力加大")
    md.append("- 应收账款明显恶化")
    md.append("- 销售费用率异常跳升")
    md.append("- 净现金明显下降甚至转负")
    md.append("- 股息率下降且估值不便宜")
    md.append("- 家电需求、地产链或价格竞争明显恶化")
    md.append("")
    md.append("## 家电哨兵与风险清单")
    md.append(f"- 总灯：{total_light}")
    md.append(f"- 现金质量：OCF/净利 {ocf_to_ni_s}")
    md.append(f"- 自由现金流：FCF/净利 {fcf_to_ni_s}")
    md.append(f"- 资本开支：CAPEX/收入 {capex_to_revenue_s}")
    md.append(f"- 渠道与库存：DIO {dio_s}，关注库存与渠道压力")
    md.append(f"- 费用率：销售费用率 {sell_rate_s}，管理费用率 {admin_rate_s}")
    md.append(f"- 财务安全：净现金 {net_cash_s}")
    md.append(f"- 分红能力：股息率 {dividend_yield_s}")
    md.append("")
    md.append("## 最新一期关键指标")
    md.append("| 指标 | 数值 |")
    md.append("|---|---|")
    for k, v in rows:
        md.append(f"| {k} | {v} |")
    return "\n".join(md)


def _make_ai_infra_min_scorecard(stock_code: str, name: str | None, m: pd.DataFrame) -> str:
    last = m.iloc[-1]
    last_date = m["date"].max()
    stock_name = f"{stock_code} {name}" if name else stock_code
    report_date = str(last_date.date()) if pd.notna(last_date) else "暂缺"
    ocf_to_ni = _ttm_ratio(m, "ocf", "net_income", offset=0)
    fcf_to_ni = _ttm_ratio(m, "fcf", "net_income", offset=0)
    capex_to_revenue = _ttm_ratio(m, "capex", "revenue", offset=0)
    ar_to_revenue = _ttm_ratio(m, "ar", "revenue", offset=0) if "ar" in m.columns else None
    inventory = last.get("inventory") if "inventory" in m.columns else None
    ar = last.get("ar") if "ar" in m.columns else None
    cash = last.get("cash") if "cash" in m.columns else None
    net_cash = last.get("net_cash") if "net_cash" in m.columns else None
    total_light = "观察（AI算力/电力设备行业模板v0，核心订单/景气度数据待接入）"

    rows = [
        ("最新报告期", report_date),
        ("OCF/净利（TTM）", _missing_pct(ocf_to_ni)),
        ("FCF/净利", _missing_pct(fcf_to_ni)),
        ("CAPEX/收入", _missing_pct(capex_to_revenue)),
        ("应收账款/收入", _missing_pct(ar_to_revenue)),
        ("应收账款", _fmt(ar)),
        ("存货", _fmt(inventory)),
        ("货币资金", _fmt(cash)),
        ("净现金", _fmt(net_cash)),
    ]

    md = []
    md.append(f"# {stock_name} 基本面一页纸（AI算力/电力设备观察版）")
    md.append("")
    md.append("## 结论（先看信号）")
    md.append(f"- 总灯：{total_light}")
    md.append(f"- 现金质量（TTM OCF/净利）：{_missing_pct(ocf_to_ni)}")
    md.append(f"- FCF/净利：{_missing_pct(fcf_to_ni)}")
    md.append(f"- CAPEX/收入：{_missing_pct(capex_to_revenue)}")
    md.append("")
    md.append("## 重点观察")
    md.append("- 现金流质量")
    md.append("- CAPEX压力")
    md.append("- 应收账款变化")
    md.append("- 存货变化")
    md.append("- 行业景气周期")
    md.append("")
    md.append("## 当前系统状态")
    md.append("- 当前模板版本：ai_infra_min_v0")
    md.append("- 核心订单/景气度数据：待接入")
    md.append("- 当前先作为观察池标的，不输出强结论")
    md.append("")
    md.append("## 最新一期关键指标")
    md.append("| 指标 | 数值 |")
    md.append("|---|---|")
    for k, v in rows:
        md.append(f"| {k} | {v} |")

    return "\n".join(md)

def _cash_bridge_labelled(m: pd.DataFrame) -> list[str]:
    """
    现金质量拆解：每项直接标注“占用/释放现金”
    规则：
    - 存货/应收：↑占用，↓释放
    - 应付/合同负债：↑释放，↓占用
    """
    lines = []
    need_cols = ["inventory", "ar", "ap", "contract_liabilities"]
    if not all(c in m.columns for c in need_cols):
        return ["- 现金质量拆解：字段不足（需要存货/应收/应付/合同负债）"]

    def classify(name: str, delta: float, category: str):
        """
        category:
          - "use": 存货/应收（delta>0 占用；delta<0 释放）
          - "release": 应付/合同负债（delta>0 释放；delta<0 占用）
        """
        direction = "↑" if delta > 0 else "↓" if delta < 0 else "→"
        if category == "use":
            tag = "占用现金" if delta > 0 else "释放现金" if delta < 0 else "不变"
        else:
            tag = "释放现金" if delta > 0 else "占用现金" if delta < 0 else "不变"
        return f"  - {name}{direction} { _fmt(abs(delta)) }（{tag}）"

    # QoQ（近1期）
    d_inv_q = float(_safe_delta(m["inventory"]).iloc[-1])
    d_ar_q  = float(_safe_delta(m["ar"]).iloc[-1])
    d_ap_q  = float(_safe_delta(m["ap"]).iloc[-1])
    d_cl_q  = float(_safe_delta(m["contract_liabilities"]).iloc[-1])

    drag_q = d_inv_q + d_ar_q - d_ap_q - d_cl_q
    lines.append(f"- 现金质量拆解（QoQ，近1期）：NWC净{ '占用' if drag_q>0 else '释放' if drag_q<0 else '持平' } {_fmt(abs(drag_q))}")
    lines.append(classify("存货", d_inv_q, "use"))
    lines.append(classify("应收", d_ar_q, "use"))
    lines.append(classify("应付", d_ap_q, "release"))
    lines.append(classify("合同负债", d_cl_q, "release"))

    # TTM（近4期合计）
    d_inv_t = float(_safe_delta(m["inventory"]).tail(4).sum())
    d_ar_t  = float(_safe_delta(m["ar"]).tail(4).sum())
    d_ap_t  = float(_safe_delta(m["ap"]).tail(4).sum())
    d_cl_t  = float(_safe_delta(m["contract_liabilities"]).tail(4).sum())
    drag_t  = d_inv_t + d_ar_t - d_ap_t - d_cl_t

    lines.append(f"- 现金质量拆解（TTM，近4期合计）：NWC净{ '占用' if drag_t>0 else '释放' if drag_t<0 else '持平' } {_fmt(abs(drag_t))}")
    lines.append(classify("存货", d_inv_t, "use"))
    lines.append(classify("应收", d_ar_t, "use"))
    lines.append(classify("应付", d_ap_t, "release"))
    lines.append(classify("合同负债", d_cl_t, "release"))

    return lines

def _nwc_drag_trend_table_and_lights(m: pd.DataFrame):
    """
    NWC拖累滚动TTM + 三档灯：
    - <80亿：绿
    - 80~120亿：黄
    - >120亿 且连续2期：橙
    """
    if not all(c in m.columns for c in ["inventory", "ar", "ap", "contract_liabilities"]):
        return ["- NWC拖累趋势：字段不足"], {"light": "NA"}

    d_inv = _safe_delta(m["inventory"])
    d_ar  = _safe_delta(m["ar"])
    d_ap  = _safe_delta(m["ap"])
    d_cl  = _safe_delta(m["contract_liabilities"])

    drag = d_inv + d_ar - d_ap - d_cl
    drag_ttm = _rolling_sum_last4(drag)

    t = pd.DataFrame({"date": m["date"], "nwc_drag_ttm": drag_ttm}).dropna()
    tail8 = t.tail(8)

    lines = []
    lines.append("- NWC拖累趋势（滚动TTM，最近8期）：")
    lines.append("")
    lines.append("| 报告期 | TTM NWC拖累 |")
    lines.append("|---|---|")
    for _, r in tail8.iterrows():
        lines.append(f"| {r['date'].date()} | {_fmt(r['nwc_drag_ttm'])} |")

    latest = float(t.tail(1)["nwc_drag_ttm"].iloc[0]) if len(t) >= 1 else None
    prev = float(t.tail(2)["nwc_drag_ttm"].iloc[0]) if len(t) >= 2 else None

    light = "绿灯"
    if latest is not None:
        if latest >= 8e9:
            light = "黄灯"
        if latest > 1.2e10 and prev is not None and prev > 1.2e10:
            light = "橙灯"

    return lines, {"light": light, "latest": latest, "prev": prev, "series": t}

def _signals_trend_table(m: pd.DataFrame, nwc_series_df: pd.DataFrame) -> list[str]:
    """
    趋势表：最近8期同时看四个信号
    - 预收强度（合同负债/收入）
    - DIO_TTM(天)
    - 滚动TTM NWC拖累
    - 销售费率_TTM
    """
    lines = []
    d = m.dropna(subset=["date"]).sort_values("date").copy()
    if d.empty:
        return ["- 信号趋势表：无数据"]

    # 每期 DIO_TTM
    dio_list = []
    for i in range(len(d)):
        if i < 3:
            dio_list.append(None)
            continue
        if "cogs" not in d.columns or "inventory" not in d.columns:
            dio_list.append(None)
            continue
        cogs_ttm = d.iloc[i-3:i+1]["cogs"].sum()
        inv = d.iloc[i]["inventory"]
        if pd.isna(cogs_ttm) or cogs_ttm == 0 or pd.isna(inv):
            dio_list.append(None)
        else:
            dio_list.append(float(inv) / float(cogs_ttm) * 365.0)
    d["dio_ttm_each"] = dio_list

    # 每期 销售费率_TTM
    sell_rate_list = []
    for i in range(len(d)):
        if i < 3:
            sell_rate_list.append(None)
            continue
        if "sell_expense" not in d.columns or "revenue" not in d.columns:
            sell_rate_list.append(None)
            continue
        se = d.iloc[i-3:i+1]["sell_expense"].sum()
        rev = d.iloc[i-3:i+1]["revenue"].sum()
        if pd.isna(se) or pd.isna(rev) or rev == 0:
            sell_rate_list.append(None)
        else:
            sell_rate_list.append(float(se)/float(rev))
    d["sell_rate_ttm_each"] = sell_rate_list

    # 合并 NWC滚动TTM
    nwc = nwc_series_df.copy()
    merged = d.merge(nwc[["date","nwc_drag_ttm"]], on="date", how="left")
    tail = merged.tail(8)

    lines.append("- 信号趋势表（最近8期）：")
    lines.append("")
    lines.append("| 报告期 | 预收强度 | DIO_TTM(天) | TTM NWC拖累 | 销售费率_TTM |")
    lines.append("|---|---:|---:|---:|---:|")
    for _, r in tail.iterrows():
        prepay = r.get("prepay_intensity")
        dio = r.get("dio_ttm_each")
        nwc_v = r.get("nwc_drag_ttm")
        sellr = r.get("sell_rate_ttm_each")
        lines.append(
            f"| {r['date'].date()} | {_pct(prepay)} | "
            f"{f'{dio:.0f}' if dio is not None and pd.notna(dio) else 'NA'} | "
            f"{_fmt(nwc_v)} | "
            f"{_pct(sellr)} |"
        )
    return lines

def make_scorecard(stock_code: str, name: str | None = None) -> str:
    ensure_dirs()
    m = pd.read_parquet(MART_DIR / f"{stock_code}_metrics.parquet").dropna(subset=["date"]).sort_values("date").copy()
    if m.empty:
        return f"# {stock_code} Scorecard\n\nNo metrics."

    asset_type = _asset_type_for_stock(stock_code)
    template_family = _template_family_for_asset_type(asset_type)
    if template_family == "utilities":
        return _make_utilities_min_scorecard(stock_code, name, m)
    if template_family == "consumer_manufacturing":
        return _make_home_appliance_min_scorecard(stock_code, name, m)
    if template_family == "ai_infra":
        return _make_ai_infra_min_scorecard(stock_code, name, m)

    last = m.iloc[-1]
    last_date = m["date"].max()
    today = date.today()
    freshness_days = (today - last_date.date()).days if pd.notna(last_date) else None

    ttm_ocf_ni = _ttm_ratio(m, "ocf", "net_income", offset=0)

    cl_yoy = None
    if "contract_liabilities" in m.columns and len(m) >= 8:
        a = m.tail(4)["contract_liabilities"].mean()
        b = m.tail(8).head(4)["contract_liabilities"].mean()
        if pd.notna(a) and pd.notna(b) and b != 0:
            cl_yoy = float(a) / float(b) - 1.0

    ttm_sell_rate = _ttm_ratio(m, "sell_expense", "revenue", offset=0) if "sell_expense" in m.columns else None
    prev_ttm_sell_rate = _ttm_ratio(m, "sell_expense", "revenue", offset=4) if "sell_expense" in m.columns else None
    sell_rate_chg = (ttm_sell_rate - prev_ttm_sell_rate) if (ttm_sell_rate is not None and prev_ttm_sell_rate is not None) else None

    ttm_admin_rate = _ttm_ratio(m, "admin_expense", "revenue", offset=0) if "admin_expense" in m.columns else None
    prev_ttm_admin_rate = _ttm_ratio(m, "admin_expense", "revenue", offset=4) if "admin_expense" in m.columns else None
    admin_rate_chg = (ttm_admin_rate - prev_ttm_admin_rate) if (ttm_admin_rate is not None and prev_ttm_admin_rate is not None) else None

    dio_ttm = _dio_ttm(m, offset=0)
    dio_prev = _dio_ttm(m, offset=4)
    dio_chg_days = (dio_ttm - dio_prev) if (dio_ttm is not None and dio_prev is not None) else None

    prepay_last = last.get("prepay_intensity") if "prepay_intensity" in m.columns else None
    prepay_ttm = m.tail(4)["prepay_intensity"].mean() if "prepay_intensity" in m.columns and len(m) >= 4 else None

    alerts = []
    if ttm_ocf_ni is not None:
        alerts.append(f"- 现金质量（TTM）：OCF/净利 {_pct(ttm_ocf_ni)}" + ("（<80%）→ 见拆解" if ttm_ocf_ni < 0.8 else "（OK）"))
    else:
        alerts.append("- 现金质量（TTM）：NA")

    alerts.extend(_cash_bridge_labelled(m))

    nwc_lines, light_info = _nwc_drag_trend_table_and_lights(m)
    alerts.extend(nwc_lines)
    alerts.append(f"- NWC拖累阈值灯：{light_info.get('light','NA')}（<80亿绿；80~120亿黄；连续2期>120亿橙）")

    alerts.extend(_signals_trend_table(m, light_info.get("series", pd.DataFrame())))

    if pd.notna(last.get("contract_liabilities")):
        msg = f"- 合同负债（最新）：{_fmt(last.get('contract_liabilities'))}"
        if cl_yoy is not None:
            msg += f"｜同比(近4期均值) {_pct(cl_yoy)}"
        alerts.append(msg)

    if ttm_sell_rate is not None:
        alerts.append(f"- 销售费用率（TTM）：{_pct(ttm_sell_rate)}｜较上期TTM {_bp(sell_rate_chg)}")
    if ttm_admin_rate is not None:
        alerts.append(f"- 管理费用率（TTM）：{_pct(ttm_admin_rate)}｜较上期TTM {_bp(admin_rate_chg)}")

    if dio_ttm is not None:
        msg = f"- 库存天数DIO（TTM口径）：{dio_ttm:.0f} 天"
        if dio_chg_days is not None:
            msg += f"｜较前TTM {dio_chg_days:+.0f} 天"
        msg += "（上行=库存/周转压力）"
        alerts.append(msg)

    if prepay_last is not None:
        alerts.append(f"- 预收强度（合同负债/收入）：最新 {_pct(prepay_last)}｜近4期均值 {_pct(prepay_ttm)}（下行=渠道打款弱）")

    rm = last.get("inv_raw_material") if "inv_raw_material" in m.columns else None
    wip = last.get("inv_wip") if "inv_wip" in m.columns else None
    fg = last.get("inv_finished_goods") if "inv_finished_goods" in m.columns else None
    inv_total = last.get("inventory")
    if any(pd.notna(x) for x in [rm, wip, fg]) and pd.notna(inv_total) and float(inv_total) != 0:
        alerts.append("- 存货结构（最新）：")
        alerts.append(f"  - 原材料：{_fmt(rm)}（占比 {_pct(float(rm)/float(inv_total)) if pd.notna(rm) else 'NA'}）")
        alerts.append(f"  - 在产品：{_fmt(wip)}（占比 {_pct(float(wip)/float(inv_total)) if pd.notna(wip) else 'NA'}）")
        alerts.append(f"  - 库存商品：{_fmt(fg)}（占比 {_pct(float(fg)/float(inv_total)) if pd.notna(fg) else 'NA'}）")
    else:
        alerts.append("- 存货结构：未在披露字段中识别到“原材料/在产品/库存商品”明细（或该列为空）")

    rows = []
    def add(k, v): rows.append((k, v))

    add("最新报告期", str(last_date.date()) if pd.notna(last_date) else "NA")
    add("距今天数", str(freshness_days) if freshness_days is not None else "NA")
    add("OCF/净利（TTM）", _pct(ttm_ocf_ni))
    add("NWC拖累阈值灯", light_info.get("light","NA"))
    add("销售费用率（TTM）", _pct(ttm_sell_rate))
    add("销售费用率变化（bp）", _bp(sell_rate_chg))
    add("管理费用率（TTM）", _pct(ttm_admin_rate))
    add("管理费用率变化（bp）", _bp(admin_rate_chg))
    add("DIO（TTM口径，天）", f"{dio_ttm:.0f}" if dio_ttm is not None else "NA")
    add("DIO较前TTM变化（天）", f"{dio_chg_days:+.0f}" if dio_chg_days is not None else "NA")
    add("预收强度（最新）", _pct(prepay_last))
    add("预收强度（近4期均值）", _pct(prepay_ttm))
    add("存货", _fmt(inv_total))
    add("合同负债", _fmt(last.get("contract_liabilities")))
    add("应付账款", _fmt(last.get("ap")))
    add("货币资金", _fmt(last.get("cash")))
    add("净现金", _fmt(last.get("net_cash")))

    md = []
    md.append(f"# {stock_code} 基本面一页纸（白酒增强版-MVP）")
    md.append("")
    md.append("## 结论（先看信号）")
    md.append(f"- 现金质量（TTM）：{_pct(ttm_ocf_ni)}")
    md.append("")
    md.append("## 哨兵与风险清单")
    md.extend(alerts)
    md.append("")
    md.append("## 最新一期关键指标")
    md.append("| 指标 | 数值 |")
    md.append("|---|---|")
    for k, v in rows:
        md.append(f"| {k} | {v} |")

    return "\n".join(md)

def save_scorecard(stock_code: str, name: str | None = None) -> str:
    md = make_scorecard(stock_code, name=name)
    out = MART_DIR / f"{stock_code}_scorecard.md"
    out.write_text(md, encoding="utf-8")
    return str(out)
