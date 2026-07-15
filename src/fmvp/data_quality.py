from pathlib import Path
import json

from fmvp.portfolio import load_holdings


MARTS_DIR = Path("data/marts")
HISTORY_DIR = Path("data/history")


COMMON_P0_FIELDS = ["总灯", "触发器", "PE_TTM", "股息率", "估值状态"]

TEMPLATE_FALLBACK = {
    "600519": "baijiu",
    "000858": "baijiu",
    "000568": "baijiu",
    "600809": "baijiu",
    "000333": "consumer_manufacturing",
    "000651": "consumer_manufacturing",
    "600690": "consumer_manufacturing",
    "002032": "consumer_manufacturing",
    "600900": "utilities",
    "000400": "ai_infra",
    "688676": "ai_infra",
    "600312": "ai_infra",
    "002270": "ai_infra",
    "600845": "ai_infra",
    "000977": "ai_infra",
}


def _read_text(path: Path) -> str:
    if not path.exists():
        return ""
    try:
        return path.read_text(encoding="utf-8")
    except Exception:
        return ""


def _parse_markdown_table_rows(text: str) -> list[list[str]]:
    rows = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("|") or "---" in line:
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        joined = "".join(cells)
        if any(h in joined for h in ["股票", "优先级"]):
            continue
        rows.append(cells)
    return rows


def _find_named_file(stock: str, suffix: str) -> Path | None:
    files = sorted(MARTS_DIR.glob(f"{stock}_*_{suffix}.md"))
    if files:
        return files[-1]
    direct = MARTS_DIR / f"{stock}_{suffix}.md"
    if direct.exists():
        return direct
    return None


def detect_template_family(stock: str) -> str:
    card = _find_named_file(stock, "obsidian_card")
    if card:
        for line in _read_text(card).splitlines():
            if line.strip().startswith("template_family:"):
                value = line.split(":", 1)[1].strip()
                if value and value != "generic":
                    return value
    return TEMPLATE_FALLBACK.get(stock, "generic")


def required_fields_by_template(template_family: str) -> dict[str, list[str]]:
    rules = {
        "baijiu": {
            "P0": ["OCF/净利", "预收强度", "NWC拖累", "DIO"],
            "P1": ["销售费用率", "合同负债", "存货", "应收账款"],
            "P2": ["批价", "渠道库存"],
        },
        "consumer_manufacturing": {
            "P0": ["OCF/净利", "FCF/净利", "DIO", "净现金", "CAPEX/收入"],
            "P1": ["销售费用率", "管理费用率", "应收账款", "存货"],
            "P2": [],
        },
        "utilities": {
            "P0": ["OCF/净利", "FCF/净利", "CAPEX/收入", "股息率"],
            "P1": ["资产负债率", "分红率", "经营现金流"],
            "P2": ["来水", "电价", "经营量"],
        },
        "ai_infra": {
            "P0": ["OCF/净利", "FCF/净利"],
            "P1": ["应收账款", "存货", "CAPEX/收入", "毛利率", "销售费用率"],
            "P2": ["订单", "景气度", "在手合同"],
        },
    }
    return rules.get(template_family, {
        "P0": ["OCF/净利", "FCF/净利"],
        "P1": ["毛利率", "销售费用率", "存货", "应收账款"],
        "P2": [],
    })


def _has_history_snapshot(stock: str) -> bool:
    base = HISTORY_DIR / stock
    return base.exists() and any(base.glob("*.json"))


def _market_snapshot(stock: str) -> dict:
    path = MARTS_DIR / f"{stock}_market_snapshot.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _valuation_map() -> dict[str, str]:
    rows = _parse_markdown_table_rows(_read_text(MARTS_DIR / "valuation_watch.md"))
    result = {}
    for row in rows:
        # valuation_watch: 股票 | 名称 | PE_TTM | 股息率 | 估值状态 | 备注
        if len(row) >= 5:
            result[row[0]] = row[4]
    return result


def _trigger_stocks() -> set[str]:
    rows = _parse_markdown_table_rows(_read_text(MARTS_DIR / "triggers_report.md"))
    result = set()
    for row in rows:
        # triggers_report: 股票 | 等级 | 原因 | snapshot
        if len(row) >= 4:
            result.add(row[0])
    return result


def _append_issue(rows: list[dict], stock: str, name: str, template: str, missing: str, layer: str, priority: str) -> None:
    rows.append({
        "stock": stock,
        "name": name,
        "template": template,
        "missing": missing,
        "layer": layer,
        "priority": priority,
    })


def audit_stock(stock: str, name: str, valuations: dict[str, str], trigger_stocks: set[str]) -> list[dict]:
    scorecard = _find_named_file(stock, "scorecard")
    obsidian_card = _find_named_file(stock, "obsidian_card")
    template_family = detect_template_family(stock)
    market = _market_snapshot(stock)
    has_snapshot = _has_history_snapshot(stock)
    rows: list[dict] = []

    missing_files = []
    if not scorecard:
        missing_files.append("scorecard")
    if not obsidian_card:
        missing_files.append("obsidian_card")
    if not has_snapshot:
        missing_files.append("snapshot")
    if len(missing_files) >= 3:
        _append_issue(rows, stock, name, template_family, f"严重缺失：{', '.join(missing_files)}", "日报/P1", "P0")
        return rows

    score_text = _read_text(scorecard) if scorecard else ""
    card_text = _read_text(obsidian_card) if obsidian_card else ""
    total_text = score_text + "\n" + card_text

    for missing_file in missing_files:
        _append_issue(rows, stock, name, template_family, missing_file, "日报/P1", "P0")
    if not market:
        _append_issue(rows, stock, name, template_family, "market_snapshot", "日报/P1", "P0")

    p0_missing = []
    if "总灯" not in total_text:
        p0_missing.append("总灯")
    if stock not in trigger_stocks:
        p0_missing.append("触发器")
    if market.get("pe_ttm") in ("", None):
        p0_missing.append("PE_TTM")
    if market.get("dividend_yield_ttm", market.get("dividend_yield")) in ("", None):
        p0_missing.append("股息率")
    if valuations.get(stock) in ("", None, "暂无估值数据"):
        p0_missing.append("估值状态")

    rules = required_fields_by_template(template_family)
    for field in rules.get("P0", []):
        if field not in total_text:
            p0_missing.append(field)
    if p0_missing:
        _append_issue(rows, stock, name, template_family, "、".join(dict.fromkeys(p0_missing)), "日报/P1", "P0")

    p1_missing = [field for field in rules.get("P1", []) if field not in total_text]
    if p1_missing:
        _append_issue(rows, stock, name, template_family, "、".join(p1_missing), "行业理解", "P1")

    p2_missing = [field for field in rules.get("P2", []) if field not in total_text]
    if p2_missing:
        _append_issue(rows, stock, name, template_family, "、".join(p2_missing), "行业特殊数据", "P2")

    if not rows:
        _append_issue(rows, stock, name, template_family, "无明显缺失", "已覆盖", "-")
    return rows


def build_data_quality_report() -> str:
    holdings = load_holdings()
    positions = holdings.get("positions", [])
    valuations = _valuation_map()
    trigger_stocks = _trigger_stocks()
    rows = []
    for p in positions:
        stock = str(p.get("stock", "")).zfill(6)
        name = str(p.get("name", ""))
        rows.extend(audit_stock(stock, name, valuations, trigger_stocks))

    order = {"P0": 0, "P1": 1, "P2": 2, "-": 9}
    rows = sorted(rows, key=lambda r: (order.get(r["priority"], 8), r["stock"], r["missing"]))

    lines = [
        "# 股票池数据完整性审计 v1",
        "",
        "| 股票 | 名称 | 模板 | 缺失项 | 影响层级 | 修复优先级 |",
        "|---|---|---|---|---|---|",
    ]
    for row in rows:
        lines.append(
            f"| {row['stock']} | {row['name']} | {row['template']} | {row['missing']} | {row['layer']} | {row['priority']} |"
        )
    lines.append("")
    return "\n".join(lines)


def save_data_quality_report() -> Path:
    out_path = MARTS_DIR / "data_quality_report.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(build_data_quality_report(), encoding="utf-8")
    return out_path
