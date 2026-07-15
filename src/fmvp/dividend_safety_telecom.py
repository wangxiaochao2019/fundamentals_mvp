from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import pandas as pd


DATA_DIR = Path("data")
MARTS_DIR = DATA_DIR / "marts"


@dataclass
class DividendSafetyTelecom:
    payout: float  # estimated payout ratio, e.g. 0.725
    maint_capex_intensity_p25: float  # P25 of quarterly capex/revenue over last 8 quarters
    maint_capex_ttm: float
    ownercash_ttm: float  # OCF - maint CAPEX
    ownercash_to_ni_ttm: Optional[float]
    coverage: Optional[float]  # ownercash_to_ni / payout
    lamp: str  # 绿/黄/橙/红


def _as_decimal_pct(x: float) -> float:
    # Accept 5.07 or 0.0507
    return x / 100.0 if x > 1.0 else x


def _ytd_to_quarter(df: pd.DataFrame, col: str) -> pd.Series:
    """
    Convert YTD (cumulative within year) series into quarterly incremental series.
    Assumes df sorted by date, freq = quarterly.
    """
    s = pd.to_numeric(df[col], errors="coerce")

    # group by year; for each year do: Q1=Q1, Q2=Q2-Q1, Q3=Q3-Q2, Q4=Q4-Q3
    years = pd.to_datetime(df["date"]).dt.year
    out = []
    for y in sorted(years.dropna().unique()):
        idx = df.index[years == y]
        sy = s.loc[idx]
        if sy.empty:
            continue
        # diff within year, first stays
        q = sy.diff()
        q.iloc[0] = sy.iloc[0]
        out.append(q)
    if not out:
        return pd.Series([pd.NA] * len(df), index=df.index)
    q_all = pd.concat(out).reindex(df.index)
    return q_all


def _lamp_from_coverage(cov: Optional[float]) -> str:
    if cov is None:
        return "NA"
    if cov >= 1.10:
        return "绿灯"
    if cov >= 1.00:
        return "黄灯"
    if cov >= 0.90:
        return "橙灯"
    return "红灯"


def compute_dividend_safety_telecom(
    stock: str,
    pe_ttm: float,
    dy_ttm: float,
    lookback_quarters: int = 8,
) -> DividendSafetyTelecom:
    """
    Telecom upgraded version (A / P25):
      payout ≈ dy * PE
      maint_capex_intensity = P25( capex_q / revenue_q over last 8 quarters )
      maint_capex_ttm = maint_intensity * revenue_ttm
      ownercash_ttm = ocf_ttm - maint_capex_ttm
      coverage ≈ (ownercash_ttm / ni_ttm) / payout
    """
    dy = _as_decimal_pct(dy_ttm)
    payout = float(dy) * float(pe_ttm)  # estimate

    p = MARTS_DIR / f"{stock}_metrics.parquet"
    if not p.exists():
        # no metrics, still return payout with NA rest
        return DividendSafetyTelecom(
            payout=payout,
            maint_capex_intensity_p25=float("nan"),
            maint_capex_ttm=float("nan"),
            ownercash_ttm=float("nan"),
            ownercash_to_ni_ttm=None,
            coverage=None,
            lamp="NA",
        )

    df = pd.read_parquet(p).sort_values("date").reset_index(drop=True)

    need = ["date", "revenue", "capex", "ocf", "net_income"]
    missing = [c for c in need if c not in df.columns]
    if missing:
        return DividendSafetyTelecom(
            payout=payout,
            maint_capex_intensity_p25=float("nan"),
            maint_capex_ttm=float("nan"),
            ownercash_ttm=float("nan"),
            ownercash_to_ni_ttm=None,
            coverage=None,
            lamp="NA",
        )

    # Convert YTD -> quarterly incremental
    rev_q = _ytd_to_quarter(df, "revenue")
    capex_q = _ytd_to_quarter(df, "capex")
    ocf_q = _ytd_to_quarter(df, "ocf")
    ni_q = _ytd_to_quarter(df, "net_income")

    # Use last N quarters for P25
    tmp = pd.DataFrame(
        {"rev_q": rev_q, "capex_q": capex_q, "ocf_q": ocf_q, "ni_q": ni_q}
    ).dropna()

    if len(tmp) < 4:
        return DividendSafetyTelecom(
            payout=payout,
            maint_capex_intensity_p25=float("nan"),
            maint_capex_ttm=float("nan"),
            ownercash_ttm=float("nan"),
            ownercash_to_ni_ttm=None,
            coverage=None,
            lamp="NA",
        )

    # capex intensity series (avoid divide by zero)
    tmp = tmp[tmp["rev_q"] != 0]
    tmp["capex_intensity_q"] = tmp["capex_q"] / tmp["rev_q"]

    last_intensity = tmp["capex_intensity_q"].tail(lookback_quarters)
    maint_intensity = float(last_intensity.quantile(0.25))  # P25

    # TTM = last 4 quarters
    last4 = tmp.tail(4)
    revenue_ttm = float(last4["rev_q"].sum())
    ocf_ttm = float(last4["ocf_q"].sum())
    ni_ttm = float(last4["ni_q"].sum())

    maint_capex_ttm = maint_intensity * revenue_ttm
    ownercash_ttm = ocf_ttm - maint_capex_ttm

    ownercash_to_ni = None
    coverage = None
    if ni_ttm and ni_ttm != 0:
        ownercash_to_ni = ownercash_ttm / ni_ttm
        if payout and payout > 0:
            coverage = ownercash_to_ni / payout

    lamp = _lamp_from_coverage(coverage)

    return DividendSafetyTelecom(
        payout=payout,
        maint_capex_intensity_p25=maint_intensity,
        maint_capex_ttm=maint_capex_ttm,
        ownercash_ttm=ownercash_ttm,
        ownercash_to_ni_ttm=ownercash_to_ni,
        coverage=coverage,
        lamp=lamp,
    )
