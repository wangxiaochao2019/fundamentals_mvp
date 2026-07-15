from __future__ import annotations
import json
import os
from datetime import date
import tempfile

# ====== AUTO: industry overrides (begin) ======
# 某些代码行业识别可能会错（比如 600941 被识别成白酒），这里做“强制纠正”。
# 你后续扩展行业时，只需要在这里加一行即可。
ASSET_TYPE_OVERRIDE = {
    "600941": "telecom",  # 中国移动
    "600050": "telecom",  # 中国联通
    "601728": "telecom",  # 中国电信
}
# ====== AUTO: industry overrides (end) ======


from pathlib import Path
from typing import Optional

import typer
from rich import print

from .card import cli_card
from .obsidian_card import save_obsidian_card
from .obsidian_clean import clean_obsidian_marts
from .marts_dedupe import dedupe_marts_directory
from .obsidian_sync import sync_md_to_obsidian
from .scorecard import save_scorecard
from .ttm_fix import fix_metrics_ttm
from fmvp.history import save_snapshot
from fmvp.diff import compare_latest, build_scorecard_diff_block
from fmvp.triggers import print_triggers_many, build_trigger_block, save_triggers_report
from fmvp.portfolio import print_portfolio_summary, save_portfolio_summary
from fmvp.industry_compare import save_industry_compare
from fmvp.prebuy_review import save_prebuy_review
from fmvp.daily_message import save_daily_message
from fmvp.daily_sender import daily_send as run_daily_send
from fmvp.telegram_sender import telegram_send as run_telegram_send
from fmvp.valuation import save_valuation_watch
from fmvp.valuation_watch import save_asset_valuation_watch
from fmvp.data_gap import save_data_gap
from fmvp.manual_inputs import save_manual_inputs_check
from fmvp.candidate_watch import save_candidate_watch
from fmvp.valuation_percentile import save_valuation_percentile
from fmvp.data_quality import save_data_quality_report
from fmvp.event_watch import save_industry_event_watch
from fmvp.ai_power_infra_summary import save_ai_power_infra_summary
from fmvp.ai_power_deep_card import save_ai_power_deep_card
from fmvp.ai_power_compare import save_ai_power_compare, save_ai_power_compare_pair, save_ai_power_compare_grid_equipment
from fmvp.ai_power_stage_review import save_ai_power_stage_review
from fmvp.market_snapshot import save_market_snapshots
from .telecom import cli_telecom
from .telecom_summary import build_telecom_summary_md
from .biotech import build_biotech_summary_v0
from .biotech_deepcard import build_biotech_deepcard_wuxi_apptec_v0, build_biotech_deepcard_beigene_v0, build_biotech_deepcard_zejing_v0, build_biotech_deepcard_zhixiang_v0
from .biotech_compare import build_biotech_compare_wuxi_vs_beigene_v0, build_biotech_compare_zejing_vs_beigene_v0, build_biotech_3way_compare_v0, build_biotech_4way_compare_v1, build_biotech_data_sentinels_v0, build_biotech_sentinels_stage_summary_v0
from .biotech_sentinels import build_biotech_sentinel_wuxi_v0, build_biotech_sentinel_beigene_v0, build_biotech_sentinel_zejing_v0, build_biotech_sentinel_zhixiang_v0
from .home_appliance import run_home_appliance
from .home_appliance_summary import run_home_appliance_summary
from .ai_compute_chain import (
    run_ai_compute_chain_compare,
    run_ai_compute_chain_deepcard,
    run_ai_compute_chain_summary,
    run_ai_compute_chain_v0_summary,
)
from .semiconductor import run_semiconductor_card, run_semiconductor_deepcard, run_semiconductor_summary
from .utilities import (
    build_utilities_obsidian_card_md,
    build_utilities_scorecard_md,
    resolve_company_name,
    resolve_utilities_name,
)
from .utilities_summary import (
    build_utilities_summary_md,
    build_utilities_industry_card_md,
    stocks_missing_cip_ppe,
)
from .utilities_operating_import import (
    import_utilities_operating_metrics,
    bootstrap_utilities_operating_rows,
    clean_utilities_operating_rows,
)
from .io_utils import write_md
from .config import OBSIDIAN_MARTS_DIR

app = typer.Typer(no_args_is_help=True)


def _safe_name(name: Optional[str]) -> str:
    """
    Make a filename-safe company name.
    """
    if not name:
        return ""
    bad = '\\/:*?"<>|\n\r\t'
    n = str(name).strip()
    for ch in bad:
        n = n.replace(ch, "_")
    n = n.replace(" ", "_")
    while "__" in n:
        n = n.replace("__", "_")
    return n.strip("_")


def _named_path(stock: str, name: Optional[str], suffix: str) -> Path:
    """
    data/marts/<stock>_<name>_<suffix>.md  (if name provided)
    otherwise: data/marts/<stock>_<suffix>.md
    """
    marts = Path("data") / "marts"
    n = _safe_name(name)
    if n:
        return marts / f"{stock}_{n}_{suffix}.md"
    return marts / f"{stock}_{suffix}.md"


def _clean_name(name: Optional[str]) -> str:
    raw = str(name or "").replace(" ", "").replace("/", "")
    x = raw
    for tok in ["obsidian_card", "obsidian", "scorecard", "utilities"]:
        x = x.replace(tok, "")
        x = x.replace(tok.upper(), "")
        x = x.replace(tok.capitalize(), "")
    x = x.strip("_-")
    return x


def _sanitize_company_name(name: Optional[str], ticker: str) -> str:
    x = _clean_name(name)
    for token in [ticker, ticker.lstrip("0")]:
        if token:
            x = x.replace(token, "")
    x = x.strip("_-")
    return x or ticker


def _infer_company_name_from_marts(stock: str) -> str:
    ticker = str(stock).zfill(6)
    marts = Path("data") / "marts"
    pats = [
        f"{ticker}_*_scorecard.md",
        f"{ticker}_*_obsidian_card.md",
    ]
    for pat in pats:
        for p in sorted(marts.glob(pat)):
            s = p.name
            if "_utilities_" in s:
                continue
            try:
                mid = s.split("_", 1)[1]
                name = mid.rsplit("_", 1)[0]
                name = name.replace("_obsidian_card", "").replace("_scorecard", "")
                name = name.replace(".md", "").strip()
                if name and name != ticker:
                    return name
            except Exception:
                pass
    return ticker


def _has_utilities_scorecard(marts: Path, ticker: str) -> bool:
    t = str(ticker).zfill(6)
    return any(marts.glob(f"{t}_*_utilities_scorecard.md"))


def _build_obsidian_summary_md(md: str) -> str:
    return _build_obsidian_entry_md(
        md,
        industry="utilities",
        source="fundamentals_mvp/data/marts/utilities_summary.md",
    )


def _build_obsidian_entry_md(md: str, industry: str, source: str) -> str:
    header = [
        "---",
        "type: industry_entry",
        f"industry: {industry}",
        f"updated: {date.today()}",
        f"source: {source}",
        "---",
        "",
    ]
    return "\n".join(header) + md


# ----------------------------
# existing commands
# ----------------------------
app.command("card")(cli_card)
app.command("telecom")(cli_telecom)


@app.command()
def diff(stock: str):
    """
    对比最近两期 snapshot
    """
    compare_latest(stock)


@app.command()
def triggers(stocks: list[str]):
    """
    读取一个或多个标的的最新 snapshot，输出触发器判断。
    """
    print_triggers_many(stocks)


@app.command("triggers-report")
def triggers_report(stocks: list[str]):
    """
    生成触发器汇总 markdown 报告。
    """
    import builtins
    out_path = save_triggers_report(stocks)
    builtins.print(f"[triggers-report] saved: {out_path}")


@app.command()
def portfolio(save: bool = True):
    """
    输出组合摘要，并默认保存到 data/marts/portfolio_summary.md
    """
    import builtins
    print_portfolio_summary()
    if save:
        out_path = save_portfolio_summary()
        builtins.print(f"[portfolio] saved: {out_path}")


@app.command("portfolio-daily")
def portfolio_daily(stocks: list[str]):
    """
    一键生成组合日报：
    - triggers_report.md
    - portfolio_summary.md
    - portfolio_actions.md
    """
    import builtins
    triggers_path = save_triggers_report(stocks)
    portfolio_path = save_portfolio_summary()
    industry_path = save_industry_compare()
    priority_path = "data/marts/priority_research.md"
    valuation_path = save_valuation_watch()
    event_watch_path = save_industry_event_watch()
    daily_message_path = save_daily_message()
    builtins.print(f"[portfolio-daily] triggers report saved: {triggers_path}")
    builtins.print(f"[portfolio-daily] portfolio summary saved: {portfolio_path}")
    builtins.print("[portfolio-daily] portfolio actions saved: data/marts/portfolio_actions.md")
    builtins.print(f"[portfolio-daily] industry compare saved: {industry_path}")
    builtins.print(f"[portfolio-daily] priority research saved: {priority_path}")
    builtins.print(f"[portfolio-daily] valuation watch saved: {valuation_path}")
    builtins.print(f"[portfolio-daily] industry event watch saved: {event_watch_path}")
    builtins.print(f"[portfolio-daily] daily message saved: {daily_message_path}")


@app.command("industry-compare")
def industry_compare():
    """
    生成行业横向比较报告。
    """
    import builtins
    out_path = save_industry_compare()
    builtins.print(f"[industry-compare] saved: {out_path}")


@app.command("valuation-watch")
def valuation_watch(
    stock: Optional[str] = typer.Argument(None),
    name: str = typer.Option("", "--name"),
):
    """
    生成估值观察层报告。
    不传 stock 时生成股票池总表；传 stock 时生成单股估值与跟踪页。
    """
    import builtins

    if stock:
        out_path = save_asset_valuation_watch(stock=stock, name=name)
    else:
        out_path = save_valuation_watch()
    builtins.print(f"[valuation-watch] saved: {out_path}")


@app.command("data-quality")
def data_quality():
    """
    生成股票池数据完整性审计报告。
    """
    import builtins

    out_path = save_data_quality_report()
    builtins.print(f"[data-quality] saved: {out_path}")


@app.command("data-gap")
def data_gap(
    stock: str,
    name: str = typer.Option("", "--name"),
):
    """
    生成单股估值跟踪补数清单。
    """
    import builtins

    out_path = save_data_gap(stock=stock, name=name)
    builtins.print(f"[data-gap] saved: {out_path}")


@app.command("manual-inputs-check")
def manual_inputs_check(
    stock: str,
    name: str = typer.Option("", "--name"),
):
    """
    检查单股 P1 手工补数模板并生成报告。
    """
    import builtins

    out_path = save_manual_inputs_check(stock=stock, name=name)
    builtins.print(f"[manual-inputs-check] saved: {out_path}")


@app.command("candidate-watch")
def candidate_watch(
    stock: str,
    name: str = typer.Option("", "--name"),
):
    """
    生成候选池观察结论页。
    """
    import builtins

    out_path = save_candidate_watch(stock=stock, name=name)
    builtins.print(f"[candidate-watch] saved: {out_path}")


@app.command("valuation-percentile")
def valuation_percentile(
    stock: str,
    name: str = typer.Option("", "--name"),
):
    """
    生成单股估值历史分位报告。
    """
    import builtins

    out_path = save_valuation_percentile(stock=stock, name=name)
    builtins.print(f"[valuation-percentile] saved: {out_path}")


@app.command("event-watch")
def event_watch():
    """
    生成行业关键事件观察报告。
    """
    import builtins

    out_path = save_industry_event_watch()
    builtins.print(f"[event-watch] saved: {out_path}")


@app.command("ai-power-summary")
def ai_power_summary():
    """
    生成 AI 算力能源底座 / 电力设备链研究入口。
    """
    import builtins

    out_path = save_ai_power_infra_summary()
    builtins.print(f"[ai-power-summary] saved: {out_path}")


@app.command("ai-power-stage-review")
def ai_power_stage_review():
    """
    生成 AI 算力能源底座阶段收口页。
    """
    import builtins

    out_path = save_ai_power_stage_review()
    builtins.print(f"[ai-power-stage-review] saved: {out_path}")


@app.command("ai-power-deep-card")
def ai_power_deep_card(
    stock: str,
    name: str = typer.Option("华明装备", "--name"),
):
    """
    生成 AI 算力能源底座深卡。
    v1 最小版本当前支持 002270 华明装备、000400 许继电气、600312 平高电气。
    """
    import builtins

    out_path = save_ai_power_deep_card(stock=stock, name=name)
    builtins.print(f"[ai-power-deep-card] saved: {out_path}")


@app.command("ai-power-compare")
def ai_power_compare(left_stock: str, right_stock: str):
    """
    生成 AI 算力能源底座深卡对照页。
    v0.1 当前支持 002270 华明装备 vs 000400 许继电气。
    """
    import builtins

    out_path = save_ai_power_compare(left_stock=left_stock, right_stock=right_stock)
    builtins.print(f"[ai-power-compare] saved: {out_path}")


@app.command("ai-power-compare-grid")
def ai_power_compare_grid():
    """
    生成 AI 算力能源底座电网设备三角对照页。
    """
    import builtins

    out_path = save_ai_power_compare_grid_equipment()
    builtins.print(f"[ai-power-compare-grid] saved: {out_path}")


@app.command("ai-power-compare-pair")
def ai_power_compare_pair(left_stock: str, right_stock: str):
    """
    生成 AI 算力能源底座变压器链条对照页。
    v0.1 当前支持 002270 华明装备 vs 688676 金盘科技。
    """
    import builtins

    out_path = save_ai_power_compare_pair(left_stock=left_stock, right_stock=right_stock)
    builtins.print(f"[ai-power-compare-pair] saved: {out_path}")


@app.command("prebuy-review")
def prebuy_review(stock: str = typer.Argument("000333")):
    """
    生成建仓前审查卡。
    """
    import builtins

    out_path = save_prebuy_review(stock)
    builtins.print(f"[prebuy-review] saved: {out_path}")


@app.command("daily-message")
def daily_message():
    """
    生成 Investor OS 日报文本。
    """
    import builtins

    out_path = save_daily_message()
    builtins.print(f"[daily-message] saved: {out_path}")


@app.command("daily-preview")
def daily_preview():
    """
    预览 Investor OS 日报，不发送。
    """
    import builtins

    path = Path("data/marts/investor_daily_message.txt")
    if not path.exists():
        builtins.print("[daily-preview] message file not found: data/marts/investor_daily_message.txt")
        builtins.print("[daily-preview] please run: PYTHONPATH=src ./.venv/bin/python -m fmvp.cli portfolio-daily 600519 000333 600900")
        return
    text = path.read_text(encoding="utf-8")
    builtins.print("[PREVIEW ONLY] 不发送")
    builtins.print("=" * 40)
    builtins.print(text)
    builtins.print("=" * 40)
    builtins.print("[daily-preview] done")


@app.command("daily-send-dry-run")
def daily_send_dry_run(target: str = "telegram://investor-os-preview"):
    """
    模拟发送 Investor OS 日报，不实际发送。
    """
    import builtins

    path = Path("data/marts/investor_daily_message.txt")
    if not path.exists():
        builtins.print("[daily-send-dry-run] message file not found: data/marts/investor_daily_message.txt")
        builtins.print("[daily-send-dry-run] please run: PYTHONPATH=src ./.venv/bin/python -m fmvp.cli portfolio-daily 600519 000333 600900")
        return
    text = path.read_text(encoding="utf-8")
    builtins.print("[DRY RUN] 未发送")
    builtins.print(f"[daily-send-dry-run] target={target}")
    builtins.print("=" * 40)
    builtins.print(text)
    builtins.print("=" * 40)
    builtins.print("[daily-send-dry-run] done")


@app.command("daily-send")
def daily_send(
    target: str = "telegram://malaxiang_research_bot",
    send: bool = False,
):
    """
    发送 Investor OS 日报。
    默认 dry-run。
    只有显式 --send 才会真实发送。
    """
    run_daily_send(target=target, send=send)


@app.command("telegram-send")
def telegram_send(send: bool = False):
    """
    通过 Telegram Bot API 发送 Investor OS 日报。
    默认 dry-run，只有 --send 才真实发送。
    """
    run_telegram_send(send=send)


def build_summary_block(stock: str) -> str:
    from pathlib import Path
    import json

    def total_light_fallback(stock_value: str) -> str:
        ticker = str(stock_value).zfill(6)
        if ticker in {"000333", "600690", "000651"}:
            return "未知"
        if ticker == "600900":
            return "观察（公用事业核心经营量/电价/来水数据待接入）"
        return "暂缺"

    def is_missing_total_light(value: str) -> bool:
        value = str(value or "").strip()
        return not value or value == "NA" or value.startswith("NA（")

    def format_total_light_change(old_value: str, new_value: str) -> str:
        old_value = str(old_value or "").strip()
        new_value = str(new_value or "").strip()
        fallback = total_light_fallback(stock)
        old_missing = is_missing_total_light(old_value)
        new_missing = is_missing_total_light(new_value)
        if old_missing and new_missing:
            return fallback
        if old_missing and not new_missing:
            return new_value
        if not old_missing and new_missing:
            return fallback
        if old_value == new_value:
            return old_value
        return f"{old_value} → {new_value}"

    base_dir = Path("data/history") / stock
    if not base_dir.exists():
        return ""
    files = sorted(base_dir.glob("*.json"))
    if len(files) < 2:
        return ""
    latest = files[-1]
    prev = files[-2]
    with open(latest, "r", encoding="utf-8") as f:
        new = json.load(f)
    with open(prev, "r", encoding="utf-8") as f:
        old = json.load(f)
    return "\n".join([
        "## 信号变化摘要（Summary）",
        "",
        f"- 报告期：{old.get('report_date','')} → {new.get('report_date','')}",
        f"- 总灯：{format_total_light_change(old.get('total_light',''), new.get('total_light',''))}",
        ""
    ])


def _snapshot_number(value):
    try:
        import math
        import pandas as pd
        if value is None or pd.isna(value):
            return None
        number = float(value)
        if not math.isfinite(number):
            return None
        return number
    except Exception:
        return None


def _snapshot_ttm_sum(df, col: str):
    if col not in df.columns:
        return None
    d = df.dropna(subset=["date"]).sort_values("date") if "date" in df.columns else df
    w = d.tail(4)
    if len(w) < 4:
        return None
    return _snapshot_number(w[col].sum())


def _snapshot_ttm_ratio(df, num_col: str, den_col: str):
    num = _snapshot_ttm_sum(df, num_col)
    den = _snapshot_ttm_sum(df, den_col)
    if num is None or den in (None, 0):
        return None
    return num / den


def _build_utilities_snapshot_fields(stock: str) -> dict:
    ticker = str(stock).zfill(6)
    if ticker != "600900":
        return {}

    fields = {
        "template_family": "utilities",
        "asset_type": "公用事业",
        "snapshot_schema_version": "utilities_snapshot_v0",
        "ocf_to_np_ttm": None,
        "fcf_to_np": None,
        "capex_to_revenue": None,
        "debt_to_asset": None,
        "dividend_yield_ttm": None,
        "estimated_payout_ratio": None,
        "interest_expense": None,
        "net_cash": None,
    }

    try:
        import pandas as pd

        metrics_path = Path(f"data/marts/{ticker}_metrics.parquet")
        if metrics_path.exists():
            metrics = pd.read_parquet(metrics_path)
            if not metrics.empty:
                metrics = metrics.sort_values("date") if "date" in metrics.columns else metrics
                last = metrics.iloc[-1]
                fields["ocf_to_np_ttm"] = _snapshot_ttm_ratio(metrics, "ocf", "net_income")
                fields["fcf_to_np"] = _snapshot_ttm_ratio(metrics, "fcf", "net_income")
                fields["capex_to_revenue"] = _snapshot_ttm_ratio(metrics, "capex", "revenue")
                if "fin_expense" in metrics.columns:
                    fields["interest_expense"] = _snapshot_number(last.get("fin_expense"))
                if "net_cash" in metrics.columns:
                    fields["net_cash"] = _snapshot_number(last.get("net_cash"))

        balance_path = Path(f"data/std/{ticker}_balance_std.parquet")
        if balance_path.exists():
            balance = pd.read_parquet(balance_path)
            if not balance.empty:
                balance = balance.sort_values("date") if "date" in balance.columns else balance
                row = balance.iloc[-1]
                total_liabilities = _snapshot_number(row.get("total_liabilities")) if "total_liabilities" in balance.columns else None
                total_assets = _snapshot_number(row.get("total_assets")) if "total_assets" in balance.columns else None
                if total_liabilities is not None and total_assets not in (None, 0):
                    fields["debt_to_asset"] = total_liabilities / total_assets

        market_path = Path(f"data/marts/{ticker}_market_snapshot.json")
        if market_path.exists():
            market = json.loads(market_path.read_text(encoding="utf-8"))
            dividend_yield = _snapshot_number(market.get("dividend_yield_ttm", market.get("dividend_yield")))
            pe_ttm = _snapshot_number(market.get("pe_ttm"))
            fields["dividend_yield_ttm"] = dividend_yield
            if dividend_yield is not None and pe_ttm is not None:
                dividend_yield_ratio = dividend_yield / 100 if abs(dividend_yield) > 1 else dividend_yield
                fields["estimated_payout_ratio"] = dividend_yield_ratio * pe_ttm
    except Exception as e:
        print(f"[history] utilities snapshot fields failed: {e}")

    return fields


def detect_decision_record_type(title: str, body: str = "") -> dict:
    """
    识别 decision_log 记录类型。
    v1 只做关键词级别分类，避免候选池观察记录被误读为买入记录。
    """
    text = f"{title}\n{body}"
    watch_keywords = ["候选池观察记录", "观察记录", "候选池观察", "保留候选池观察"]
    buy_keywords = ["买入记录", "建仓记录", "加仓记录", "买入决策", "建仓决策"]
    sell_keywords = ["卖出记录", "清仓记录", "减仓记录", "卖出决策"]
    review_keywords = ["复盘记录", "事后复盘", "复盘"]
    if any(keyword in title or keyword in body for keyword in watch_keywords):
        return {"record_type": "watch", "record_type_label": "候选池观察记录"}
    if any(keyword in text for keyword in buy_keywords):
        return {"record_type": "buy", "record_type_label": "买入记录"}
    if any(keyword in text for keyword in sell_keywords):
        return {"record_type": "sell", "record_type_label": "卖出记录"}
    if any(keyword in text for keyword in review_keywords):
        return {"record_type": "review", "record_type_label": "复盘记录"}
    return {"record_type": "unknown", "record_type_label": "未识别记录"}


def _decision_log_path() -> Optional[Path]:
    configured_path = os.getenv("FMVP_DECISION_LOG_PATH")
    if not configured_path:
        return None
    return Path(configured_path).expanduser()


def build_decision_block(stock: str) -> str:
    """
    从 decision_log.md 读取当前标的的最后一条决策
    """
    import builtins
    from datetime import datetime
    from pathlib import Path
    import re
    path = _decision_log_path()
    if path is None:
        builtins.print("[decision_log] configured=False")
        builtins.print(f"[decision_log] target_stock={stock}")
        return "## 上次决策（Decision Log）\n\n- 暂无决策记录\n"
    exists = path.exists()
    mtime = datetime.fromtimestamp(path.stat().st_mtime).isoformat() if exists else ""
    builtins.print("[decision_log] configured=True")
    builtins.print(f"[decision_log] exists={exists} mtime={mtime}")
    builtins.print(f"[decision_log] target_stock={stock}")
    if not path.exists():
        return "## 上次决策（Decision Log）\n\n- 暂无决策记录\n"
    text = path.read_text(encoding="utf-8")
    # 只按行首二级标题切分，避免把正文里的三级标题（###）误切开。
    parts = re.split(r"(?m)^##\s+", text.strip())
    if len(parts) < 2:
        return "## 上次决策（Decision Log）\n\n- 暂无有效记录\n"
    matched = None
    for part in reversed(parts[1:]):
        title = part.splitlines()[0].strip()
        if str(stock) in title:
            matched = part
            break
    if matched is None:
        builtins.print("[decision_log] matched_title=None")
        builtins.print("[decision_log] conclusion=None")
        return "\n".join([
            "## 上次决策（Decision Log）",
            "",
            "- 时间：暂无",
            f"- 标的：{stock}",
            "- 结论：暂无该标的决策记录",
            "- 核心原因：请先在 decision_log.md 中新增该标的记录",
            ""
        ])
    last = "## " + matched
    last_title = last.splitlines()[0].replace("## ", "", 1).strip()
    # 提取字段
    m_date = re.search(r"## ([0-9\-]+)", last)
    m_stock = re.search(r"[|｜]\s*([0-9]{6})\s+([^|｜\n]+)", last)
    m_conclusion = re.search(r"结论：([^\n]+)", last)
    m_action = re.search(r"当前动作：([^\n]+)", last)
    m_reason = re.search(r"-\s*总灯[^\n]+", last)
    date = m_date.group(1) if m_date else ""
    stock_line = f"{m_stock.group(1)} {m_stock.group(2)}" if m_stock else ""
    record_info = detect_decision_record_type(last_title, last)
    record_type = record_info["record_type"]
    record_type_label = record_info["record_type_label"]
    conclusion = m_conclusion.group(1).strip() if m_conclusion else ""
    if not conclusion and m_action:
        conclusion = m_action.group(1).strip()
    reason = m_reason.group(0).replace("- ", "") if m_reason else ""
    builtins.print(f"[decision_log] matched_title={last_title}")
    builtins.print(f"[decision_log] conclusion={conclusion}")
    builtins.print(f"[decision_log] record_type={record_type}")
    if record_type == "watch":
        lines = [
            "## 上次观察记录（Decision Log）",
            "",
            f"- 时间：{date}",
            f"- 标的：{stock_line}",
            f"- 上次记录类型：{record_type_label}",
            f"- 当前动作：{conclusion}",
            "- 说明：这是候选池观察记录，不是买入记录。",
            "- 纪律：不代表建仓或买入建议。",
            f"- 核心原因：{reason or '候选池观察，不进入买入决策'}",
            ""
        ]
        return "\n".join(lines)

    lines = [
        "## 上次决策（Decision Log）",
        "",
        f"- 时间：{date}",
        f"- 标的：{stock_line}",
        f"- 上次记录类型：{record_type_label}",
        f"- 结论：{conclusion}",
        f"- 核心原因：{reason}",
        ""
    ]
    return "\n".join(lines)


@app.command("home-appliance")
def home_appliance_cmd(
    stock: str = typer.Argument(..., help="Stock code, e.g. 000333"),
    name: Optional[str] = typer.Option(None, "--name", help="Company name for title/frontmatter"),
    y_req: float = typer.Option(0.07, "--y-req", help="Required minimum return, e.g. 0.07 for 7%"),
    out: Optional[str] = typer.Option(None, "--out", help="Obsidian card output path"),
):
    run_home_appliance(stock=stock, name=name, y_req=y_req, out=out)


@app.command("run")
def run(
    stock: str = typer.Argument(..., help="Stock code, e.g. 600519"),
    sleep: float = typer.Option(2.0, "--sleep", help="Sleep seconds between requests"),
    name: Optional[str] = typer.Option(None, "--name", help="Company name used for Obsidian card (only if --card)"),
    card: bool = typer.Option(True, "--card/--no-card", help="Generate Obsidian card after run (default: --card)"),
    out: Optional[str] = typer.Option(None, "--out", help="Obsidian card output path (only if --card)"),
    fix_ttm: bool = typer.Option(True, "--fix-ttm/--no-fix-ttm", help="Auto fix cumulative(YTD)->single-quarter->TTM after run"),
):
    # AUTO: force route by ASSET_TYPE_OVERRIDE (telecom)
    try:
        _s = str(stock)
    except Exception:
        _s = None
    if _s and _s in ASSET_TYPE_OVERRIDE and ASSET_TYPE_OVERRIDE[_s] == 'telecom':
        # 直接走电信模块（避免行业识别误判，比如 600941 被当成白酒）
        from .telecom import save_telecom_scorecard, save_telecom_obsidian_card
        save_telecom_scorecard(_s, name=None)
        save_telecom_obsidian_card(_s, name=None)
        return

    """
    Run full pipeline: fetch -> standardize -> metrics -> (optional) fix-ttm -> scorecard; optionally generate Obsidian card.
    """
    # pipeline
    # fetch implementation (stable): use fetch_and_save_raw
    from .fetch import fetch_and_save_raw

    # compat wrapper: keep the old name `fetch_raw` used by the pipeline below
    def fetch_raw(stock: str, sleep: float = 2.0):
        try:
            return fetch_and_save_raw(stock, sleep)  # type: ignore[misc]
        except TypeError:
            # older signature might not accept sleep
            return fetch_and_save_raw(stock)
    from .standardize import standardize_all as standardize_raw
    from .metrics import compute_metrics

    print(f"1) Fetch raw {stock}")
    fetch_raw(stock, sleep=sleep)
    print(f"2) Standardize {stock}")
    standardize_raw(stock)
    print(f"3) Compute metrics {stock}")
    compute_metrics(stock)

    if fix_ttm:
        fix_metrics_ttm(stock, in_place=True)

    # ✅ ALWAYS write scorecard to named path (if name provided)
    score_path = _named_path(stock, name, "scorecard")
    out_sc_default = save_scorecard(stock, name=name)
    out_sc = out_sc_default
    if name:
        import shutil
        try:
            shutil.copy2(out_sc_default, score_path)
            Path(out_sc_default).unlink(missing_ok=True)  # keep only named file

            out_sc = score_path
        except Exception:
            pass

    print(f"[green]Scorecard saved:[/green] {out_sc}")
    # optionally generate obsidian card
    if card:
        # if user explicitly gives --out, respect it, else use named path
        out_path = Path(out) if out else _named_path(stock, name, "obsidian_card")
        out_card = save_obsidian_card(stock, name=name, out_path=out_path)
        print(f"[green]Obsidian card saved:[/green] {out_card}")

    # ===== 保存历史快照（v1 最小版本）=====
    try:
        snapshot_data = {
            "report_date": "",
            "price": "",
            "pe_ttm": "",
            "dividend_yield": "",
            "total_light": ""
        }

        import re

        sc_path = Path(f"data/marts/{stock}_{name}_scorecard.md")
        if sc_path.exists():
            text = sc_path.read_text(encoding="utf-8")
            m = re.search(r"最新报告期\s*\|\s*([0-9\-]+)", text)
            if m:
                snapshot_data["report_date"] = m.group(1)
            m = re.search(r"-\s*总灯：([^\n]+)", text)
            if m:
                snapshot_data["total_light"] = m.group(1).strip()

        obs_path = Path(f"data/marts/{stock}_{name}_obsidian_card.md")
        if obs_path.exists():
            text = obs_path.read_text(encoding="utf-8")
            m = re.search(r"\*\*总灯\*\*：([^\n]+)", text)
            if m:
                snapshot_data["total_light"] = m.group(1).strip()

        import json

        market_path = Path(f"data/marts/{stock}_market_snapshot.json")
        if market_path.exists():
            with open(market_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            snapshot_data["price"] = str(data.get("price", ""))
            snapshot_data["pe_ttm"] = str(data.get("pe_ttm", ""))
            snapshot_data["dividend_yield"] = str(data.get("dividend_yield_ttm", ""))

        snapshot_data.update(_build_utilities_snapshot_fields(stock))
        if str(stock).zfill(6) == "600900" and not str(snapshot_data.get("total_light", "")).strip():
            snapshot_data["total_light"] = "观察（公用事业核心经营量/电价/来水数据待接入）"

        save_snapshot(stock, name, snapshot_data)

        # ===== 将历史变化模块写入 scorecard（v1：report_date / total_light）=====
        try:
            sc_path = Path(f"data/marts/{stock}_{name}_scorecard.md")
            if sc_path.exists():
                text = sc_path.read_text(encoding="utf-8")
                summary_marker = "## 信号变化摘要（Summary）"
                if summary_marker in text:
                    text = text.split(summary_marker, 1)[1]
                    next_marker = "\n# "
                    if next_marker in text:
                        text = text.split(next_marker, 1)[1]
                        text = "# " + text
                # 避免重复插入：如果旧模块已存在，先截断
                marker = "## 信号变化（历史快照 diff）"
                if marker in text:
                    text = text.split(marker)[0].rstrip() + "\n\n"
                diff_block = build_scorecard_diff_block(stock)
                summary = build_summary_block(stock)
                if summary:
                    text = summary + "\n" + text
                text = text.rstrip() + "\n\n" + diff_block + "\n"
                sc_path.write_text(text, encoding="utf-8")
                print(f"\\[diff] scorecard diff block updated: {sc_path}")

                # ===== 写入决策日志模块 =====
                try:
                    decision_block = build_decision_block(stock)
                    for marker in [
                        "## 上次观察记录（Decision Log）",
                        "## 上次决策（Decision Log）",
                    ]:
                        if marker in text:
                            text = text.split(marker)[0].rstrip() + "\n\n"
                    trigger_marker = "## 触发器提醒（Triggers）"
                    if trigger_marker in text:
                        text = text.split(trigger_marker)[0].rstrip() + "\n\n"
                    trigger_block = build_trigger_block(stock)
                    final_text = text.rstrip() + "\n\n" + decision_block + "\n"
                    if trigger_block:
                        final_text = final_text.rstrip() + "\n\n" + trigger_block + "\n"
                    sc_path.write_text(final_text, encoding="utf-8")
                    print(f"\\[decision] decision block updated: {sc_path}")
                except Exception as e:
                    print(f"\\[decision] failed: {e}")
        except Exception as e:
            print(f"\\[diff] scorecard diff block failed: {e}")
    except Exception as e:
        print(f"[history] snapshot failed: {e}")


@app.command("fix-ttm")
def fix_ttm_cmd(
    stock: str = typer.Argument(..., help="Stock code, e.g. 600050"),
):
    """
    Post-process metrics.parquet: convert cumulative(YTD) -> single-quarter -> true TTM columns.
    Writes back to: data/marts/<stock>_metrics.parquet
    """
    p = fix_metrics_ttm(stock, in_place=True)
    print(f"[green]TTM fixed metrics saved:[/green] {p}")


@app.command("card-legacy")
def card_legacy(
    stock: str = typer.Argument(..., help="Stock code, e.g. 600519"),
    name: Optional[str] = typer.Option(None, "--name", help="Company name for the card frontmatter/title"),
    out: Optional[str] = typer.Option(None, "--out", help="Output path, default: data/marts/<stock>_obsidian_card.md"),
):
    """
    Legacy card generator (kept for compatibility).
    """
    out_path = Path(out) if out else _named_path(stock, name, "obsidian_card")
    p = save_obsidian_card(stock, name=name, out_path=out_path)
    print(f"[green]Obsidian card saved:[/green] {p}")


@app.command("utilities")
def utilities_cmd(
    stock: str = typer.Argument(..., help="Stock code, e.g. 600900"),
    y_req: float = typer.Option(5.0, "--y-req", help="Required dividend yield anchor in percent, e.g. 5.0"),
):
    """
    Generate utilities enhanced scorecard and obsidian card.
    """
    ticker = str(stock).zfill(6)
    name_raw = _infer_company_name_from_marts(ticker)
    name_guess = _sanitize_company_name(name_raw, ticker)
    if not name_guess or name_guess == ticker:
        try:
            name_raw = resolve_company_name(ticker) or name_raw
        except Exception:
            pass
    if not name_raw or _sanitize_company_name(name_raw, ticker) == ticker:
        name_raw = resolve_utilities_name(ticker)

    name = _sanitize_company_name(name_raw, ticker)
    name_clean = _sanitize_company_name(name, ticker)

    marts = Path("data") / "marts"
    score_path = marts / f"{ticker}_{name_clean}_utilities_scorecard.md"
    card_path = marts / f"{ticker}_{name_clean}_utilities_obsidian_card.md"

    score_md = build_utilities_scorecard_md(ticker, name=name, y_req=y_req)
    card_md = build_utilities_obsidian_card_md(ticker, name=name, y_req=y_req)

    write_md(score_path, score_md, postprocess=True)
    write_md(card_path, card_md, postprocess=True)

    old_paths = [
        marts / f"{ticker}_utilities_scorecard.md",
        marts / f"{ticker}_utilities_obsidian_card.md",
        marts / f"{ticker}_{ticker}_utilities_scorecard.md",
        marts / f"{ticker}_{ticker}_utilities_obsidian_card.md",
        marts / f"{ticker}_{ticker}_obsidian_utilities_scorecard.md",
        marts / f"{ticker}_{ticker}_obsidian_utilities_obsidian_card.md",
    ]
    for p in old_paths:
        try:
            if p.exists() and p not in {score_path, card_path}:
                p.unlink()
        except Exception:
            pass

    print(f"[green]Utilities scorecard saved:[/green] {score_path}")
    print(f"[green]Utilities Obsidian card saved:[/green] {card_path}")


@app.command("utilities-summary")
def utilities_summary_cmd(
    stocks: list[str] = typer.Argument(..., help="One or more stock codes, e.g. 600900 601985"),
    y_req: float = typer.Option(5.0, "--y-req", help="Required dividend yield anchor in percent, e.g. 5.0"),
    obsidian_root: Optional[str] = typer.Option(None, "--obsidian-root", help="Optional Obsidian vault root path"),
    obsidian_relpath: str = typer.Option("行业/公用事业/00_行业入口_公用事业.md", "--obsidian-relpath", help="Relative path under vault root for synced entry page"),
):
    """
    Generate utilities industry summary page for multiple stocks.
    """
    marts = Path("data") / "marts"
    missing = [s for s in stocks if not _has_utilities_scorecard(marts, s)]
    if missing:
        print("[yellow]Missing utilities scorecard files for:[/yellow] " + ", ".join(missing))
        for s in missing:
            print(f"  - Please run first: fmvp utilities {s}")
        return

    missing_pipeline = stocks_missing_cip_ppe(stocks)
    if missing_pipeline:
        print("[yellow]Missing cip/ppe in metrics for:[/yellow] " + ", ".join(missing_pipeline))
        for s in missing_pipeline:
            print(f"  - Please run/rebuild pipeline first: fmvp run {s} --no-card")

    md = build_utilities_summary_md(stocks, y_req=y_req)
    out_path = marts / "utilities_summary.md"
    # Keep markdown table structure intact; skip postprocess for summary page.
    write_md(out_path, md, postprocess=False)

    industry_md = build_utilities_industry_card_md(stocks)
    industry_path = marts / "utilities_industry_card.md"
    write_md(industry_path, industry_md, postprocess=False)

    print(f"[green]Utilities summary saved:[/green] {out_path}")

    try:
        wrapped_md = _build_obsidian_summary_md(md)
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".md", delete=False) as tf:
            tf.write(wrapped_md)
            temp_path = Path(tf.name)
        try:
            vault_out = sync_md_to_obsidian(temp_path, rel_dst=obsidian_relpath, obsidian_root=obsidian_root)
        finally:
            try:
                temp_path.unlink(missing_ok=True)
            except Exception:
                pass
        print(f"[green]Utilities entry synced to Obsidian:[/green] {vault_out}")
    except Exception as e:
        print(f"[yellow]No Obsidian vault found; skip writing vault copy.[/yellow] ({e})")


@app.command("telecom-summary")
def telecom_summary_cmd(
    stocks: list[str] = typer.Argument(..., help="Telecom tickers"),
    obsidian_root: Optional[str] = typer.Option(None, "--obsidian-root"),
    obsidian_relpath: str = typer.Option("行业/电信/00_行业入口_电信.md", "--obsidian-relpath"),
):
    marts = Path("data") / "marts"
    md = build_telecom_summary_md(stocks)
    out_path = marts / "telecom_summary.md"
    write_md(out_path, md, postprocess=False)
    print(f"[green]Telecom summary saved:[/green] {out_path}")

    try:
        wrapped_md = _build_obsidian_entry_md(
            md,
            industry="telecom",
            source="fundamentals_mvp/data/marts/telecom_summary.md",
        )
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".md", delete=False) as tf:
            tf.write(wrapped_md)
            temp_path = Path(tf.name)
        try:
            vault_out = sync_md_to_obsidian(temp_path, rel_dst=obsidian_relpath, obsidian_root=obsidian_root)
        finally:
            try:
                temp_path.unlink(missing_ok=True)
            except Exception:
                pass
        print(f"[green]Telecom entry synced to Obsidian:[/green] {vault_out}")
    except Exception as e:
        print(f"[yellow]No Obsidian vault found; skip writing vault copy.[/yellow] ({e})")


@app.command("home-appliance-summary")
def home_appliance_summary_cmd(
    stocks: list[str] = typer.Argument(..., help="Home appliance tickers"),
    obsidian_root: Optional[str] = typer.Option(None, "--obsidian-root"),
    obsidian_relpath: str = typer.Option("行业/家电/00_行业入口_家电.md", "--obsidian-relpath"),
):
    out_path, vault_out = run_home_appliance_summary(
        stocks=stocks,
        obsidian_root=obsidian_root,
        obsidian_relpath=obsidian_relpath,
    )
    print(f"[green]Home appliance summary saved:[/green] {out_path}")
    if vault_out is not None:
        print(f"[green]Home appliance entry synced to Obsidian:[/green] {vault_out}")
    else:
        print("[yellow]No Obsidian vault found; skip writing vault copy.[/yellow]")


@app.command("semiconductor-summary")
def semiconductor_summary_cmd(
    stocks: list[str] = typer.Argument(..., help="Semiconductor tickers"),
    obsidian_root: Optional[str] = typer.Option(None, "--obsidian-root"),
    obsidian_relpath: str = typer.Option("行业/半导体/00_行业入口_半导体.md", "--obsidian-relpath"),
):
    out_path, local_entry_path, vault_out = run_semiconductor_summary(
        stocks=stocks,
        obsidian_root=obsidian_root,
        obsidian_relpath=obsidian_relpath,
    )
    print(f"[green]Semiconductor summary saved:[/green] {out_path}")
    print(f"[green]Semiconductor local entry saved:[/green] {local_entry_path}")
    if vault_out is not None:
        print(f"[green]Semiconductor entry synced to Obsidian:[/green] {vault_out}")
    else:
        print("[yellow]No Obsidian vault found; skip writing vault copy.[/yellow]")


@app.command("ai-compute-chain-summary")
def ai_compute_chain_summary_cmd(
    stocks: list[str] = typer.Argument(..., help="AI compute chain tickers"),
    obsidian_root: Optional[str] = typer.Option(None, "--obsidian-root"),
    obsidian_relpath: str = typer.Option("行业/AI算力链/00_行业入口_AI算力链.md", "--obsidian-relpath"),
    debug_text: bool = typer.Option(False, "--debug-text", help="Print text repr debug info"),
):
    out_path, local_entry_path, _ = run_ai_compute_chain_summary(
        stocks=stocks,
        obsidian_root=obsidian_root,
        obsidian_relpath=obsidian_relpath,
        debug_text=debug_text,
    )
    print(f"[green]AI compute chain summary saved:[/green] {out_path}")
    print(f"[green]AI compute chain entry synced to Obsidian:[/green] {local_entry_path}")


@app.command("ai-compute-chain-deep")
def ai_compute_chain_deep_cmd(
    stock: str = typer.Argument(..., help="AI compute chain ticker"),
    obsidian_root: Optional[str] = typer.Option(None, "--obsidian-root"),
    obsidian_relpath: Optional[str] = typer.Option(None, "--obsidian-relpath"),
):
    out_path, local_path, vault_out = run_ai_compute_chain_deepcard(
        stock=stock,
        obsidian_root=obsidian_root,
        obsidian_relpath=obsidian_relpath,
    )
    print(f"[green]AI compute chain deepcard saved:[/green] {out_path}")
    print(f"[green]AI compute chain local deepcard saved:[/green] {local_path}")
    if vault_out is not None:
        print(f"[green]AI compute chain deepcard synced to Obsidian:[/green] {vault_out}")
    else:
        print("[yellow]No Obsidian vault found; skip writing vault copy.[/yellow]")


@app.command("ai-compute-chain-compare")
def ai_compute_chain_compare_cmd(
    stocks: list[str] = typer.Argument(..., help="AI compute chain tickers to compare"),
    obsidian_root: Optional[str] = typer.Option(None, "--obsidian-root"),
    obsidian_relpath: Optional[str] = typer.Option(None, "--obsidian-relpath"),
):
    out_path, local_path, vault_out = run_ai_compute_chain_compare(
        stocks=stocks,
        obsidian_root=obsidian_root,
        obsidian_relpath=obsidian_relpath,
    )
    print(f"[green]AI compute chain compare page saved:[/green] {out_path}")
    print(f"[green]AI compute chain local compare page saved:[/green] {local_path}")
    if vault_out is not None:
        print(f"[green]AI compute chain compare page synced to Obsidian:[/green] {vault_out}")
    else:
        print("[yellow]No Obsidian vault found; skip writing vault copy.[/yellow]")


@app.command("ai-compute-chain-summary-v0")
def ai_compute_chain_summary_v0_cmd(
    obsidian_root: Optional[str] = typer.Option(None, "--obsidian-root"),
    obsidian_relpath: Optional[str] = typer.Option(None, "--obsidian-relpath"),
):
    out_path, local_path, vault_out = run_ai_compute_chain_v0_summary(
        obsidian_root=obsidian_root,
        obsidian_relpath=obsidian_relpath,
    )
    print(f"[green]AI compute chain v0 summary saved:[/green] {out_path}")
    print(f"[green]AI compute chain local v0 summary saved:[/green] {local_path}")
    if vault_out is not None:
        print(f"[green]AI compute chain v0 summary synced to Obsidian:[/green] {vault_out}")
    else:
        print("[yellow]No Obsidian vault found; skip writing vault copy.[/yellow]")


@app.command("biotech-summary-v0")
def biotech_summary_v0_cmd():
    build_biotech_summary_v0()


@app.command("biotech-deepcard-wuxi-v0")
def biotech_deepcard_wuxi_v0_cmd():
    build_biotech_deepcard_wuxi_apptec_v0()


@app.command("biotech-deepcard-beigene-v0")
def biotech_deepcard_beigene_v0_cmd():
    build_biotech_deepcard_beigene_v0()


@app.command("biotech-compare-wuxi-vs-beigene-v0")
def biotech_compare_wuxi_vs_beigene_v0_cmd():
    build_biotech_compare_wuxi_vs_beigene_v0()


@app.command("biotech-compare-zejing-vs-beigene-v0")
def biotech_compare_zejing_vs_beigene_v0_cmd():
    build_biotech_compare_zejing_vs_beigene_v0()


@app.command("biotech-3way-compare-v0")
def biotech_3way_compare_v0_cmd():
    build_biotech_3way_compare_v0()


@app.command("biotech-4way-compare-v1")
def biotech_4way_compare_v1_cmd():
    build_biotech_4way_compare_v1()


@app.command("biotech-data-sentinels-v0")
def biotech_data_sentinels_v0_cmd():
    build_biotech_data_sentinels_v0()


@app.command("biotech-sentinels-stage-summary-v0")
def biotech_sentinels_stage_summary_v0_cmd():
    build_biotech_sentinels_stage_summary_v0()


@app.command("biotech-sentinel-wuxi-v0")
def biotech_sentinel_wuxi_v0_cmd():
    build_biotech_sentinel_wuxi_v0()


@app.command("biotech-sentinel-beigene-v0")
def biotech_sentinel_beigene_v0_cmd():
    build_biotech_sentinel_beigene_v0()


@app.command("biotech-sentinel-zejing-v0")
def biotech_sentinel_zejing_v0_cmd():
    build_biotech_sentinel_zejing_v0()


@app.command("biotech-sentinel-zhixiang-v0")
def biotech_sentinel_zhixiang_v0_cmd():
    build_biotech_sentinel_zhixiang_v0()


@app.command("biotech-deepcard-zejing-v0")
def biotech_deepcard_zejing_v0_cmd():
    build_biotech_deepcard_zejing_v0()


@app.command("biotech-deepcard-zhixiang-v0")
def biotech_deepcard_zhixiang_v0_cmd():
    build_biotech_deepcard_zhixiang_v0()


@app.command("semiconductor")
def semiconductor_cmd(
    stock: str = typer.Argument(..., help="Semiconductor ticker"),
    obsidian_root: Optional[str] = typer.Option(None, "--obsidian-root"),
    obsidian_relpath: Optional[str] = typer.Option(None, "--obsidian-relpath"),
    ai: bool = typer.Option(
        False,
        "--ai",
        help="Enable local AI plain-language explainer for semiconductor card.",
    ),
):
    out_path, local_path, vault_out = run_semiconductor_card(
        stock=stock,
        obsidian_root=obsidian_root,
        obsidian_relpath=obsidian_relpath,
        ai_enabled=ai,
    )
    print(f"[green]Semiconductor card saved:[/green] {out_path}")
    print(f"[green]Semiconductor local card saved:[/green] {local_path}")
    if vault_out is not None:
        print(f"[green]Semiconductor card synced to Obsidian:[/green] {vault_out}")
    else:
        print("[yellow]No Obsidian vault found; skip writing vault copy.[/yellow]")


@app.command("semiconductor-deep")
def semiconductor_deep_cmd(
    stock: str = typer.Argument(..., help="Semiconductor ticker"),
    obsidian_root: Optional[str] = typer.Option(None, "--obsidian-root"),
    obsidian_relpath: Optional[str] = typer.Option(None, "--obsidian-relpath"),
):
    out_path, local_path, vault_out = run_semiconductor_deepcard(
        stock=stock,
        obsidian_root=obsidian_root,
        obsidian_relpath=obsidian_relpath,
    )
    print(f"[green]Semiconductor deepcard saved:[/green] {out_path}")
    print(f"[green]Semiconductor local deepcard saved:[/green] {local_path}")
    if vault_out is not None:
        print(f"[green]Semiconductor deepcard synced to Obsidian:[/green] {vault_out}")
    else:
        print("[yellow]No Obsidian vault found; skip writing vault copy.[/yellow]")


@app.command("obsidian-sync")
def obsidian_sync_cmd(
    src: str = typer.Option(..., "--src", help="Source markdown path"),
    relpath: str = typer.Option(..., "--relpath", help="Relative destination path under vault root"),
    obsidian_root: Optional[str] = typer.Option(None, "--obsidian-root", help="Optional Obsidian vault root path"),
):
    src_path = Path(src)
    out = sync_md_to_obsidian(src_path, rel_dst=relpath, obsidian_root=obsidian_root)
    print(f"[green]Synced to Obsidian:[/green] {out}")


@app.command("utilities-operating-import")
def utilities_operating_import_cmd(
    stock: str = typer.Argument(..., help="Ticker, e.g. 003816"),
    src: str = typer.Option(..., "--src", help="Source file path (CSV/XLSX/HTML)."),
    date_col: str = typer.Option("date", "--date-col", help="Date column name in source, e.g. 报告期"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Parse only; do not write CSV."),
):
    """Import utilities operating metrics into data/manual/utilities_operating_metrics.csv (upsert)."""
    res = import_utilities_operating_metrics(stock, src_path=src, date_col=date_col, dry_run=dry_run)
    print(f"[green]Imported operating metrics[/green] ticker={res.ticker} rows_in={res.rows_in} rows_out={res.rows_out}")
    print(f"[green]Target CSV:[/green] {res.out_path}")
    if dry_run:
        print("[yellow]DRY RUN preview (first rows):[/yellow]")
        try:
            from rich.console import Console
            from rich.table import Table

            t = Table(show_header=True, header_style="bold")
            for c in list(res.preview.columns):
                t.add_column(c)
            for _, r in res.preview.iterrows():
                t.add_row(*[str(r.get(c)) for c in res.preview.columns])
            Console().print(t)
        except Exception:
            print(res.preview.head(8).to_string(index=False))


@app.command("utilities-operating-bootstrap")
def utilities_operating_bootstrap(
    stock: str = typer.Argument(..., help="Ticker, e.g. 003816"),
    default_nuclear_uptime: Optional[float] = typer.Option(None, "--default-nuclear-uptime", help="Optional default uptime; omit to keep NA when bootstrapping missing rows"),
    utilities_type: Optional[str] = typer.Option(None, "--utilities-type", help="Optional type override: hydro or nuclear"),
):
    metrics_path = Path("data") / "marts" / f"{stock}_metrics.parquet"
    if not metrics_path.exists():
        print(f"[yellow]Metrics not found:[/yellow] {metrics_path}")
        print(f"Please run first: fmvp run {stock} --no-card")
        raise typer.Exit(code=1)

    import pandas as pd

    m = pd.read_parquet(metrics_path)
    if "date" not in m.columns:
        print(f"[yellow]Metrics missing date column:[/yellow] {metrics_path}")
        print(f"Please run first: fmvp run {stock} --no-card")
        raise typer.Exit(code=1)

    d = pd.to_datetime(m["date"], errors="coerce")
    dates = sorted({str(x.date()) for x in d.dropna()})[-8:]
    if not dates:
        print(f"[yellow]No valid dates found in metrics:[/yellow] {metrics_path}")
        raise typer.Exit(code=1)

    added, total = bootstrap_utilities_operating_rows(
        stock,
        dates=dates,
        default_nuclear_uptime=default_nuclear_uptime,
        utilities_type=utilities_type,
    )

    csv_path = Path("data") / "manual" / "utilities_operating_metrics.csv"
    print(f"[green]Bootstrapped operating rows:[/green] added={added} total_for_stock={total}")
    print(f"[green]Target CSV:[/green] {csv_path}")
    print(f"Next: fmvp utilities {stock}")
    print("Optional: fmvp utilities-summary 600900 601985 003816 --y-req 5.0")


@app.command("utilities-operating-clean")
def utilities_operating_clean(
    stock: str = typer.Argument(..., help="Ticker, e.g. 600900"),
    keep_inflow_tag: bool = typer.Option(False, "--keep-inflow-tag", help="Keep inflow_tag values during cleaning"),
    keep_nuclear_uptime: bool = typer.Option(False, "--keep-nuclear-uptime", help="Keep nuclear_uptime values during cleaning"),
    utilities_type: Optional[str] = typer.Option(None, "--utilities-type", help="Optional type override: hydro or nuclear"),
):
    changed, out_path = clean_utilities_operating_rows(
        stock,
        keep_inflow_tag=keep_inflow_tag,
        keep_nuclear_uptime=keep_nuclear_uptime,
        utilities_type=utilities_type,
    )
    print(f"[green]Utilities operating cleaned:[/green] ticker={str(stock).zfill(6)} changed={changed}")
    print(f"[green]Target CSV:[/green] {out_path}")


@app.command("market-cache")
def market_cache(
    stock: str = typer.Argument(..., help="Stock code, e.g. 600941"),
    price: float = typer.Option(..., "--price", help="Latest price, e.g. 94.31"),
    pe_ttm: float = typer.Option(..., "--pe-ttm", help="PE(TTM), e.g. 14.29"),
    dy_ttm: float = typer.Option(..., "--dy-ttm", help="Dividend yield TTM (percent like 5.07 or decimal like 0.0507)"),
):
    """
    Save a market snapshot cache to data/marts/<stock>_market_snapshot.json
    """
    out = Path("data") / "marts" / f"{stock}_market_snapshot.json"
    out.parent.mkdir(parents=True, exist_ok=True)

    dy = float(dy_ttm)
    # allow percent input
    if dy > 1.0:
        dy_val = dy
    else:
        dy_val = dy  # keep decimal; loader will normalize if needed

    obj = {
        "price": float(price),
        "pe_ttm": float(pe_ttm),
        "dividend_yield_ttm": float(dy_val),
        "asof": str(date.today()),
    }
    out.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[green]Market snapshot cached:[/green]\n{out}")


@app.command("market-snapshot")
def market_snapshot(stocks: list[str]):
    """
    自动拉取并保存一个或多个标的的 market_snapshot。
    单只失败不影响其他标的。
    """
    import builtins

    results = save_market_snapshots(stocks)
    failed = []
    for row in results:
        if row["ok"]:
            builtins.print(f"[market-snapshot] OK {row['stock']} -> {row['path']} ({row['message']})")
        else:
            failed.append(row)
            builtins.print(f"[market-snapshot] FAIL {row['stock']}: {row['message']}")
    builtins.print(f"[market-snapshot] summary: ok={len(results) - len(failed)} fail={len(failed)}")


@app.command("ob-clean")
def ob_clean(
    dry_run: bool = typer.Option(True, "--dry-run/--apply", help="Preview deletions by default; use --apply to delete."),
):
    if not str(OBSIDIAN_MARTS_DIR) or str(OBSIDIAN_MARTS_DIR) == ".":
        print("[yellow]FMVP_OBSIDIAN_MARTS_DIR is not set.[/yellow]")
        print("Please export FMVP_OBSIDIAN_MARTS_DIR to your Obsidian fundamentals_marts directory first.")
        raise typer.Exit(code=1)

    actions = clean_obsidian_marts(dry_run=dry_run)
    kept = sum(1 for a in actions if a.startswith("KEEP:"))
    removed = sum(1 for a in actions if a.startswith("REMOVE:"))
    skipped = sum(1 for a in actions if a.startswith("SKIP:"))

    mode = "DRY-RUN" if dry_run else "APPLY"
    print(f"[cyan]ob-clean mode:[/cyan] {mode}")
    print(f"[cyan]target:[/cyan] {OBSIDIAN_MARTS_DIR}")
    for a in actions:
        if a.startswith("REMOVE:"):
            print(f"[yellow]{a}[/yellow]")
        elif a.startswith("KEEP:"):
            print(f"[green]{a}[/green]")
        else:
            print(a)

    print(f"[bold]Summary[/bold] kept={kept} removed={removed} skipped={skipped}")


@app.command("marts-dedupe")
def marts_dedupe_cmd(
    target_dir: Optional[str] = typer.Option(None, "--target-dir", help="Target fundamentals_marts directory; defaults to FMVP_OBSIDIAN_MARTS_DIR or data/marts"),
    dry_run: bool = typer.Option(True, "--dry-run/--apply", help="Preview by default; use --apply to archive duplicates."),
):
    if target_dir:
        target = Path(target_dir).expanduser()
    elif str(OBSIDIAN_MARTS_DIR) and str(OBSIDIAN_MARTS_DIR) != ".":
        target = OBSIDIAN_MARTS_DIR
    else:
        target = Path("data") / "marts"

    report = dedupe_marts_directory(target, dry_run=dry_run)
    print(f"[cyan]marts-dedupe mode:[/cyan] {report['mode']}")
    print(f"[cyan]target:[/cyan] {report['target_dir']}")
    print(f"[cyan]archive:[/cyan] {report['archive_dir']}")
    if report.get("error"):
        print(f"[yellow]{report['error']}[/yellow]")
    print(f"[green]report md:[/green] {report['report_md']}")
    print(f"[green]report json:[/green] {report['report_json']}")
    for group in report.get("groups", []):
        print(f"KEEP {group['ticker']} {group['kind']}: {group['keep']}")
        if group.get("rename_to"):
            print(f"  RENAME -> {group['rename_to']}")
        for item in group.get("archive", []):
            print(f"  ARCHIVE -> {item}")


if __name__ == "__main__":
    app()
