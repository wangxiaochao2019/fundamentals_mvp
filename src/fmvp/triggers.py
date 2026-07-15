from pathlib import Path
import json


def load_trigger_rules() -> dict:
    """
    读取触发器规则配置。JSON 版，无外部依赖。
    """
    path = Path("config/trigger_rules.json")
    default_rules = {
        "default": {
            "dividend_yield_hit_zone": 4.0,
            "total_light_rules": {
                "红灯": {
                    "level": "警告",
                    "reason": "总灯红灯，需复查基本面风险",
                },
                "橙灯": {
                    "level": "警告",
                    "reason": "总灯橙灯，信号恶化",
                },
                "黄灯": {
                    "level": "观察",
                    "reason": "总灯黄灯，维持跟踪",
                },
                "绿灯": {
                    "level": "观察",
                    "reason": "总灯绿灯，基本面信号较稳",
                },
            },
        },
        "stocks": {},
    }
    if not path.exists():
        return default_rules
    try:
        loaded = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default_rules
    if "default" not in loaded:
        loaded["default"] = default_rules["default"]
    if "stocks" not in loaded:
        loaded["stocks"] = {}
    if "total_light_rules" not in loaded["default"]:
        loaded["default"]["total_light_rules"] = default_rules["default"]["total_light_rules"]
    if "dividend_yield_hit_zone" not in loaded["default"]:
        loaded["default"]["dividend_yield_hit_zone"] = default_rules["default"]["dividend_yield_hit_zone"]
    return loaded


def load_latest_snapshot(stock: str) -> dict:
    base_dir = Path("data/history") / stock
    if not base_dir.exists():
        return {}
    files = sorted(base_dir.glob("*.json"))
    if not files:
        return {}
    latest = files[-1]
    with open(latest, "r", encoding="utf-8") as f:
        data = json.load(f)
    data["_snapshot_file"] = latest.name
    return data


def evaluate_trigger(stock: str) -> list[dict]:
    data = load_latest_snapshot(stock)
    if not data:
        return [{
            "level": "无数据",
            "reason": "未找到历史快照",
            "snapshot": ""
        }]
    total_light = str(data.get("total_light", ""))
    dividend_yield_raw = data.get("dividend_yield", "")
    rules = load_trigger_rules()
    default_rule = rules.get("default", {})
    stock_rule = rules.get("stocks", {}).get(stock, {})
    total_light_rules = default_rule.get("total_light_rules", {})
    dividend_yield_hit_zone = stock_rule.get(
        "dividend_yield_hit_zone",
        default_rule.get("dividend_yield_hit_zone", 4.0)
    )
    results = []

    matched = False
    for keyword, rule in total_light_rules.items():
        if keyword in total_light:
            results.append({
                "level": rule.get("level", "观察"),
                "reason": rule.get("reason", f"总灯包含{keyword}，维持跟踪"),
                "snapshot": data.get("_snapshot_file", "")
            })
            matched = True
            break
    if not matched:
        if str(stock).zfill(6) == "600900":
            results.append({
                "level": "观察",
                "reason": "公用事业核心经营量/电价/来水数据待接入，维持跟踪",
                "snapshot": data.get("_snapshot_file", "")
            })
        else:
            results.append({
                "level": "观察",
                "reason": "总灯暂未识别，需人工复查",
                "snapshot": data.get("_snapshot_file", "")
            })
    try:
        if dividend_yield_raw not in ("", None):
            dividend_yield = float(dividend_yield_raw)
            if dividend_yield >= float(dividend_yield_hit_zone):
                if "绿灯" in total_light:
                    results.append({
                        "level": "击球区",
                        "reason": f"绿灯 + 股息率 {dividend_yield}% 达到关注阈值 {dividend_yield_hit_zone}%",
                        "snapshot": data.get("_snapshot_file", "")
                    })
                elif "黄灯" in total_light:
                    results.append({
                        "level": "观察",
                        "reason": f"黄灯 + 股息率 {dividend_yield}% 较高，但需继续验证基本面",
                        "snapshot": data.get("_snapshot_file", "")
                    })
                elif "橙灯" in total_light or "红灯" in total_light:
                    results.append({
                        "level": "警告",
                        "reason": "高股息但基本面信号偏弱，禁止仅因股息率进入击球区",
                        "snapshot": data.get("_snapshot_file", "")
                    })
                else:
                    results.append({
                        "level": "观察",
                        "reason": f"股息率 {dividend_yield}% 较高，但总灯未明确，不直接进入击球区",
                        "snapshot": data.get("_snapshot_file", "")
                    })
    except Exception:
        pass
    return results


def print_triggers(stock: str) -> None:
    results = evaluate_trigger(stock)
    print(f"[triggers] stock={stock}")
    for item in results:
        print(f"- {item['level']}｜{item['reason']}｜snapshot={item.get('snapshot', '')}")


def build_trigger_block(stock: str) -> str:
    """
    生成可插入 scorecard 的触发器提醒模块。
    """
    results = evaluate_trigger(stock)
    lines = [
        "## 触发器提醒（Triggers）",
        ""
    ]
    for item in results:
        lines.append(
            f"- {item['level']}｜{item['reason']}｜snapshot={item.get('snapshot', '')}"
        )
    lines.append("")
    return "\n".join(lines)


def print_triggers_many(stocks: list[str]) -> None:
    """
    批量输出多个标的的触发器结果。
    """
    for stock in stocks:
        print_triggers(stock)


def build_triggers_report(stocks: list[str]) -> str:
    """
    生成 markdown 格式的触发器汇总报告。
    """
    lines = [
        "# 今日触发器汇总",
        "",
        "| 股票 | 等级 | 原因 | snapshot |",
        "|---|---|---|---|",
    ]
    for stock in stocks:
        results = evaluate_trigger(stock)
        for item in results:
            lines.append(
                f"| {stock} | {item['level']} | {item['reason']} | {item.get('snapshot', '')} |"
            )
    lines.append("")
    return "\n".join(lines)


def save_triggers_report(stocks: list[str]) -> Path:
    """
    保存触发器汇总报告 markdown。
    """
    report = build_triggers_report(stocks)
    out_path = Path("data/marts/triggers_report.md")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report, encoding="utf-8")
    return out_path
