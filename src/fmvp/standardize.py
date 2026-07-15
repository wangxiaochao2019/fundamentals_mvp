import pandas as pd
from .config import RAW_DIR, STD_DIR, ensure_dirs

def _load_raw(stock_code: str, statement: str) -> pd.DataFrame:
    p = RAW_DIR / f"{stock_code}_{statement}_sina.parquet"
    return pd.read_parquet(p)

def _col_by_contains(df: pd.DataFrame, must_have: list[str]) -> str | None:
    for c in df.columns:
        name = str(c)
        if all(k in name for k in must_have):
            return c
    return None


def _finalize_std_df(df: pd.DataFrame) -> pd.DataFrame:
    """
    Normalize date for std parquet outputs:
    - parse date
    - drop invalid date rows
    - sort by date
    - de-duplicate by date (keep last) for one-to-one downstream merge
    """
    out = df.copy()
    if "date" not in out.columns:
        out["date"] = pd.NaT
    out["date"] = pd.to_datetime(out["date"], errors="coerce")
    out = out.dropna(subset=["date"])
    out = out.sort_values("date")
    out = out.drop_duplicates(subset=["date"], keep="last")
    return out.reset_index(drop=True)

def _standardize_income(df: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame()
    out["date"] = pd.to_datetime(df["报告日"], errors="coerce") if "报告日" in df.columns else pd.NaT

    if "营业收入" in df.columns:
        out["revenue"] = pd.to_numeric(df["营业收入"], errors="coerce")
    elif "营业总收入" in df.columns:
        out["revenue"] = pd.to_numeric(df["营业总收入"], errors="coerce")

    mapping = {
        "营业成本": "cogs",
        "营业利润": "ebit",
        "利润总额": "pretax_profit",
        "所得税费用": "tax_expense",
        "销售费用": "sell_expense",
        "管理费用": "admin_expense",
        "财务费用": "fin_expense",
    }
    for src, dst in mapping.items():
        if src in df.columns:
            out[dst] = pd.to_numeric(df[src], errors="coerce")

    if "归属于母公司所有者的净利润" in df.columns:
        out["net_income"] = pd.to_numeric(df["归属于母公司所有者的净利润"], errors="coerce")
    elif "净利润" in df.columns:
        out["net_income"] = pd.to_numeric(df["净利润"], errors="coerce")

    return out

def _standardize_balance(df: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame()
    out["date"] = pd.to_datetime(df["报告日"], errors="coerce") if "报告日" in df.columns else pd.NaT

    mapping = {
        "货币资金": "cash",
        "应收账款": "ar",
        "存货": "inventory",
        "应付账款": "ap",
        "合同负债": "contract_liabilities",
        "在建工程合计": "cip",
        "短期借款": "st_debt",
        "长期借款": "lt_debt",
        "资产总计": "total_assets",
        "负债合计": "total_liabilities",
        "所有者权益(或股东权益)合计": "equity",
        "归属于母公司股东权益合计": "equity",
    }
    for src, dst in mapping.items():
        if src in df.columns:
            out[dst] = pd.to_numeric(df[src], errors="coerce")

    # 公用事业增长管线：固定资产净值缺失时回退到“固定资产及清理合计”
    ppe_net = pd.to_numeric(df["固定资产净值"], errors="coerce") if "固定资产净值" in df.columns else pd.Series([pd.NA] * len(df))
    ppe_total = pd.to_numeric(df["固定资产及清理合计"], errors="coerce") if "固定资产及清理合计" in df.columns else pd.Series([pd.NA] * len(df))
    out["ppe"] = ppe_net.fillna(ppe_total)

    # ✅ 存货结构探测：原材料 / 在产品 / 库存商品（成品）
    # 新浪列名可能不同，用关键词匹配
    c_rm  = _col_by_contains(df, ["原材料"])
    c_wip = _col_by_contains(df, ["在产品"])
    c_fg  = _col_by_contains(df, ["库存商品"])

    if c_rm is not None:
        out["inv_raw_material"] = pd.to_numeric(df[c_rm], errors="coerce")
    if c_wip is not None:
        out["inv_wip"] = pd.to_numeric(df[c_wip], errors="coerce")
    if c_fg is not None:
        out["inv_finished_goods"] = pd.to_numeric(df[c_fg], errors="coerce")

    # ✅ 有息负债：缺失当 0，避免 NA
    st = out["st_debt"].fillna(0) if "st_debt" in out.columns else pd.Series([0] * len(out), index=out.index)
    lt = out["lt_debt"].fillna(0) if "lt_debt" in out.columns else pd.Series([0] * len(out), index=out.index)
    out["interest_bearing_debt"] = st + lt

    # 公用事业增长管线字段：即使源数据缺失，也保留列（NaN）
    if "cip" not in out.columns:
        out["cip"] = pd.NA
    if "ppe" not in out.columns:
        out["ppe"] = pd.NA

    return out

def _standardize_cashflow(df: pd.DataFrame) -> pd.DataFrame:
    out = pd.DataFrame()
    out["date"] = pd.to_datetime(df["报告日"], errors="coerce") if "报告日" in df.columns else pd.NaT

    if "经营活动产生的现金流量净额" in df.columns:
        out["ocf"] = pd.to_numeric(df["经营活动产生的现金流量净额"], errors="coerce")
    else:
        col_ocf = _col_by_contains(df, ["经营活动产生", "净额"]) or _col_by_contains(df, ["经营活动产生", "现金流量"])
        if col_ocf is not None:
            out["ocf"] = pd.to_numeric(df[col_ocf], errors="coerce")

    col_capex = _col_by_contains(df, ["购建固定资产", "长期资产", "支付"])
    if col_capex is not None:
        out["capex_cash_paid"] = pd.to_numeric(df[col_capex], errors="coerce")

    col_div = _col_by_contains(df, ["分配股利", "偿付"]) or _col_by_contains(df, ["分配股利"])
    if col_div is not None:
        out["div_interest_cash_paid"] = pd.to_numeric(df[col_div], errors="coerce")

    return out

def standardize_all(stock_code: str):
    ensure_dirs()

    income_raw = _load_raw(stock_code, "income")
    bal_raw = _load_raw(stock_code, "balance")
    cf_raw = _load_raw(stock_code, "cashflow")

    income = _finalize_std_df(_standardize_income(income_raw))
    balance = _finalize_std_df(_standardize_balance(bal_raw))
    cashflow = _finalize_std_df(_standardize_cashflow(cf_raw))

    income.to_parquet(STD_DIR / f"{stock_code}_income_std.parquet", index=False)
    balance.to_parquet(STD_DIR / f"{stock_code}_balance_std.parquet", index=False)
    cashflow.to_parquet(STD_DIR / f"{stock_code}_cashflow_std.parquet", index=False)
