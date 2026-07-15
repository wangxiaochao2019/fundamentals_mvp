from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pandas as pd


MANUAL_DIR = Path("data") / "manual"
OUT_CSV = MANUAL_DIR / "utilities_operating_metrics.csv"

# Canonical columns expected by utilities.py merge logic
CANON_COLS = [
    "ticker",
    "date",
    "generation_kwh",
    "utilization_hours",
    "ongrid_price",
    "inflow_tag",
    "nuclear_uptime",
]

BOOT_COLS = [
    "stock",
    "date",
    "generation_kwh",
    "utilization_hours",
    "ongrid_price",
    "inflow_tag",
    "nuclear_uptime",
]


@dataclass
class ImportResult:
    ticker: str
    src: str
    rows_in: int
    rows_out: int
    out_path: str
    preview: pd.DataFrame


def _norm_stock(v: object) -> str:
    s = str(v).strip()
    if s.isdigit() and len(s) <= 6:
        return s.zfill(6)
    return s


def _infer_utilities_type(stock: str, utilities_type: Optional[str] = None) -> str:
    if utilities_type:
        t = str(utilities_type).strip().lower()
        if t in {"hydro", "nuclear"}:
            return t
    s = _norm_stock(stock)
    # 先覆盖已知标的，默认按 hydro 处理
    if s in {"003816", "601985"}:
        return "nuclear"
    return "hydro"


def bootstrap_utilities_operating_rows(
    stock: str,
    dates: list[str],
    default_nuclear_uptime: Optional[float] = None,
    utilities_type: Optional[str] = None,
) -> tuple[int, int]:
    MANUAL_DIR.mkdir(parents=True, exist_ok=True)

    if OUT_CSV.exists():
        base = pd.read_csv(OUT_CSV, dtype=str).fillna("")
    else:
        base = pd.DataFrame(columns=BOOT_COLS)

    # normalize key cols for compatibility with older files
    if "stock" not in base.columns:
        if "ticker" in base.columns:
            base["stock"] = base["ticker"].astype(str)
        else:
            base["stock"] = ""
    if "ticker" not in base.columns:
        base["ticker"] = base["stock"].astype(str)

    for c in BOOT_COLS:
        if c not in base.columns:
            base[c] = ""

    s = _norm_stock(stock)
    utype = _infer_utilities_type(s, utilities_type)
    base["stock"] = base["stock"].map(_norm_stock)
    base["ticker"] = base["ticker"].map(_norm_stock)
    added_count = 0
    existing_keys = set(zip(base["stock"].astype(str), base["date"].astype(str)))

    rows = []
    for d in dates:
        ds = str(d).strip()
        if (s, ds) in existing_keys:
            continue
        rows.append(
            {
                "stock": s,
                "ticker": s,
                "date": ds,
                "generation_kwh": "",
                "utilization_hours": "",
                "ongrid_price": "",
                "inflow_tag": "NA" if utype == "hydro" else "",
                "nuclear_uptime": (
                    "" if (utype != "nuclear" or default_nuclear_uptime is None) else str(default_nuclear_uptime)
                ),
            }
        )
        added_count += 1

    if rows:
        base = pd.concat([base, pd.DataFrame(rows)], ignore_index=True)

    base["stock"] = base["stock"].map(_norm_stock)
    base["ticker"] = base["ticker"].map(_norm_stock)
    base["date"] = base["date"].astype(str)

    base = base.drop_duplicates(subset=["stock", "date"], keep="last")
    base = base.sort_values(["stock", "date"])

    # keep both stock and ticker for compatibility; place stock-form columns first
    ordered_cols = BOOT_COLS + ["ticker"]
    for c in ordered_cols:
        if c not in base.columns:
            base[c] = ""
    base = base[ordered_cols]
    base.to_csv(OUT_CSV, index=False)

    total_rows_for_stock = int((base["stock"].astype(str) == s).sum())
    return added_count, total_rows_for_stock


def clean_utilities_operating_rows(
    stock: str,
    keep_inflow_tag: bool = False,
    keep_nuclear_uptime: bool = False,
    utilities_type: Optional[str] = None,
) -> tuple[int, str]:
    if not OUT_CSV.exists():
        return 0, str(OUT_CSV)

    df = pd.read_csv(OUT_CSV, dtype=str).fillna("")
    if "stock" not in df.columns:
        if "ticker" in df.columns:
            df["stock"] = df["ticker"].astype(str)
        else:
            df["stock"] = ""
    if "ticker" not in df.columns:
        df["ticker"] = df["stock"].astype(str)

    s = _norm_stock(stock)
    df["stock"] = df["stock"].map(_norm_stock)
    df["ticker"] = df["ticker"].map(_norm_stock)

    for c in ["inflow_tag", "nuclear_uptime"]:
        if c not in df.columns:
            df[c] = ""

    mask = df["stock"] == s
    changed = 0
    utype = _infer_utilities_type(s, utilities_type)

    if utype == "hydro":
        # hydro 默认清理被污染的 inflow/nuclear；用户可显式保留
        if not keep_inflow_tag:
            changed += int((mask & (df["inflow_tag"].astype(str).str.strip() != "")).sum())
            df.loc[mask, "inflow_tag"] = ""
        if not keep_nuclear_uptime:
            changed += int((mask & (df["nuclear_uptime"].astype(str).str.strip() != "")).sum())
            df.loc[mask, "nuclear_uptime"] = ""
    else:
        # nuclear 默认清理 inflow；nuclear_uptime 默认保留
        if not keep_inflow_tag:
            changed += int((mask & (df["inflow_tag"].astype(str).str.strip() != "")).sum())
            df.loc[mask, "inflow_tag"] = ""
        if not keep_nuclear_uptime:
            # keep_nuclear_uptime=False 时也不主动清理核电可用率，避免误伤
            pass

    out_cols = [
        "stock",
        "date",
        "generation_kwh",
        "utilization_hours",
        "ongrid_price",
        "inflow_tag",
        "nuclear_uptime",
        "ticker",
    ]
    for c in out_cols:
        if c not in df.columns:
            df[c] = ""
    df = df[out_cols].sort_values(["stock", "date"])
    df.to_csv(OUT_CSV, index=False)
    return changed, str(OUT_CSV)


def _read_any(src: Path) -> pd.DataFrame:
    suf = src.suffix.lower()
    if suf in {".csv"}:
        return pd.read_csv(src)
    if suf in {".xlsx", ".xls"}:
        return pd.read_excel(src)
    if suf in {".html", ".htm"}:
        # read first table by default
        tables = pd.read_html(src)
        if not tables:
            raise ValueError(f"No HTML tables found in {src}")
        return tables[0]
    raise ValueError(f"Unsupported file type: {suf}. Use CSV/XLSX/HTML.")


def _pick_col(df: pd.DataFrame, candidates: list[str]) -> Optional[str]:
    cols = list(df.columns)
    lowered = {str(c).strip().lower(): c for c in cols}
    for cand in candidates:
        key = cand.strip().lower()
        if key in lowered:
            return str(lowered[key])
    # fuzzy contains
    for c in cols:
        s = str(c).strip().lower()
        for cand in candidates:
            if cand.strip().lower() in s:
                return str(c)
    return None


def _to_float(x) -> Optional[float]:
    if x is None:
        return None
    try:
        if pd.isna(x):
            return None
    except Exception:
        pass
    s = str(x).strip()
    if not s or s.upper() == "NA":
        return None
    # remove commas and common units
    s = s.replace(",", "")
    for u in ["亿", "万", "元", "千瓦时", "kwh", "KWH", "小时", "h", "H", "%"]:
        s = s.replace(u, "")
    s = s.strip()
    if not s:
        return None
    try:
        return float(s)
    except Exception:
        return None


def _norm_uptime(x) -> Optional[float]:
    # 1) empty -> None
    if x is None:
        return None
    try:
        if pd.isna(x):
            return None
    except Exception:
        pass

    # 2) trim string and strip trailing %
    s = str(x).strip()
    if not s or s.upper() == "NA":
        return None
    if s.endswith("%"):
        s = s[:-1].strip()

    # 3) cast to float
    try:
        v = float(s)
    except Exception:
        return None

    # 4) >1 is treated as percent
    if v > 1.0:
        v = v / 100.0

    # 5) clamp validity to [0, 1]
    if v < 0.0 or v > 1.0:
        return None

    # 6) return normalized float
    return float(v)


def _norm_date_series(s: pd.Series) -> pd.Series:
    # Accept "2025-09-30", "2025/09/30", "2025.09.30", "2025年09月30日"
    x = s.astype(str).str.strip()
    x = (
        x.str.replace("年", "-", regex=False)
        .str.replace("月", "-", regex=False)
        .str.replace("日", "", regex=False)
        .str.replace("/", "-", regex=False)
        .str.replace(".", "-", regex=False)
    )
    return pd.to_datetime(x, errors="coerce").dt.date.astype(str)


def import_utilities_operating_metrics(
    ticker: str,
    src_path: str,
    date_col: str = "date",
    dry_run: bool = False,
) -> ImportResult:
    src = Path(src_path)
    if not src.exists():
        raise FileNotFoundError(f"Source file not found: {src}")

    df = _read_any(src).copy()
    rows_in = len(df)

    target = _norm_stock(ticker)
    ticker_col = _pick_col(df, ["ticker", "stock", "代码", "证券代码", "股票代码"])
    if ticker_col:
        df = df.loc[df[ticker_col].astype(str).map(_norm_stock) == target].copy()

    # date column
    date_real = _pick_col(df, [date_col, "报告期", "报告日", "日期", "date"])
    if not date_real:
        raise ValueError("Cannot find date column. Try --date-col '报告期' or check your file header.")

    # metric columns (flexible naming)
    col_gen = _pick_col(df, ["generation_kwh", "发电量", "上网电量", "发电量(亿千瓦时)", "电量"])
    col_hours = _pick_col(df, ["utilization_hours", "利用小时", "等效利用小时", "满发小时"])
    col_price = _pick_col(df, ["ongrid_price", "上网电价", "结算电价", "电价"])
    col_inflow = _pick_col(df, ["inflow_tag", "来水", "丰枯", "丰水", "枯水", "平水"])
    col_uptime = _pick_col(df, ["nuclear_uptime", "可用率", "机组可用率", "capacity factor", "利用率"])

    out = pd.DataFrame()
    out["date"] = _norm_date_series(df[date_real])
    out["ticker"] = target

    # numeric fields
    out["generation_kwh"] = df[col_gen].map(_to_float) if col_gen else None
    out["utilization_hours"] = df[col_hours].map(_to_float) if col_hours else None
    out["ongrid_price"] = df[col_price].map(_to_float) if col_price else None

    # text field
    if col_inflow:
        out["inflow_tag"] = df[col_inflow].astype(str).str.strip().replace({"": "NA"})
    else:
        out["inflow_tag"] = None

    # uptime: allow "90%" or "0.90" - we normalize to decimal (0-1) if looks like percent
    if col_uptime:
        out["nuclear_uptime"] = df[col_uptime].apply(_norm_uptime)
    else:
        out["nuclear_uptime"] = None

    # keep canonical order, drop invalid dates
    out = out[CANON_COLS].copy()
    out = out.dropna(subset=["date"])
    # remove fully empty metric rows
    metric_cols = ["generation_kwh", "utilization_hours", "ongrid_price", "inflow_tag", "nuclear_uptime"]
    out = out.loc[
        out[metric_cols].notna().any(axis=1)
    ].copy()

    rows_out = len(out)

    MANUAL_DIR.mkdir(parents=True, exist_ok=True)

    if dry_run:
        prev = out.head(8).copy()
        return ImportResult(
            ticker=str(ticker),
            src=str(src),
            rows_in=rows_in,
            rows_out=rows_out,
            out_path=str(OUT_CSV),
            preview=prev,
        )

    if OUT_CSV.exists():
        base = pd.read_csv(OUT_CSV)
    else:
        base = pd.DataFrame(columns=CANON_COLS)

    # normalize base columns
    for c in CANON_COLS:
        if c not in base.columns:
            base[c] = None
    base = base[CANON_COLS].copy()

    # upsert by (ticker, date)
    base["ticker"] = base["ticker"].astype(str)
    base["date"] = base["date"].astype(str)

    out["ticker"] = out["ticker"].astype(str)
    out["date"] = out["date"].astype(str)

    key = ["ticker", "date"]
    merged = pd.concat([base, out], ignore_index=True)
    merged = merged.drop_duplicates(subset=key, keep="last")
    merged = merged.sort_values(["ticker", "date"])

    merged.to_csv(OUT_CSV, index=False)

    prev = out.head(8).copy()
    return ImportResult(
        ticker=str(ticker),
        src=str(src),
        rows_in=rows_in,
        rows_out=rows_out,
        out_path=str(OUT_CSV),
        preview=prev,
    )
