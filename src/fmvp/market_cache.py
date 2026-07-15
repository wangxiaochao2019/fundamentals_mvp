from __future__ import annotations

from pathlib import Path

import typer

from .vlow import build_market_snapshot_manual, save_market_snapshot_cache


def cli_market_cache(
    stock: str = typer.Argument(..., help="Stock code, e.g. 000858"),
    price: float = typer.Option(..., "--price", help="Latest price, e.g. 104.05"),
    pe_ttm: float = typer.Option(..., "--pe-ttm", help="PE(TTM), e.g. 14.20"),
    dy_ttm: float = typer.Option(..., "--dy-ttm", help="Dividend yield TTM (5.52 or 0.0552)"),
) -> None:
    """
    Save a market snapshot cache to data/marts/<stock>_market_snapshot.json

    Examples:
      fmvp market-cache 000858 --price 104.05 --pe-ttm 14.20 --dy-ttm 5.52
      fmvp market-cache 600519 --price 1500 --pe-ttm 25 --dy-ttm 3.55
    """
    ms = build_market_snapshot_manual(price=price, pe_ttm=pe_ttm, dy_ttm=dy_ttm)
    out = save_market_snapshot_cache(stock, ms)
    print(f"[green]Market snapshot cached:[/green]\n{out.resolve()}")
