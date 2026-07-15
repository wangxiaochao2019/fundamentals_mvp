import time
import pandas as pd
import akshare as ak
from .config import RAW_DIR, ensure_dirs

SYMBOL_MAP = {
    "balance": "资产负债表",
    "income": "利润表",
    "cashflow": "现金流量表",
}

def fetch_one_statement(stock_code: str, statement: str, sleep_sec: float = 1.0) -> pd.DataFrame:
    symbol = SYMBOL_MAP[statement]
    df = ak.stock_financial_report_sina(stock=stock_code, symbol=symbol)
    time.sleep(sleep_sec)
    return df

def save_raw_parquet(df: pd.DataFrame, stock_code: str, statement: str):
    ensure_dirs()
    out = RAW_DIR / f"{stock_code}_{statement}_sina.parquet"
    df.to_parquet(out, index=False)

def fetch_and_save_raw(stock_code: str, sleep_sec: float = 1.0):
    for st in ("income", "balance", "cashflow"):
        df = fetch_one_statement(stock_code, st, sleep_sec=sleep_sec)
        save_raw_parquet(df, stock_code, st)
