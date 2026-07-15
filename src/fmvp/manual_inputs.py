from __future__ import annotations

import csv
import re
from pathlib import Path


SUPPORTED_MANUAL_INPUTS = {
    "002270": {
        "name": "华明装备",
        "yaml_path": Path("data/manual/002270_huaming_p1_inputs.yaml"),
        "csv_paths": {
            "product_revenue": Path("data/manual/002270_product_revenue.csv"),
            "overseas_revenue": Path("data/manual/002270_overseas_revenue.csv"),
            "valuation_history": Path("data/manual/002270_valuation_history.csv"),
        },
    },
    "688676": {
        "name": "金盘科技",
        "yaml_path": Path("data/manual/688676_jinpan_p1_inputs.yaml"),
        "csv_paths": {
            "product_revenue": Path("data/manual/688676_product_revenue.csv"),
            "overseas_revenue": Path("data/manual/688676_overseas_revenue.csv"),
            "valuation_history": Path("data/manual/688676_valuation_history.csv"),
        },
    },
}
MARTS_DIR = Path("data/marts")
SECTIONS = (
    "product_revenue",
    "overseas_revenue",
    "valuation_history",
    "source_checklist",
)


def _supported(stock: str) -> tuple[str, dict]:
    ticker = str(stock).zfill(6)
    if ticker not in SUPPORTED_MANUAL_INPUTS:
        supported = "、".join(f"{code} {item['name']}" for code, item in SUPPORTED_MANUAL_INPUTS.items())
        raise ValueError(f"manual inputs v1 目前只支持 {supported}")
    return ticker, SUPPORTED_MANUAL_INPUTS[ticker]


def _read_text(path: Path) -> str:
    if not path.exists():
        return ""
    try:
        return path.read_text(encoding="utf-8")
    except Exception:
        return ""


def _clean_scalar(value: str) -> str:
    text = value.split(" #", 1)[0].strip()
    if len(text) >= 2 and text[0] == text[-1] and text[0] in {'"', "'"}:
        return text[1:-1]
    return text


def _root_scalar(text: str, key: str, fallback: str = "") -> str:
    pattern = re.compile(rf"^{re.escape(key)}:\s*(.*?)\s*$", flags=re.MULTILINE)
    match = pattern.search(text)
    if not match:
        return fallback
    return _clean_scalar(match.group(1)) or fallback


def _section_row_count(text: str, section: str) -> int:
    active = False
    count = 0
    for line in text.splitlines():
        if line.startswith(f"  {section}:"):
            active = True
            continue
        if active and re.match(r"^  [A-Za-z_][A-Za-z0-9_]*:\s*$", line):
            break
        if active and line.startswith("    - "):
            count += 1
    return count


def _pending_field_count(text: str) -> int:
    count = 0
    for line in text.splitlines():
        if ":" not in line or line.lstrip().startswith("#"):
            continue
        value = _clean_scalar(line.split(":", 1)[1])
        if value == "暂缺":
            count += 1
    return count


def _read_csv_rows(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        return []
    try:
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    except Exception:
        return []


def _csv_pending_field_count(rows_by_section: dict[str, list[dict[str, str]]]) -> int:
    return sum(
        1
        for rows in rows_by_section.values()
        for row in rows
        for value in row.values()
        if str(value or "").strip() == "暂缺"
    )


def _csv_status(rows_by_section: dict[str, list[dict[str, str]]]) -> str:
    """
    根据 CSV 人工录入状态判断进度。
    year/date 是模板定位字段，不代表已补数。
    """
    has_pending = False
    has_real_value = False
    preset_fields = {"year", "date"}
    for rows in rows_by_section.values():
        for row in rows:
            for field, value in row.items():
                if field in preset_fields:
                    continue
                text = str(value or "").strip()
                if text == "暂缺":
                    has_pending = True
                elif text:
                    has_real_value = True
    if not has_real_value:
        return "manual_pending"
    if has_pending:
        return "partial"
    return "complete"


def _csv_mode(item: dict) -> bool:
    return all(path.exists() for path in item["csv_paths"].values())


def load_manual_inputs_snapshot(stock: str = "002270") -> dict:
    """
    提供手工补数 CSV 快照给其他本地报告复用。
    CSV 文件齐全时返回 CSV 状态；否则保留 YAML 回退摘要。
    """
    ticker, item = _supported(stock)
    yaml_path = item["yaml_path"]
    yaml_text = _read_text(yaml_path)
    use_csv = _csv_mode(item)
    csv_rows = {
        section: _read_csv_rows(path)
        for section, path in item["csv_paths"].items()
    }
    if use_csv:
        return {
            "stock": ticker,
            "name": item["name"],
            "mode": "CSV 表格模式",
            "status": _csv_status(csv_rows),
            "pending": _csv_pending_field_count(csv_rows),
            "rows": csv_rows,
            "report_path": MARTS_DIR / f"{ticker}_{item['name']}_manual_inputs_check.md",
        }
    return {
        "stock": ticker,
        "name": item["name"],
        "mode": "YAML 旧模板模式",
        "status": _root_scalar(yaml_text, "status", "manual_pending") if yaml_path.exists() else "manual_pending",
        "pending": _pending_field_count(yaml_text),
        "rows": csv_rows,
        "report_path": MARTS_DIR / f"{ticker}_{item['name']}_manual_inputs_check.md",
    }


def build_manual_inputs_check(stock: str = "002270", name: str = "华明装备") -> str:
    """
    生成 P1 手工补数检查报告。
    v1 使用标准库优先读取 CSV 表格，CSV 不全时回退 YAML 旧模板。
    """
    ticker, item = _supported(stock)
    company = name or item["name"]
    snapshot = load_manual_inputs_snapshot(ticker)
    yaml_path = item["yaml_path"]
    yaml_text = _read_text(yaml_path)
    mode = snapshot["mode"]
    if mode == "CSV 表格模式":
        csv_rows = snapshot["rows"]
        counts = {section: len(csv_rows[section]) for section in item["csv_paths"]}
    else:
        counts = {section: _section_row_count(yaml_text, section) for section in SECTIONS}
    pending = snapshot["pending"]
    status = snapshot["status"]

    lines = [
        f"# {ticker} {company}｜P1 手工补数检查报告 v1",
        "",
        "## 0. 一句话结论",
        "",
        f"- 当前数据源模式：{mode}。",
        f"- 当前手工补数状态：{status}。",
        "- 状态约定：`manual_pending` 表示待录入，`partial` 表示已部分录入，`complete` 表示当前 P1 模板已补齐。",
        "- 后续人工填写优先使用 CSV 表格；CSV 文件不全时才回退到 YAML 旧模板。",
        "- 本报告只检查本地手工模板的存在性、行数和占位字段，不新增外部数据抓取。",
        "",
        "## 1. 文件存在性检查",
        "",
        f"- `{item['csv_paths']['product_revenue']}`：{'存在' if item['csv_paths']['product_revenue'].exists() else '缺失'}",
        f"- `{item['csv_paths']['overseas_revenue']}`：{'存在' if item['csv_paths']['overseas_revenue'].exists() else '缺失'}",
        f"- `{item['csv_paths']['valuation_history']}`：{'存在' if item['csv_paths']['valuation_history'].exists() else '缺失'}",
        f"- `{yaml_path}`：{'存在' if yaml_path.exists() else '缺失'}",
        f"- stock：{_root_scalar(yaml_text, 'stock', ticker)}",
        f"- name：{_root_scalar(yaml_text, 'name', company)}",
        f"- YAML version：{_root_scalar(yaml_text, 'version', '暂缺')}",
        "",
        "## 2. 已录入数据概览",
        "",
        "| 区块 | 总行数 |",
        "|---|---:|",
        f"| product_revenue | {counts['product_revenue']} |",
        f"| overseas_revenue | {counts['overseas_revenue']} |",
        f"| valuation_history | {counts['valuation_history']} |",
        "",
        "## 3. 暂缺字段统计",
        "",
        f"- 值为 `暂缺` 的字段数量：{pending}",
        f"- 统计来源：{mode}。",
        "- CSV 模式只统计三张 CSV 表格；YAML 回退模式统计旧模板标量占位。",
        "",
        "## 4. 下一步手工录入建议",
        "",
        f"1. 先打开 `{ticker}_product_revenue.csv`，用 2023、2024、2025 年报补分产品收入和分产品毛利率。",
        f"2. 再打开 `{ticker}_overseas_revenue.csv`，补海外收入、占比、增速和来源。",
        f"3. 用 `{ticker}_valuation_history.csv` 录入估值历史观察点和分位。",
        "4. 用巨潮资讯与公司公告核对订单、中标、海外合同和来源链接。",
        "5. YAML 文件保留作旧模板，不作为后续手工填写主入口。",
        "6. 补完后重新运行检查命令，确认占位字段持续减少。",
        "",
    ]
    return "\n".join(lines)


def save_manual_inputs_check(stock: str = "002270", name: str = "华明装备") -> Path:
    ticker, item = _supported(stock)
    company = name or item["name"]
    out_path = MARTS_DIR / f"{ticker}_{company}_manual_inputs_check.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(build_manual_inputs_check(ticker, company), encoding="utf-8")
    return out_path
