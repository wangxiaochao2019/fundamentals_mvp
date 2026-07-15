from __future__ import annotations

from datetime import datetime
from pathlib import Path
import json
import multiprocessing as mp

from fmvp.vlow import (
    MarketSnapshot,
    ak,
    _fetch_spot_with_retry,
    _pick_col,
    _to_float,
    fetch_market_snapshot_from_akshare,
    load_market_snapshot_cache,
)


MARTS_DIR = Path("data/marts")


def _snapshot_path(stock: str) -> Path:
    return MARTS_DIR / f"{str(stock).zfill(6)}_market_snapshot.json"


def _write_market_snapshot(stock: str, ms, source: str) -> Path:
    ticker = str(stock).zfill(6)
    out = _snapshot_path(ticker)
    out.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "stock": ticker,
        "price": float(ms.price),
        "pe_ttm": float(ms.pe_ttm),
        "dividend_yield_ttm": float(ms.dividend_yield_ttm),
        "eps_ttm": float(ms.eps_ttm),
        "dividend_ttm": float(ms.dividend_ttm),
        "asof": str(ms.asof),
        "source": source,
        "created_at": datetime.now().isoformat(timespec="seconds"),
    }
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def save_market_snapshot(stock: str) -> tuple[bool, Path | None, str]:
    """
    自动拉取并保存单只股票 market_snapshot。
    失败时若已有缓存，则标准化重写缓存；否则返回失败原因。
    """
    ticker = str(stock).zfill(6)
    try:
        ms = fetch_market_snapshot_from_akshare(ticker)
        out = _write_market_snapshot(ticker, ms, source="akshare/eastmoney")
        return True, out, "ok"
    except Exception as e:
        try:
            ms = fetch_market_snapshot_from_value_history(ticker)
            out = _write_market_snapshot(ticker, ms, source="akshare/eastmoney_value+dividend")
            return True, out, "ok"
        except Exception:
            pass
        cached = load_market_snapshot_cache(ticker)
        if cached is not None:
            out = _write_market_snapshot(ticker, cached, source=f"cache ({e})")
            return True, out, "cache"
        return False, None, str(e)


def save_market_snapshots(stocks: list[str]) -> list[dict]:
    results = []
    for stock in stocks:
        ticker = str(stock).zfill(6)
        ok, path, message = _save_market_snapshot_with_timeout(ticker, timeout_seconds=25)
        results.append({
            "stock": ticker,
            "ok": ok,
            "path": str(path) if path else "",
            "message": message,
        })
    return results


def _save_market_snapshot_with_timeout(stock: str, timeout_seconds: int) -> tuple[bool, Path | None, str]:
    queue: mp.Queue = mp.Queue()
    proc = mp.Process(target=_market_snapshot_worker, args=(str(stock).zfill(6), queue))
    proc.start()
    proc.join(timeout_seconds)
    if proc.is_alive():
        proc.terminate()
        proc.join(3)
        cached = load_market_snapshot_cache(stock)
        if cached is not None:
            out = _write_market_snapshot(stock, cached, source="cache (fetch timeout)")
            return True, out, "cache"
        return False, None, f"fetch timeout after {timeout_seconds}s"
    try:
        result = queue.get_nowait()
    except Exception:
        cached = load_market_snapshot_cache(stock)
        if cached is not None:
            out = _write_market_snapshot(stock, cached, source="cache (empty worker result)")
            return True, out, "cache"
        return False, None, "empty worker result"
    if result.get("ok"):
        return True, Path(result["path"]), result.get("message", "ok")
    cached = load_market_snapshot_cache(stock)
    if cached is not None:
        out = _write_market_snapshot(stock, cached, source=f"cache ({result.get('message', 'fetch failed')})")
        return True, out, "cache"
    return False, None, result.get("message", "fetch failed")


def _market_snapshot_worker(stock: str, queue) -> None:
    try:
        ms = fetch_market_snapshot_from_value_history(stock)
        out = _write_market_snapshot(stock, ms, source="akshare/eastmoney_value+dividend")
        queue.put({"ok": True, "path": str(out), "message": "ok"})
    except Exception as e:
        queue.put({"ok": False, "message": str(e)})


def _save_market_snapshot_from_spot_df(stock: str, df) -> tuple[bool, Path | None, str]:
    ticker = str(stock).zfill(6)
    try:
        code_col = _pick_col(df, ["代码", "code", "股票代码"])
        if code_col is None:
            raise RuntimeError("Cannot find stock code column in spot output.")
        row = df.loc[df[code_col].astype(str) == ticker]
        if row.empty:
            raise RuntimeError(f"Stock {ticker} not found in spot data.")
        r = row.iloc[0]

        price_col = _pick_col(df, ["最新价", "最新", "现价", "price"])
        pe_ttm_col = _pick_col(df, ["市盈率(TTM)", "市盈率TTM", "市盈率-ttm", "pe_ttm", "市盈率"])
        dy_col = _pick_col(df, ["股息率(TTM)", "股息率TTM", "股息率", "dividend_yield", "股息率-ttm"])
        if price_col is None or pe_ttm_col is None or dy_col is None:
            raise RuntimeError(f"Cannot locate needed market columns: {list(df.columns)}")

        price = _to_float(r[price_col])
        pe_ttm = _to_float(r[pe_ttm_col])
        dy = _to_float(r[dy_col])
        if price is None or pe_ttm is None or pe_ttm == 0:
            raise RuntimeError(f"Bad market data: price={price}, pe_ttm={pe_ttm}")
        if dy is None:
            dy = 0.0
        if dy > 1.0:
            dy = dy / 100.0

        ms = MarketSnapshot(
            price=float(price),
            pe_ttm=float(pe_ttm),
            dividend_yield_ttm=float(dy),
            eps_ttm=float(price) / float(pe_ttm),
            dividend_ttm=float(price) * float(dy),
            asof=datetime.now().date().isoformat(),
            source="akshare/eastmoney",
        )
        out = _write_market_snapshot(ticker, ms, source="akshare/eastmoney")
        return True, out, "ok"
    except Exception as e:
        cached = load_market_snapshot_cache(ticker)
        if cached is not None:
            out = _write_market_snapshot(ticker, cached, source=f"cache ({e})")
            return True, out, "cache"
        return False, None, str(e)


def fetch_market_snapshot_from_value_history(stock_code: str) -> MarketSnapshot:
    if ak is None:
        raise RuntimeError("akshare is not installed or failed to import.")

    value_df = ak.stock_value_em(symbol=str(stock_code))
    if value_df.empty:
        raise RuntimeError(f"No valuation history for {stock_code}")
    latest = value_df.iloc[-1]
    price = _to_float(latest.get("当日收盘价"))
    pe_ttm = _to_float(latest.get("PE(TTM)"))
    if price is None or pe_ttm is None or pe_ttm == 0:
        raise RuntimeError(f"Bad valuation history for {stock_code}: price={price}, pe_ttm={pe_ttm}")

    dividend_ttm = _fetch_dividend_ttm_per_share(stock_code, latest.get("数据日期"))
    dividend_yield = dividend_ttm / float(price) if dividend_ttm is not None and price else 0.0
    return MarketSnapshot(
        price=float(price),
        pe_ttm=float(pe_ttm),
        dividend_yield_ttm=float(dividend_yield),
        eps_ttm=float(price) / float(pe_ttm),
        dividend_ttm=float(dividend_ttm or 0.0),
        asof=str(latest.get("数据日期") or datetime.now().date().isoformat()),
        source="akshare/eastmoney_value+dividend",
    )


def _fetch_dividend_ttm_per_share(stock_code: str, asof) -> float | None:
    try:
        import pandas as pd

        div_df = ak.stock_history_dividend_detail(symbol=str(stock_code), indicator="分红")
        if div_df.empty or "派息" not in div_df.columns:
            return None
        df = div_df.copy()
        if "除权除息日" in df.columns:
            df["除权除息日"] = pd.to_datetime(df["除权除息日"], errors="coerce")
            asof_date = pd.to_datetime(asof, errors="coerce")
            if pd.isna(asof_date):
                asof_date = pd.Timestamp.today()
            cutoff = asof_date - pd.Timedelta(days=370)
            recent = df[(df["除权除息日"].notna()) & (df["除权除息日"] <= asof_date) & (df["除权除息日"] >= cutoff)]
            if recent.empty:
                recent = df[df["除权除息日"].notna()].sort_values("除权除息日", ascending=False).head(2)
        else:
            recent = df.head(2)
        payments = []
        for value in recent.get("派息", []):
            number = _to_float(value)
            if number is not None:
                payments.append(number / 10.0)
        if not payments:
            return None
        return float(sum(payments))
    except Exception:
        return None
