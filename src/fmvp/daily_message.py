from pathlib import Path


def read_text(path: str) -> str:
    p = Path(path)
    if not p.exists():
        return ""
    return p.read_text(encoding="utf-8")


def parse_markdown_table_rows(text: str) -> list[list[str]]:
    """
    极简 Markdown 表格解析：
    只解析以 | 开头的普通数据行；
    跳过表头和分隔行。
    """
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


def _light_label(total_light: str) -> str:
    value = str(total_light or "").strip()
    for label in ["绿灯", "黄灯", "橙灯", "红灯", "观察"]:
        if label in value:
            return label
    return value or "未知"


def _clean_reason(reason: str) -> str:
    text = str(reason or "").strip()
    text = text.replace("观察：总灯绿灯，基本面信号较稳；", "")
    text = text.replace("观察：总灯黄灯，维持跟踪；", "")
    text = text.replace("击球区：", "")
    text = text.replace("（阈值 5.0%）", "")
    text = text.replace("5.28%", "5.3%")
    return text.strip("； ")


def build_valuation_map() -> dict[str, str]:
    text = read_text("data/marts/valuation_watch.md")
    rows = parse_markdown_table_rows(text)
    result = {}
    for row in rows:
        # valuation_watch: 股票 | 名称 | PE_TTM | 股息率 | 估值状态 | 备注
        if len(row) >= 5 and row[0] != "无":
            stock = row[0]
            status = row[4]
            result[stock] = status
    return result


def build_daily_message() -> str:
    """
    Investor OS 日报文本 v1.3：去重并突出变化感。
    """
    priority_text = read_text("data/marts/priority_research.md")
    actions_text = read_text("data/marts/portfolio_actions.md")
    compare_text = read_text("data/marts/industry_compare.md")
    priority_rows = parse_markdown_table_rows(priority_text)
    action_rows = parse_markdown_table_rows(actions_text)
    compare_rows = parse_markdown_table_rows(compare_text)
    valuation_map = build_valuation_map()

    p1_items = []
    for row in priority_rows:
        # priority_research: 股票 | 名称 | 原因 | 动作
        if len(row) >= 4 and row[0] != "无":
            p1_items.append({
                "stock": row[0],
                "name": row[1],
                "reason": row[2],
                "action": row[3],
            })

    action_items = []
    has_reduce_action = False
    for row in action_rows:
        # portfolio_actions: 股票 | 名称 | 动作建议 | 原因
        if len(row) >= 4 and row[0] != "无":
            item = {
                "stock": row[0],
                "name": row[1],
                "action": row[2],
                "reason": row[3],
            }
            action_items.append(item)
            if "减仓" in item["action"]:
                has_reduce_action = True

    compare_items = []
    for row in compare_rows:
        # industry_compare: 优先级 | 股票 | 名称 | 总灯 | 触发器 | 动作建议
        if len(row) >= 6:
            priority, stock, name, total_light, trigger, action = row[:6]
            compare_items.append({
                "priority": priority,
                "stock": stock,
                "name": name,
                "total_light": total_light,
                "light": _light_label(total_light),
                "action": action,
            })

    lines = [
        "Investor OS｜日报",
        "",
        "【今日变化】",
    ]
    if p1_items:
        for item in p1_items:
            lines.append(f"- {item['stock']} {item['name']} 继续维持 P1")
    else:
        lines.append("- 当前无 P1 标的")
    if not has_reduce_action:
        lines.append("- 当前无新增减仓信号")
    for item in compare_items:
        if item["light"] == "黄灯":
            lines.append(f"- {item['stock']} {item['name']} 维持黄灯观察")
        elif item["stock"] == "600900" and "观察" in item["total_light"]:
            lines.append(f"- {item['stock']} {item['name']} 维持公用事业观察状态")

    lines.extend([
        "",
        "【重点行动】",
    ])
    if p1_items:
        for item in p1_items:
            lines.extend([
                f"- {item['stock']} {item['name']}",
                f"  动作：{item['action']}",
                f"  原因：{_clean_reason(item['reason'])}",
                f"  估值：{valuation_map.get(item['stock'], '暂无估值数据')}",
            ])
    else:
        lines.append("- 当前无重点行动")

    lines.extend([
        "",
        "【组合状态】",
    ])
    if compare_items:
        for item in compare_items:
            valuation_status = valuation_map.get(item["stock"], "暂无估值数据")
            lines.append(f"- {item['priority']}｜{item['stock']}｜{item['light']}｜{valuation_status}")
    else:
        lines.append("- 暂无组合比较数据")

    lines.extend([
        "",
        "【一句结论】",
    ])
    if p1_items:
        names = "、".join(f"{item['stock']} {item['name']}" for item in p1_items)
        if len(p1_items) == 1:
            lines.extend([
                "当前系统仍只有一个明确行动信号：",
                f"{names}进入研究建仓阶段，",
                "其余标的维持观察。",
            ])
        else:
            lines.extend([
                "当前系统出现多个明确行动信号：",
                f"{names}需要优先研究，",
                "其余标的维持观察。",
            ])
    else:
        lines.extend([
            "当前系统暂无明确行动信号，",
            "整体维持观察。",
        ])
    lines.append("")
    return "\n".join(lines)


def save_daily_message() -> Path:
    out_path = Path("data/marts/investor_daily_message.txt")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    text = build_daily_message()
    out_path.write_text(text, encoding="utf-8")
    return out_path
