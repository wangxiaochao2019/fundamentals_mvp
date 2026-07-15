from pathlib import Path
import json

from fmvp.portfolio import (
    load_holdings,
    get_position_status,
    format_trigger_summary,
    build_action_suggestion,
)
from fmvp.triggers import load_latest_snapshot
from fmvp.valuation import save_valuation_watch


def build_priority(action: str) -> str:
    """
    根据动作建议生成优先级。
    """
    if action in ["研究是否建仓", "复查是否减仓"]:
        return "P1"
    if action == "继续观察":
        return "P3"
    return "P2"


def build_priority_with_valuation(action: str, valuation_status: str) -> str:
    """
    根据动作建议 + 估值状态生成优先级。
    """
    if action in ["研究是否建仓", "复查是否减仓"]:
        if valuation_status in ["低估观察", "正常"]:
            return "P1"
        return "P2"
    if action == "继续持有/跟踪":
        return "P2"
    return "P3"


def _parse_markdown_table_rows(text: str) -> list[list[str]]:
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|"):
            continue
        if "---" in line:
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if not cells:
            continue
        joined = "".join(cells)
        if any(h in joined for h in ["股票名称", "股票", "优先级"]):
            continue
        rows.append(cells)
    return rows


def build_valuation_map() -> dict[str, str]:
    """
    读取估值观察层，用于 P1 优先级判断。
    """
    try:
        save_valuation_watch()
    except Exception:
        pass
    path = Path("data/marts/valuation_watch.md")
    if not path.exists():
        return {}
    rows = _parse_markdown_table_rows(path.read_text(encoding="utf-8"))
    result = {}
    for row in rows:
        # valuation_watch: 股票 | 名称 | PE_TTM | 股息率 | 估值状态 | 备注
        if len(row) >= 5 and row[0] != "无":
            result[row[0]] = row[4]
    return result


def priority_sort_key(priority: str) -> int:
    """
    行业比较排序权重。
    """
    mapping = {
        "P1": 1,
        "P2": 2,
        "P3": 3,
    }
    return mapping.get(priority, 9)


def build_industry_compare() -> str:
    """
    生成行业横向比较最小版。
    """
    holdings = load_holdings()
    positions = holdings.get("positions", [])
    valuation_map = build_valuation_map()
    lines = [
        "# 行业横向比较 v1",
        "",
        "| 优先级 | 股票 | 名称 | 总灯 | 触发器 | 动作建议 |",
        "|---|---|---|---|---|---|",
    ]
    rows = []
    for p in positions:
        stock = p.get("stock", "")
        name = p.get("name", "")
        shares = p.get("shares", 0)
        snapshot = load_latest_snapshot(stock)
        total_light = snapshot.get("total_light") or "未知"
        trigger_summary = format_trigger_summary(stock)
        status = get_position_status(shares)
        action = build_action_suggestion(status, trigger_summary)
        valuation_status = valuation_map.get(stock, "暂无估值数据")
        priority = build_priority_with_valuation(action, valuation_status)
        rows.append({
            "priority": priority,
            "stock": stock,
            "name": name,
            "total_light": total_light,
            "trigger_summary": trigger_summary,
            "action": action,
        })
    rows = sorted(rows, key=lambda x: priority_sort_key(x.get("priority", "")))
    for row in rows:
        lines.append(
            f"| {row['priority']} | {row['stock']} | {row['name']} | {row['total_light']} | {row['trigger_summary']} | {row['action']} |"
        )
    lines.append("")
    return "\n".join(lines)


def build_priority_research() -> str:
    """
    生成优先研究清单（只保留 P1）。
    """
    holdings = load_holdings()
    positions = holdings.get("positions", [])
    valuation_map = build_valuation_map()
    lines = [
        "# 优先研究清单",
        "",
        "| 股票 | 名称 | 原因 | 动作 |",
        "|---|---|---|---|",
    ]
    count = 0
    for p in positions:
        stock = p.get("stock", "")
        name = p.get("name", "")
        shares = p.get("shares", 0)
        trigger_summary = format_trigger_summary(stock)
        status = get_position_status(shares)
        action = build_action_suggestion(status, trigger_summary)
        valuation_status = valuation_map.get(stock, "暂无估值数据")
        priority = build_priority_with_valuation(action, valuation_status)
        if priority != "P1":
            continue
        lines.append(f"| {stock} | {name} | {trigger_summary} | {action} |")
        count += 1
    if count == 0:
        lines.append("| 无 | 无 | 当前无 P1 标的 | - |")
    lines.append("")
    return "\n".join(lines)


def save_priority_research() -> Path:
    """
    保存优先研究清单 markdown。
    """
    out_path = Path("data/marts/priority_research.md")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    text = build_priority_research()
    out_path.write_text(text, encoding="utf-8")
    return out_path


def save_industry_compare() -> Path:
    """
    保存行业横向比较 markdown。
    """
    out_path = Path("data/marts/industry_compare.md")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    text = build_industry_compare()
    out_path.write_text(text, encoding="utf-8")
    save_priority_research()
    return out_path
