import pandas as pd
from .config import STD_DIR, MART_DIR, ensure_dirs

def load_std(stock_code: str):
    inc = pd.read_parquet(STD_DIR / f"{stock_code}_income_std.parquet")
    bal = pd.read_parquet(STD_DIR / f"{stock_code}_balance_std.parquet")
    cf  = pd.read_parquet(STD_DIR / f"{stock_code}_cashflow_std.parquet")
    return inc, bal, cf

def compute_metrics(stock_code: str) -> pd.DataFrame:
    ensure_dirs()
    inc, bal, cf = load_std(stock_code)

    df = inc.merge(bal, on="date", how="inner").merge(cf, on="date", how="inner")
    df = df.sort_values("date")

    # 利润率
    if "revenue" in df.columns and "cogs" in df.columns:
        df["gross_margin"] = (df["revenue"] - df["cogs"]) / df["revenue"]
    if "ebit" in df.columns and "revenue" in df.columns:
        df["ebit_margin"] = df["ebit"] / df["revenue"]
    if "net_income" in df.columns and "revenue" in df.columns:
        df["net_margin"] = df["net_income"] / df["revenue"]

    # 费用率
    if "sell_expense" in df.columns and "revenue" in df.columns:
        df["sell_expense_rate"] = df["sell_expense"] / df["revenue"]
    if "admin_expense" in df.columns and "revenue" in df.columns:
        df["admin_expense_rate"] = df["admin_expense"] / df["revenue"]

    # 现金质量（单期）
    if "ocf" in df.columns and "net_income" in df.columns:
        df["ocf_to_ni"] = df["ocf"] / df["net_income"].replace(0, pd.NA)

    # CAPEX & FCF
    if "capex_cash_paid" in df.columns:
        df["capex"] = df["capex_cash_paid"].abs()
        if "ocf" in df.columns:
            df["fcf"] = df["ocf"] - df["capex"]

    # 杠杆
    if "cash" in df.columns and "interest_bearing_debt" in df.columns:
        df["net_cash"] = df["cash"] - df["interest_bearing_debt"]

    # ✅ DIO 近似（库存天数）：inventory / cogs * 365
    if "inventory" in df.columns and "cogs" in df.columns:
        df["dio_days"] = (df["inventory"] / df["cogs"].replace(0, pd.NA)) * 365

    # ✅ 预收强度：合同负债 / 收入
    if "contract_liabilities" in df.columns and "revenue" in df.columns:
        df["prepay_intensity"] = df["contract_liabilities"] / df["revenue"].replace(0, pd.NA)

    keep_cols = [
        "date",
        "revenue","cogs","ebit","net_income",
        "gross_margin","ebit_margin","net_margin",
        "sell_expense","admin_expense","fin_expense","sell_expense_rate","admin_expense_rate",
        "ocf","capex","fcf","ocf_to_ni",
        "cash","interest_bearing_debt","net_cash",
        "ar","inventory","ap","contract_liabilities","equity","cip","ppe",
        "dio_days","prepay_intensity",
        "inv_raw_material","inv_wip","inv_finished_goods",
    ]
    keep_cols = [c for c in keep_cols if c in df.columns]
    out = df[keep_cols].copy()

    out.to_parquet(MART_DIR / f"{stock_code}_metrics.parquet", index=False)
    return out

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

def simple_flags(metrics: pd.DataFrame) -> dict:
    m = metrics.dropna(subset=["date"]).sort_values("date")
    if m.empty:
        return {"error": "no_metrics"}

    flags = {}
    ttm = _ttm_ratio(m, "ocf", "net_income", offset=0)
    if ttm is not None and ttm < 0.8:
        flags["cash_quality"] = f"TTM OCF/净利偏低（{ttm:.2f} < 0.80）：需拆解营运资本/税费/合同负债波动"
    return flags
