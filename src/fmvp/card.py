from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Optional

import typer

from .vlow import compute_vlow, format_trade_discipline_md, build_market_snapshot_manual
from .terminal_risk import append_terminal_risk_section

DATA_DIR = Path("data")
MARTS_DIR = DATA_DIR / "marts"


def _read_text(p: Path) -> str:
    return p.read_text(encoding="utf-8") if p.exists() else ""


def _write_text(p: Path, s: str) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(s, encoding="utf-8")


def _extract_report_date_from_scorecard(scorecard_md: str) -> str:
    for line in scorecard_md.splitlines():
        if "最新报告期" in line and "|" in line:
            parts = [x.strip() for x in line.split("|") if x.strip()]
            if parts:
                cand = parts[-1]
                if len(cand) >= 10 and cand[4] == "-" and cand[7] == "-":
                    return cand[:10]
    return "NA"


def generate_obsidian_card(
    stock: str,
    name: Optional[str] = None,
    out_path: Optional[Path] = None,
    y_req: float = 0.06,
    price: Optional[float] = None,
    pe_ttm: Optional[float] = None,
    dy_ttm: Optional[float] = None,
) -> Path:
    scorecard_path = MARTS_DIR / f"{stock}_scorecard.md"
    score = _read_text(scorecard_path).strip()
    if not score:
        raise FileNotFoundError(
            f"Scorecard not found: {scorecard_path}\n"
            f"Please run first:\n  fmvp run {stock} --sleep 2.0"
        )

    report_date = _extract_report_date_from_scorecard(score)
    nm = name or stock

    header = "\n".join(
        [
            "---",
            "asset_type: 白酒",
            f"ticker: {stock}",
            f"name: {nm}",
            "data_source: AKShare+Sina",
            f"report_date: {report_date}",
            f"updated: {date.today()}",
            "version: v1",
            "---",
            "",
            f"# 资产卡｜{stock} {nm}｜{report_date}",
            "",
        ]
    )

    # Auto V_low + discipline (allow manual market override)
    try:
        override = None
        if price is not None and pe_ttm is not None and dy_ttm is not None:
            override = build_market_snapshot_manual(price=price, pe_ttm=pe_ttm, dy_ttm=dy_ttm)

        res = compute_vlow(stock, y_req=y_req, market_override=override)
        discipline = format_trade_discipline_md(stock, nm, res)
    except Exception as e:
        discipline = "\n".join(
            [
                "## 交易纪律（自动生成｜V_low + 30/30/40 分批）",
                "",
                f"> 生成失败：{e}",
                "> 你可以用手工兜底参数：",
                "> fmvp card <STOCK> --name <NAME> --y-req 0.06 --price <P> --pe-ttm <PE> --dy-ttm <DY>",
                "",
            ]
        )

    body = "\n".join(
        [
            "## 资产卡来源：scorecard（自动）",
            "",
            score,
            "",
        ]
    )

    doc = append_terminal_risk_section("\n".join([header, discipline, body]))
    out = out_path or (MARTS_DIR / f"{stock}_obsidian_card.md")
    _write_text(out, doc)
    return out


def cli_card(
    stock: str = typer.Argument(..., help="Stock code, e.g. 000858"),
    name: Optional[str] = typer.Option(None, "--name", help="Company name shown in card title"),
    y_req: float = typer.Option(0.06, "--y-req", help="Required return, e.g. 0.06 for 6%"),
    out: Optional[str] = typer.Option(None, "--out", help="Output markdown path"),
    price: Optional[float] = typer.Option(None, "--price", help="Manual override: latest price"),
    pe_ttm: Optional[float] = typer.Option(None, "--pe-ttm", help="Manual override: PE(TTM)"),
    dy_ttm: Optional[float] = typer.Option(None, "--dy-ttm", help="Manual override: dividend yield TTM (5.52 or 0.0552)"),
) -> None:
    out_path = Path(out) if out else None
    p = generate_obsidian_card(
        stock,
        name=name,
        out_path=out_path,
        y_req=y_req,
        price=price,
        pe_ttm=pe_ttm,
        dy_ttm=dy_ttm,
    )
    print(f"Obsidian card saved:\n{p.resolve()}")
