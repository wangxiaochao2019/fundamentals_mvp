from __future__ import annotations

from pathlib import Path
from typing import List

import pandas as pd

DATA_DIR = Path("data")
MARTS_DIR = DATA_DIR / "marts"


def _safe_num(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce")


def cum_to_single_quarter(df: pd.DataFrame, cols: List[str]) -> pd.DataFrame:
    """
    把“年内累计(YTD)”转换成“单季值”：
    - 同一年：单季 = 本期累计 - 上期累计
    - 跨年：单季 = 本期累计（因为年初会清零重新累计）
    """
    out = df.sort_values("date").copy()
    if "date" not in out.columns:
        raise ValueError("cum_to_single_quarter requires a 'date' column")

    out["date"] = pd.to_datetime(out["date"])
    y = out["date"].dt.year

    for c in cols:
        if c not in out.columns:
            continue
        s = _safe_num(out[c])
        prev = s.shift(1)
        same_year = (y == y.shift(1))
        single = s.where(~same_year, s - prev)
        out[c + "_q"] = single

    return out


def add_ttm_from_q(df: pd.DataFrame, base_cols: List[str]) -> pd.DataFrame:
    """用单季值 *_q 滚动4期求和得到 *_ttm"""
    out = df.sort_values("date").copy()
    for c in base_cols:
        q = c + "_q"
        if q not in out.columns:
            continue
        out[c + "_ttm"] = _safe_num(out[q]).rolling(4).sum()
    return out


def fix_metrics_ttm(stock: str, in_place: bool = True) -> Path:
    """
    修复 data/marts/<stock>_metrics.parquet：
    - 生成 *_q（单季）
    - 生成 *_ttm（真实TTM）
    - 生成 ocf_to_ni_ttm
    默认写回原 parquet（in_place=True）
    """
    p = MARTS_DIR / f"{stock}_metrics.parquet"
    if not p.exists():
        raise FileNotFoundError(f"metrics not found: {p}. Run: fmvp run {stock} --sleep 2.0 --name XXX")

    df = pd.read_parquet(p).sort_values("date")

    cols = [
        "revenue", "cogs", "ebit", "net_income",
        "ocf", "capex", "fcf",
        "sell_expense", "admin_expense",
    ]

    df = cum_to_single_quarter(df, cols)

    # 兜底：用 OCF_q - CAPEX_q 重新定义 FCF_q（避免原始fcf字段不一致）
    if "ocf_q" in df.columns and "capex_q" in df.columns:
        df["fcf_q"] = _safe_num(df["ocf_q"]) - _safe_num(df["capex_q"])

    # 真实TTM
    df = add_ttm_from_q(df, ["revenue", "ocf", "capex", "fcf", "net_income"])

    # 现金质量（TTM）
    if "ocf_ttm" in df.columns and "net_income_ttm" in df.columns:
        df["ocf_to_ni_ttm"] = _safe_num(df["ocf_ttm"]) / _safe_num(df["net_income_ttm"])

    out_path = p if in_place else (MARTS_DIR / f"{stock}_metrics_fixed.parquet")
    df.to_parquet(out_path, index=False)
    return out_path
