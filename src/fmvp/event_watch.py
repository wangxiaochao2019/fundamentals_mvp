from pathlib import Path
import json


EVENTS_CONFIG = Path("config/industry_events.json")
OUT_PATH = Path("data/marts/industry_event_watch.md")


def load_industry_events() -> dict:
    """
    读取行业关键事件配置。
    配置缺失或解析失败时返回安全空数据，避免阻断日报链路。
    """
    if not EVENTS_CONFIG.exists():
        return {"industries": []}
    try:
        return json.loads(EVENTS_CONFIG.read_text(encoding="utf-8"))
    except Exception as exc:
        return {
            "industries": [],
            "_error": str(exc),
        }


def build_industry_event_watch() -> str:
    """
    行业关键事件观察。
    从 JSON 配置渲染 markdown；这是结构验证层，不做新闻聚合或自动摘要。
    """
    data = load_industry_events()
    lines = ["# 行业关键事件观察", ""]

    if data.get("_error"):
        lines.extend([
            f"> 配置读取失败：{data['_error']}",
            "",
        ])

    industries = data.get("industries", [])
    if not industries:
        lines.extend([
            "_暂无行业事件配置_",
            "",
        ])
        return "\n".join(lines)

    for industry in industries:
        lines.extend([
            f"## {industry.get('industry', '未命名行业')}",
            "",
        ])
        for section in industry.get("sections", []):
            lines.extend([
                f"### {section.get('title', '未命名观察项')}",
                "",
            ])
            events = section.get("events", [])
            if not events:
                lines.extend([
                    "- 暂无事件",
                    "",
                ])
                continue
            for event in events:
                lines.extend([
                    f"- 状态：{event.get('status', '待验证')}",
                    f"- 日期：{event.get('date', '')}",
                    f"- 来源：{event.get('source', '')}",
                    f"- 链接：{event.get('link', '')}",
                    f"- 事件：{event.get('event', '')}",
                    "- 结构观察：",
                ])
                observations = event.get("observations", [])
                if observations:
                    for obs in observations:
                        lines.append(f"  - {obs}")
                else:
                    lines.append("  - 暂无结构观察")
                lines.append("")
    return "\n".join(lines)


def save_industry_event_watch() -> Path:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(build_industry_event_watch(), encoding="utf-8")
    return OUT_PATH
