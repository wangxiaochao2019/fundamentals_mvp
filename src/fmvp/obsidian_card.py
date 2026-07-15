from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from .config import MART_DIR, STD_DIR
from .terminal_risk import append_terminal_risk_section


def _safe_name(name: str | None) -> str:
    if not name:
        return ""
    bad = '\\/:*?"<>|\n\r\t'
    cleaned = str(name).strip()
    for ch in bad:
        cleaned = cleaned.replace(ch, "_")
    cleaned = cleaned.replace(" ", "_")
    while "__" in cleaned:
        cleaned = cleaned.replace("__", "_")
    return cleaned.strip("_")


def _scorecard_candidates(stock_code: str, name: str | None = None) -> list[Path]:
    candidates: list[Path] = []
    safe_name = _safe_name(name)
    if safe_name:
        candidates.append(MART_DIR / f"{stock_code}_{safe_name}_scorecard.md")
    candidates.append(MART_DIR / f"{stock_code}_scorecard.md")
    return candidates


def _resolve_scorecard_path(stock_code: str, name: str | None = None) -> Path:
    for path in _scorecard_candidates(stock_code, name=name):
        if path.exists():
            return path
    return _scorecard_candidates(stock_code, name=name)[0]

def _read_text(p: Path) -> str:
    return p.read_text(encoding="utf-8")

def _asset_type_for_stock(stock_code: str) -> str:
    ai_infra_stocks = {
        "000400",
        "688676",
        "600312",
        "002270",
        "600845",
        "000977",
    }
    ticker = str(stock_code).zfill(6)
    if ticker in ai_infra_stocks:
        return "AI算力/电力设备"
    asset_type_map = {
        "600519": "白酒",
        "000333": "家电",
        "600690": "家电",
        "000651": "家电",
        "002032": "家电",
        "600900": "公用事业",
        "600941": "电信运营商",
    }
    return asset_type_map.get(ticker, "未分类")

def _template_family_for_asset_type(asset_type: str) -> str:
    template_family_map = {
        "白酒": "baijiu",
        "家电": "consumer_manufacturing",
        "公用事业": "utilities",
        "电信运营商": "telecom",
        "AI算力/电力设备": "ai_infra",
        "未分类": "generic",
    }
    return template_family_map.get(asset_type, "generic")

def _m1(text: str, pattern: str) -> str | None:
    m = re.search(pattern, text, flags=re.M)
    return m.group(1).strip() if m else None

def _extract_table_block(text: str, title_line: str) -> str | None:
    idx = text.find(title_line)
    if idx < 0:
        return None
    tail = text[idx:]
    m = re.search(r"(\|.+\|\n\|[-:| ]+\|\n(?:\|.*\|\n)+)", tail)
    return m.group(1).strip() if m else None

def _extract_block_until_blank(text: str, start_prefix: str, max_lines: int = 30) -> str | None:
    lines = text.splitlines()
    try:
        i = next(i for i, ln in enumerate(lines) if ln.strip().startswith(start_prefix))
    except StopIteration:
        return None
    out = []
    for ln in lines[i:i+max_lines]:
        if ln.strip() == "":
            break
        out.append(ln)
    return "\n".join(out).strip() if out else None

def _extract_list_block_with_children(text: str, start_prefix: str, max_lines: int = 12) -> str | None:
    lines = text.splitlines()
    try:
        i = next(i for i, ln in enumerate(lines) if ln.strip().startswith(start_prefix))
    except StopIteration:
        return None
    out = [lines[i]]
    for ln in lines[i + 1:i + max_lines]:
        if ln.strip() == "":
            break
        if ln.startswith("  "):
            out.append(ln)
            continue
        break
    return "\n".join(out).strip() if out else None

def _dedup_consecutive_blocks(block: str) -> str:
    if not block:
        return block
    parts = block.splitlines()
    new = []
    prev_line = None
    for ln in parts:
        if ln == prev_line and ln.strip().startswith("- 现金质量拆解（TTM"):
            continue
        new.append(ln)
        prev_line = ln
    s = "\n".join(new)
    s = re.sub(r"(\- 现金质量拆解（TTM[^\n]*\n(?:\s*\- .+\n?){4})\1", r"\1", s, flags=re.M)
    return s.strip()

def _fmt_pct(value: object) -> str:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "暂缺"
    if v != v:
        return "暂缺"
    return f"{v * 100:.1f}%"

def _fmt_pct_or_missing(value: object) -> str:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "暂缺"
    if v != v:
        return "暂缺"
    pct = v if abs(v) > 1 else v * 100
    return f"{pct:.1f}%"

def _pct_to_ratio(value: object) -> float | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if v != v:
        return None
    return v / 100 if abs(v) > 1 else v

def _fmt_money_yi(value: object) -> str:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return "暂缺"
    if v != v:
        return "暂缺"
    return f"{v / 100000000:.2f}亿"

def _ratio(num: object, den: object) -> float | None:
    try:
        n = float(num)
        d = float(den)
    except (TypeError, ValueError):
        return None
    if n != n or d != d or d == 0:
        return None
    return n / d

def _load_utilities_min_metrics(stock_code: str) -> dict[str, str]:
    metrics = {
        "ocf_to_ni": "暂缺",
        "capex_to_revenue": "暂缺",
        "debt_to_asset": "暂缺",
        "dividend_yield": "暂缺",
        "interest_expense": "暂缺",
        "fcf_to_ni": "暂缺",
        "payout_ratio": "暂缺",
    }
    metrics_path = MART_DIR / f"{stock_code}_metrics.parquet"
    try:
        import pandas as pd

        if metrics_path.exists():
            df = pd.read_parquet(metrics_path)
            if not df.empty:
                row = df.sort_values("date").iloc[-1] if "date" in df.columns else df.iloc[-1]
                ocf_to_ni = row.get("ocf_to_ni_ttm")
                if ocf_to_ni is None:
                    ocf_to_ni = _ratio(row.get("ocf_ttm"), row.get("net_income_ttm"))
                capex_to_revenue = _ratio(row.get("capex_ttm"), row.get("revenue_ttm"))
                fcf_to_ni = _ratio(row.get("fcf_ttm"), row.get("net_income_ttm"))

                metrics["ocf_to_ni"] = _fmt_pct(ocf_to_ni)
                metrics["capex_to_revenue"] = _fmt_pct(capex_to_revenue)
                metrics["fcf_to_ni"] = _fmt_pct(fcf_to_ni)
                metrics["interest_expense"] = _fmt_money_yi(row.get("fin_expense"))

        balance_path = STD_DIR / f"{stock_code}_balance_std.parquet"
        if balance_path.exists():
            bal = pd.read_parquet(balance_path)
            if not bal.empty:
                bal_row = bal.sort_values("date").iloc[-1] if "date" in bal.columns else bal.iloc[-1]
                debt_to_asset = bal_row.get("debt_to_asset")
                if debt_to_asset is None:
                    debt_to_asset = bal_row.get("asset_liability_ratio")
                if debt_to_asset is None:
                    debt_to_asset = bal_row.get("liab_to_asset")
                if debt_to_asset is None:
                    debt_to_asset = _ratio(bal_row.get("total_liabilities"), bal_row.get("total_assets"))
                metrics["debt_to_asset"] = _fmt_pct(debt_to_asset)
    except Exception:
        return metrics
    market_path = MART_DIR / f"{stock_code}_market_snapshot.json"
    if market_path.exists():
        try:
            market = json.loads(market_path.read_text(encoding="utf-8"))
            dy = market.get("dividend_yield_ttm", market.get("dividend_yield"))
            pe = market.get("pe_ttm")
            metrics["dividend_yield"] = _fmt_pct_or_missing(dy)
            dy_ratio = _pct_to_ratio(dy)
            payout_ratio = None
            if dy_ratio is not None and pe not in (None, ""):
                payout_ratio = dy_ratio * float(pe)
            metrics["payout_ratio"] = _fmt_pct(payout_ratio)
        except Exception:
            pass
    return metrics

def _render_utilities_placeholder_card(stock_code: str, name: str, report_date: str, updated: str, asset_type: str, template_family: str, score: str) -> str:
    metrics = _load_utilities_min_metrics(stock_code)
    score_overrides = {
        "ocf_to_ni": _m1(score, r"- 现金质量（TTM OCF/净利）：([^\n]+)"),
        "fcf_to_ni": _m1(score, r"- FCF/净利：([^\n]+)"),
        "capex_to_revenue": _m1(score, r"- CAPEX/收入：([^\n]+)"),
        "debt_to_asset": _m1(score, r"- 资产负债率：([^\n]+)"),
        "dividend_yield": _m1(score, r"- 股息率：([^\n]+)"),
        "payout_ratio": _m1(score, r"- 估算分红率：([^\n]+)"),
        "interest_expense": _m1(score, r"\| 利息费用 \| ([^|]+) \|"),
    }
    for key, value in score_overrides.items():
        if value:
            metrics[key] = value.strip()

    return f"""---
asset_type: {asset_type}
template_family: {template_family}
template_version: utilities_min_v0
ticker: {stock_code}
name: {name}
data_source: AKShare+Sina
report_date: {report_date}
updated: {updated}
version: v1
---

# 资产卡｜{stock_code} {name}｜{report_date}

## 0）一句话结论（信号优先）
- **总灯**：观察（公用事业核心经营量/电价/来水数据待接入）
- **模板族**：{template_family}
- **资产类型**：公用事业
- **当前判断**：基于现有财务数据的最小可用观察，重点看现金流、资本开支、负债与分红能力。
- **上次决策**：暂无该标的决策记录

## 1）公用事业四个核心信号

| 信号 | 当前值 | 观察含义 |
|---|---:|---|
| 现金质量（OCF/净利） | {metrics["ocf_to_ni"]} | 越高越好，低于 80% 需警惕利润含现金不足 |
| CAPEX/收入 | {metrics["capex_to_revenue"]} | 越高说明资本开支压力越大 |
| 资产负债率 | {metrics["debt_to_asset"]} | 公用事业可接受一定杠杆，但持续抬升需警惕 |
| 股息率/分红能力 | {metrics["dividend_yield"]} | 公用事业投资的核心回报来源之一 |

## 2）经营量与价格哨兵（待接入）

- 发电量：待接入
- 利用小时：待接入
- 上网电价：待接入
- 来水情况：待接入
- 政策电价风险：待接入

当前 v0 主要基于财务报表指标；经营量、电价、来水等行业高价值数据将在后续版本接入。

## 3）资本开支与负债压力

- CAPEX/收入：{metrics["capex_to_revenue"]}
- 资产负债率：{metrics["debt_to_asset"]}
- 利息费用：{metrics["interest_expense"]}
- 观察：
  - 如果 CAPEX/收入持续高企，自由现金流可能被压制。
  - 如果负债率和利息费用同步上行，分红稳定性需要重新评估。

## 4）现金流与分红能力

- OCF/净利：{metrics["ocf_to_ni"]}
- FCF/净利：{metrics["fcf_to_ni"]}
- 股息率：{metrics["dividend_yield"]}
- 估算分红率：{metrics["payout_ratio"]}（股息率 × PE_TTM）
- 说明：估算分红率使用 股息率 × PE_TTM 近似，不等同于财报口径的“现金分红总额 / 归母净利润”。
- 观察：
  - 公用事业不是只看利润，而是看利润能否转化为现金。
  - 对长江电力这类资产，分红稳定性比短期利润弹性更重要。

## 5）触发器：什么时候升级 / 降级

### 升级观察

满足任一条，可提高关注：

- OCF/净利持续高于 100%
- CAPEX/收入下降，自由现金流改善
- 负债率稳定或下降
- 股息率进入有吸引力区间
- 分红政策稳定

### 降级观察

满足任一条，需要谨慎：

- OCF/净利低于 80%
- CAPEX/收入持续高企
- 负债率连续上升
- 利息费用明显上行
- 估算分红率过高但现金流跟不上
- 来水、电价、政策出现不利变化

## 6）当前系统状态

- scorecard 已生成
- diff/snapshot 已生成
- decision_log 已按 stock 隔离
- Obsidian card 已按 asset_type / template_family 路由
- 当前模板版本：utilities_min_v0
"""

def _render_home_appliance_min_card(stock_code: str, name: str, report_date: str, updated: str, asset_type: str, template_family: str, score: str) -> str:
    total_light = _m1(score, r"- 总灯：([^\n]+)") or "黄灯（家电关键指标需继续观察）"
    ocf = _m1(score, r"- 现金质量（TTM OCF/净利）：([^\n]+)") or "暂缺"
    fcf = _m1(score, r"- FCF/净利：([^\n]+)") or "暂缺"
    capex = _m1(score, r"- CAPEX/收入：([^\n]+)") or "暂缺"
    dio = _m1(score, r"- 存货周转（DIO）：([^\n]+)") or "暂缺"
    net_cash = _m1(score, r"- 净现金：([^\n]+)") or "暂缺"
    dividend_yield = _m1(score, r"- 分红能力：股息率 ([^\n]+)") or _m1(score, r"\| 股息率 \| ([^|]+) \|") or "暂缺"
    action = _m1(score, r"- 当前动作：([^\n]+)") or "继续观察"
    return f"""---
asset_type: {asset_type}
template_family: {template_family}
ticker: {stock_code}
name: {name}
data_source: AKShare+Sina
report_date: {report_date}
updated: {updated}
version: v1
---

# 资产卡｜{stock_code} {name}｜{report_date}

## 0）一句话结论（信号优先）
- **总灯**：{total_light}
- **资产类型**：家电
- **当前动作**：{action}

## 1）家电核心信号
| 信号 | 当前值 |
|---|---:|
| 现金质量（OCF/净利） | {ocf} |
| FCF/净利 | {fcf} |
| CAPEX/收入 | {capex} |
| DIO | {dio} |
| 净现金 | {net_cash} |
| 股息率 | {dividend_yield} |

## 2）观察重点
- 库存与 DIO 是否持续健康
- 现金质量与 FCF 是否维持高于利润
- 净现金安全垫是否保持为正
- 股息率吸引力是否仍来自现金流支撑

## 3）当前系统状态
- scorecard 已生成
- diff/snapshot 已生成
- decision_log 已按 stock 隔离
- Obsidian card 已按 asset_type / template_family 路由
"""


def _render_telecom_placeholder_card(stock_code: str, name: str, report_date: str, updated: str, asset_type: str, template_family: str) -> str:
    return f"""---
asset_type: {asset_type}
template_family: {template_family}
ticker: {stock_code}
name: {name}
data_source: AKShare+Sina
report_date: {report_date}
updated: {updated}
version: v1
---

# 资产卡｜{stock_code} {name}｜{report_date}

## 0）一句话结论（信号优先）
- **模板族**：{template_family}
- **说明**：当前标的属于电信运营商，已停止套用消费品/白酒增强模板。
- **下一步**：接入电信运营商专属模板，重点观察用户、ARPU、云业务、CAPEX、自由现金流与派息能力。

## 1）电信运营商核心观察项（占位）
- 移动用户 / ARPU：
- 宽带用户：
- 云业务收入：
- CAPEX / 收入：
- FCF：
- 派息率 / 股息率：
- 负债率：

## 2）当前系统状态
- scorecard 已生成
- diff/snapshot 已生成
- decision_log 已按 stock 隔离
- Obsidian card 已按 asset_type 路由
"""


def _render_ai_infra_min_card(stock_code: str, name: str, report_date: str, updated: str, asset_type: str, template_family: str, score: str) -> str:
    total_light = _m1(score, r"- 总灯：([^\n]+)") or "观察（AI算力/电力设备行业模板v0，核心订单/景气度数据待接入）"
    ocf = _m1(score, r"- 现金质量（TTM OCF/净利）：([^\n]+)") or "暂缺"
    fcf = _m1(score, r"- FCF/净利：([^\n]+)") or "暂缺"
    capex = _m1(score, r"- CAPEX/收入：([^\n]+)") or "暂缺"
    ar_to_revenue = _m1(score, r"\| 应收账款/收入 \| ([^|]+) \|") or "暂缺"
    inventory = _m1(score, r"\| 存货 \| ([^|]+) \|") or "暂缺"
    net_cash = _m1(score, r"\| 净现金 \| ([^|]+) \|") or "暂缺"
    return f"""---
asset_type: {asset_type}
template_family: {template_family}
template_version: ai_infra_min_v0
ticker: {stock_code}
name: {name}
data_source: AKShare+Sina
report_date: {report_date}
updated: {updated}
version: v1
---

# 资产卡｜{stock_code} {name}｜{report_date}

## 0）一句话结论（信号优先）
- **总灯**：{total_light}
- **模板族**：{template_family}
- **资产类型**：AI算力/电力设备
- **当前判断**：当前为观察版模板，重点看现金流质量、资本开支、应收与存货变化。

## 1）AI算力/电力设备核心观察项
| 信号 | 当前值 |
|---|---:|
| 现金质量（OCF/净利） | {ocf} |
| FCF/净利 | {fcf} |
| CAPEX/收入 | {capex} |
| 应收账款/收入 | {ar_to_revenue} |
| 存货 | {inventory} |
| 净现金 | {net_cash} |

## 2）重点观察
- 现金流质量
- CAPEX压力
- 应收账款变化
- 存货变化
- 行业景气周期

## 3）当前系统状态
- scorecard 已生成
- diff/snapshot 已生成
- decision_log 已按 stock 隔离
- Obsidian card 已按 asset_type / template_family 路由
- 当前模板版本：ai_infra_min_v0
"""

def render_obsidian_card(stock_code: str, name: str | None = None) -> str:
    score_path = _resolve_scorecard_path(stock_code, name=name)
    if not score_path.exists():
        raise FileNotFoundError(f"scorecard not found: {score_path}. Please run: fmvp run {stock_code}")

    score = _read_text(score_path)

    report_date = _m1(score, r"\| 最新报告期 \| ([^|]+) \|") or "NA"
    ttm_ocf_ni = _m1(score, r"- 现金质量（TTM）：.*?(\d+\.\d+%)") or "NA"
    nwc_light = _m1(score, r"- NWC拖累阈值灯：([^\（]+)") or "NA"

    prepay_latest = _m1(score, r"- 预收强度（合同负债/收入）：最新\s+([0-9.]+%)") or "NA"
    prepay_ttm = _m1(score, r"- 预收强度（合同负债/收入）：最新\s+[0-9.]+%\｜近4期均值\s+([0-9.]+%)") or "NA"

    dio_line = _m1(score, r"- 库存天数DIO（TTM口径）：([^\n]+)") or "NA"
    sell_rate_line = _m1(score, r"- 销售费用率（TTM）：([^\n]+)") or "NA"
    admin_rate_line = _m1(score, r"- 管理费用率（TTM）：([^\n]+)") or "NA"

    cl_full = _m1(score, r"(- 合同负债（最新）：[^\n]+)") or "- 合同负债（最新）：NA"

    bridge_qoq = _extract_list_block_with_children(score, "- 现金质量拆解（QoQ", max_lines=12) or "- 现金质量拆解（QoQ）：NA"
    bridge_ttm = _extract_list_block_with_children(score, "- 现金质量拆解（TTM", max_lines=12) or "- 现金质量拆解（TTM）：NA"
    bridge = _dedup_consecutive_blocks(f"{bridge_qoq}\n{bridge_ttm}")

    nwc_table = _extract_table_block(score, "- NWC拖累趋势（滚动TTM，最近8期）：") or "_（未找到 NWC 趋势表）_"
    sig_table = _extract_table_block(score, "- 信号趋势表（最近8期）：") or "_（未找到 四信号趋势表）_"

    name = name or "（公司名待填）"
    asset_type = _asset_type_for_stock(stock_code)
    template_family = _template_family_for_asset_type(asset_type)
    updated = date.today().isoformat()

    if template_family == "utilities":
        return _render_utilities_placeholder_card(stock_code, name, report_date, updated, asset_type, template_family, score)
    if template_family == "consumer_manufacturing":
        return _render_home_appliance_min_card(stock_code, name, report_date, updated, asset_type, template_family, score)
    if template_family == "telecom":
        return _render_telecom_placeholder_card(stock_code, name, report_date, updated, asset_type, template_family)
    if template_family == "ai_infra":
        return _render_ai_infra_min_card(stock_code, name, report_date, updated, asset_type, template_family, score)

    md = f"""---
asset_type: {asset_type}
template_family: {template_family}
ticker: {stock_code}
name: {name}
data_source: AKShare+Sina
report_date: {report_date}
updated: {updated}
version: v1
---

# 资产卡｜{stock_code} {name}｜{report_date}

## 0）一句话结论（信号优先）
- **总灯**：{nwc_light}（以NWC拖累灯为核心，结合渠道/周转/费用趋势）
- **现金质量（TTM OCF/净利）**：{ttm_ocf_ni}

## 1）四个核心信号（只看这四条就够）
### 1.1 渠道（预收强度）
- 预收强度（合同负债/收入）：最新 {prepay_latest}｜近4期均值 {prepay_ttm}
{cl_full}

### 1.2 现金（现金质量 + 拆解）
- 现金质量（TTM OCF/净利）：{ttm_ocf_ni}
{bridge}

### 1.3 库存/周转（DIO）
- 库存天数DIO（TTM口径）：{dio_line}

### 1.4 价盘/费用（费用率趋势）
- 销售费用率（TTM）：{sell_rate_line}
- 管理费用率（TTM）：{admin_rate_line}

## 2）现金占用趋势（滚动TTM NWC拖累）
- **NWC拖累阈值灯**：{nwc_light}（<80亿绿；80~120亿黄；连续2期>120亿橙）

{nwc_table}

## 3）四信号趋势表（最近8期）
{sig_table}

## 4）触发器（OS规则：什么时候升级/降级）
### 4.1 观察 → 升级为橙灯（更谨慎）
满足任一条：
- NWC拖累阈值灯 = 橙灯（连续2期>120亿）
- 预收强度连续2期下台阶（例如 <5% 且继续下降）
- 销售费用率TTM 跳升 > +50bp（疑似返利/托价盘）
- DIO_TTM 连续上行累计 > +30天（周转恶化）

### 4.2 黄灯 → 解除（回到中性）
需要看到：
- 预收强度回到 8%+ 并维持
- NWC拖累回落到 <80亿（绿灯）
- DIO稳定或下行
- 销售费率不急升

## 5）当下动作（写下你要做什么）
- [ ] 每季更新：预收强度、NWC拖累灯、DIO、销售费率TTM
- [ ] 若继续走弱：补外部证据（批价/渠道库存/动销）
- [ ] 若恢复：确认是节奏/结构而非需求坍塌

## 6）备注/未解问题（保持诚实）
- 存货结构（原材料/在产品/库存商品）：当前数据源可能不含明细，需更细数据源才可拆分
"""
    return md

def save_obsidian_card(stock_code: str, name: str | None = None, out_path: Path | None = None) -> Path:
    md = append_terminal_risk_section(render_obsidian_card(stock_code, name=name))
    out = out_path or (MART_DIR / f"{stock_code}_obsidian_card.md")
    out.write_text(md, encoding="utf-8")
    return out
