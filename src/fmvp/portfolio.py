from pathlib import Path
import json

from fmvp.triggers import evaluate_trigger


def load_holdings() -> dict:
    path = Path("config/holdings.json")
    if not path.exists():
        return {"positions": []}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"positions": []}


def format_trigger_summary(stock: str) -> str:
    """
    将触发器结果压缩为组合摘要中的一行。
    """
    try:
        results = evaluate_trigger(stock)
    except Exception:
        return "触发器读取失败"
    if not results:
        return "无触发器"
    parts = []
    for item in results:
        level = item.get("level", "")
        reason = item.get("reason", "")
        parts.append(f"{level}：{reason}")
    return "；".join(parts)


def get_position_status(shares) -> str:
    """
    根据股数判断状态。
    shares > 0：持仓
    shares = 0：观察池
    """
    try:
        shares_num = float(shares)
    except Exception:
        shares_num = 0
    if shares_num > 0:
        return "持仓"
    return "观察池"


def build_action_suggestion(status: str, trigger_summary: str) -> str:
    """
    根据状态 + trigger 生成动作建议。
    """
    if status == "观察池" and "击球区" in trigger_summary:
        return "研究是否建仓"
    if status == "持仓" and "警告" in trigger_summary:
        return "复查是否减仓"
    if status == "持仓":
        return "继续持有/跟踪"
    return "继续观察"


def build_portfolio_summary() -> str:
    holdings = load_holdings()
    positions = holdings.get("positions", [])
    lines = [
        "# 组合摘要",
        "",
        f"- 持仓标的数：{len(positions)}",
        "",
        "| 股票 | 名称 | 状态 | 股数 | 成本 | 触发器 | 动作建议 |",
        "|---|---|---|---:|---:|---|---|",
    ]
    for p in positions:
        stock = p.get("stock", "")
        shares = p.get("shares", 0)
        status = get_position_status(shares)
        trigger_summary = format_trigger_summary(stock)
        action = build_action_suggestion(status, trigger_summary)
        lines.append(
            f"| {stock} | {p.get('name', '')} | {status} | {shares} | {p.get('cost', 0)} | {trigger_summary} | {action} |"
        )
    lines.append("")
    return "\n".join(lines)


def build_portfolio_actions() -> str:
    """
    生成组合动作清单。
    """
    holdings = load_holdings()
    positions = holdings.get("positions", [])
    lines = [
        "# 组合动作清单",
        "",
        "| 股票 | 名称 | 动作建议 | 原因 |",
        "|---|---|---|---|",
    ]
    action_count = 0
    for p in positions:
        stock = p.get("stock", "")
        name = p.get("name", "")
        shares = p.get("shares", 0)
        status = get_position_status(shares)
        trigger_summary = format_trigger_summary(stock)
        action = build_action_suggestion(status, trigger_summary)
        if action not in ["研究是否建仓", "复查是否减仓"]:
            continue
        lines.append(f"| {stock} | {name} | {action} | {trigger_summary} |")
        action_count += 1
    if action_count == 0:
        lines.append("| 无 | 无 | 当前无需要行动标的 | - |")
    lines.append("")
    return "\n".join(lines)


def save_portfolio_actions() -> Path:
    """
    保存组合动作清单 markdown。
    """
    out_path = Path("data/marts/portfolio_actions.md")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    text = build_portfolio_actions()
    out_path.write_text(text, encoding="utf-8")
    return out_path


def save_portfolio_summary() -> Path:
    out_path = Path("data/marts/portfolio_summary.md")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    text = build_portfolio_summary()
    out_path.write_text(text, encoding="utf-8")
    save_portfolio_actions()
    return out_path


def print_portfolio_summary() -> None:
    print(build_portfolio_summary())
