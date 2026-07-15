from __future__ import annotations

import time
from pathlib import Path
import pandas as pd
import akshare as ak

from .config import RAW_DIR, ensure_dirs

def _normalize_report_date_col(df: pd.DataFrame) -> pd.DataFrame:
    """
    AKShare stock_financial_report_sina 常见日期列名：'报表日期'
    我们统一成：'报告日'（与你现有 standardize.py 口径一致）
    """
    if df is None or df.empty:
        return df

    cols = list(df.columns)
    # 常见：报表日期 / 报告日期 / 报告期
    for c in ["报告日", "报表日期", "报告日期", "报告期"]:
        if c in cols:
            if c != "报告日":
                df = df.rename(columns={c: "报告日"})
            break
    return df

def _fetch_one(stock_code: str, symbol: str, retries: int = 3, sleep_sec: float = 2.0) -> pd.DataFrame:
    last_err = None
    for i in range(retries):
        try:
            df = ak.stock_financial_report_sina(stock=stock_code, symbol=symbol)
            df = _normalize_report_date_col(df)
            return df
        except Exception as e:
            last_err = e
            # 递增退避
            time.sleep(max(0.5, sleep_sec) * (i + 1))
    raise RuntimeError(f"fetch failed: stock={stock_code}, symbol={symbol}, err={last_err}")

def fetch_and_save_raw(stock_code: str, sleep_sec: float = 2.0) -> None:
    """
    真实抓取版：
    - 通过 AKShare: stock_financial_report_sina 拉取三大报表
    - 保存到 data/raw/*_sina.parquet
    """
    ensure_dirs()

    mapping = {
        "income": "利润表",
        "balance": "资产负债表",
        "cashflow": "现金流量表",
    }

    out_paths = {
        "income": RAW_DIR / f"{stock_code}_income_sina.parquet",
        "balance": RAW_DIR / f"{stock_code}_balance_sina.parquet",
        "cashflow": RAW_DIR / f"{stock_code}_cashflow_sina.parquet",
    }

    # 依次抓取，避免过快
    for k, sym in mapping.items():
        df = _fetch_one(stock_code, sym, retries=3, sleep_sec=sleep_sec)
        # 有些列里会出现奇怪的不可见字符，先做一次列名清洗
        df.columns = [str(c).strip().replace("\u200b", "").replace("\ufeff", "") for c in df.columns]
        df.to_parquet(out_paths[k], index=False)
        time.sleep(max(0.0, float(sleep_sec)))
