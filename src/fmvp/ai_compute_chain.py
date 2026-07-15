from __future__ import annotations

import re
import tempfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Optional, Sequence

from .obsidian_sync import sync_md_to_obsidian
from .semiconductor import build_semiconductor_snapshot, _fmt_num, _fmt_pct, _load_spot_quote_map


MARTS_DIR = Path("data") / "marts"
LOCAL_OBSIDIAN_REL = Path("行业") / "AI算力链" / "00_行业入口_AI算力链.md"

COMPANY_NAME_MAP = {
    "000977": "浪潮信息",
    "300308": "中际旭创",
    "300394": "天孚通信",
    "300383": "光环新网",
}

PROFILE_MAP = {
    "000977": {
        "observation_tag": "平台型",
        "tag_reason": "更像算力基础设施整机平台，PS不高但毛利率偏低、现金转换要盯，所以更适合当营收驱动型平台观察标的。",
        "observation_priority": "B",
        "action_hint": "持续观察",
        "risk_tip": "风险在于订单兑现、毛利率和现金转换一起承压时，收入增长未必能转成利润质量。",
        "conclusion": "更适合作为平台型对照观察标的，先盯订单质量、利润率和现金流，再决定要不要升级研究。",
    },
    "300308": {
        "observation_tag": "订单弹性型",
        "tag_reason": "更像高景气订单弹性环节，高PS叠加高毛利说明市场在给产品力和景气溢价，但预期也容易过满。",
        "observation_priority": "A",
        "action_hint": "进入观察区",
        "risk_tip": "风险在于高预期下景气一旦波动，订单兑现和估值回撤都会放大股价波动。",
        "conclusion": "更适合作为优先研究的高弹性核心标的，但只能边跟踪边验证，不能把高景气直接当确定性。",
    },
    "300394": {
        "observation_tag": "卖铲子型",
        "tag_reason": "更像有产品力的上游卖铲子环节，高毛利叠加不低研发投入说明竞争位置不错，但估值已经把不少乐观预期打进去了。",
        "observation_priority": "A",
        "action_hint": "进入观察区",
        "risk_tip": "风险在于高估值阶段只要景气兑现或业绩增速略低于预期，估值压缩就会来得很快。",
        "conclusion": "更适合作为优先升级研究的卖铲子标的，先看景气和盈利兑现，再考虑提高关注级别。",
    },
    "300383": {
        "observation_tag": "重资产承载型",
        "tag_reason": "更像IDC和机柜承载平台，毛利率不高且资本开支更重，所以本质上是看资本效率的承载资产而不是高弹性产品公司。",
        "observation_priority": "B",
        "action_hint": "持续观察",
        "risk_tip": "风险在于CAPEX、上架率和回报周期一旦错配，AI叙事再热也很难立刻兑现到回报率。",
        "conclusion": "更适合作为承载型观察标的边看边等，研究重点放在利用率和资本效率，不宜只凭题材热度高看。",
    },
}

UPDATE_WATCH_MAP = {
    "000977": {
        "watch": [
            "订单质量有没有继续改善，别只看收入增速。",
            "毛利率和经营现金流能不能一起变好。",
            "存货/收入是不是还在高位，避免只做大收入不改善质量。",
        ],
        "upgrade": "毛利率改善、现金转换改善、订单质量更稳时，再考虑升级研究。",
        "downgrade": "如果收入涨了但毛利率、现金流和存货表现继续偏弱，就继续等甚至降级观察。",
    },
    "300308": {
        "watch": [
            "景气和订单兑现有没有继续延续。",
            "毛利率能不能守住，别让高景气只剩高预期。",
            "存货和现金转换有没有恶化，防止估值先透支基本面。",
        ],
        "upgrade": "高景气延续且毛利率、订单兑现都稳住，或估值回撤后基本面仍强时，可以升级研究。",
        "downgrade": "如果订单兑现变弱、毛利率回落，或高估值下增速兑现不够，就继续等待。",
    },
    "300394": {
        "watch": [
            "景气兑现有没有跟上当前高估值。",
            "高毛利率能不能维持，研发投入有没有继续支撑竞争位置。",
            "增速和盈利兑现是否匹配，别让乐观预期跑太快。",
        ],
        "upgrade": "高毛利维持、研发投入有效、景气兑现扎实时，或回调后基本面不坏时，可以升级研究。",
        "downgrade": "如果高估值下业绩兑现稍弱，或者毛利率和增长一起放缓，就先继续等待。",
    },
    "300383": {
        "watch": [
            "CAPEX 强度有没有继续加重。",
            "上架率和利用率能不能改善。",
            "现金流压力和回报周期有没有更清楚。",
        ],
        "upgrade": "利用率改善、资本效率改善、回报逻辑更清楚时，再考虑升级研究。",
        "downgrade": "如果 CAPEX 很重但利用率和回报跟不上，或者题材热但财务兑现弱，就继续等。",
    },
}

DEEPCARD_SUMMARY_MAP = {
    "300308": {
        "headline": [
            "它是 AI 算力链里最典型的高景气、高弹性光模块公司。",
            "它值得优先研究，因为订单、景气、估值三件事会在它身上同时放大。",
            "当前最核心的风险不是方向错了，而是高预期下只要兑现略慢，估值回撤就会很快。",
            "现在更接近“优先研究，但暂不下手”，先验证景气和兑现质量，再谈动作。",
        ],
        "money": [
            "中际旭创在 AI 算力链里卖的是高速光模块，简单理解就是帮算力集群把海量数据更快地传起来。",
            "这个环节能赚钱，是因为下游一旦上强度扩 AI 基础设施，对高速互联的需求会一起抬升。",
            "市场愿意给它高 PS 和高 PE，不是因为它便宜，而是因为大家相信高景气能继续、产品力能守住、利润还能放大。",
            "这套赚钱机制最依赖两件事：一是景气和订单真能兑现，二是毛利率别在高预期阶段先掉下来。",
        ],
        "worth": [
            "它是 AI 算力链里最典型的高景气高弹性代表，研究价值比很多跟风标的更高。",
            "毛利率还能维持在较强位置，说明它不是纯粹靠价格战换收入。",
            "当前 PS 和 PE 都不低，意味着市场预期高，分歧和波动也会更集中。",
            "这种标的很适合拿来练“高预期公司怎么跟踪、怎么证伪”。",
            "就算最后不买，先研究它也能帮助理解 AI 算力链的景气温度。",
        ],
        "signals": [
            {
                "title": "订单兑现 / 景气延续",
                "watch": "下游需求和订单兑现有没有继续延续。",
                "why": "这是高景气逻辑能不能站住的第一层。",
                "up": "高增速不是一次性脉冲，而是还能继续跟踪。",
                "down": "市场会立刻从追景气切到杀预期。",
            },
            {
                "title": "毛利率是否守住",
                "watch": "高毛利率能不能维持，不要只看收入。",
                "why": "高估值公司最怕收入还在涨，但利润质量先松。",
                "up": "产品力和议价能力还在，逻辑更稳。",
                "down": "高景气可能没有想象中那么值钱。",
            },
            {
                "title": "存货和现金转换",
                "watch": "存货/收入有没有继续抬升，OCF/净利有没有恶化。",
                "why": "这能区分是真兑现，还是把压力往后推。",
                "up": "订单质量和兑现质量一起改善。",
                "down": "高增长里可能藏着经营质量问题。",
            },
            {
                "title": "高估值下业绩增速能否匹配预期",
                "watch": "业绩增速和市场当前高估值能不能继续匹配。",
                "why": "高 PS / 高 PE 标的最怕不是差，而是不够好。",
                "up": "高估值仍有被解释的空间。",
                "down": "估值压缩会比普通公司更快更疼。",
            },
        ],
        "falsify": [
            "如果高景气没有继续转成稳定兑现，那它最核心的高弹性逻辑就要重估。",
            "如果毛利率明显回落，说明产品力或竞争位置没有市场想得那么稳。",
            "如果高估值还在，但增速、现金质量和兑现节奏一起走弱，就要重新评估赔率。",
        ],
        "action": "当前更偏向“优先研究，但暂不下手”。理由是它值得排在前面研究，因为景气、订单、估值三者联动最明显；但也正因为预期太高，必须先验证兑现质量，不能把高景气直接当买点。",
        "next": [
            "先看订单和景气有没有继续兑现，而不是只看市场情绪。",
            "再看毛利率和现金转换有没有一起守住，确认高增长不是虚胖。",
            "最后看高估值和业绩增速是否仍然匹配，避免只剩高预期。",
        ],
    },
    "300394": {
        "headline": [
            "它是 AI 算力链里很典型的上游卖铲子公司，靠高毛利和产品力预期吃估值。",
            "它值得优先研究，因为高毛利、研发投入和高估值三件事放在一起，很适合拿来判断真壁垒还是高预期。",
            "当前最核心的风险是估值已经很贵，只要景气兑现或盈利节奏略慢，压估值会非常快。",
            "现在更接近“优先研究，但暂不下手”，先验证高毛利和兑现能力，再决定要不要更进一步。",
        ],
        "money": [
            "天孚通信在 AI 算力链里更像卖铲子，卖的是上游关键器件和配套能力，谁要扩高速互联，往往都绕不开这类环节。",
            "这个环节能赚钱，是因为它不只是拼量，更在拼稳定性、良率和交付能力，上游做得越稳，越容易拿到更高毛利。",
            "市场愿意给它很高的 PS 和 PE，是因为大家相信它不只是吃景气，还可能有一定产品力和竞争位置。",
            "这套赚钱机制最依赖三件事：景气继续兑现、高毛利率别掉、研发投入还能继续转成竞争优势。",
        ],
        "worth": [
            "卖铲子型环节研究价值高，因为它更容易看出行业景气到底有没有真的往上游传导。",
            "当前毛利率很强，说明它不是普通拼价格的环节，而是有一定产品力支撑。",
            "研发费用率不算低，至少说明公司还在持续投入，不是纯吃存量红利。",
            "PS 和 PE 都很高，意味着市场预期已经很足，容错率反而更低。",
            "这类公司特别适合拿来研究“高毛利高估值标的怎么跟踪、怎么证伪”。",
        ],
        "signals": [
            {
                "title": "景气兑现能否跟上高估值",
                "watch": "行业景气和公司业绩兑现有没有继续跟上当前高估值。",
                "why": "高估值最怕的不是变差，而是没有继续好到足够支撑估值。",
                "up": "说明高预期不是空转，估值还有继续被解释的空间。",
                "down": "说明市场提前透支太多，压估值会来得很快。",
            },
            {
                "title": "高毛利率能否维持",
                "watch": "毛利率能不能继续维持在高位。",
                "why": "高毛利是这家公司最核心的好信号之一，也是卖铲子逻辑能否成立的关键。",
                "up": "说明产品力和议价能力还在，竞争位置没有明显松动。",
                "down": "说明市场原本相信的产品力溢价可能被高估。",
            },
            {
                "title": "研发投入是否继续支撑竞争位置",
                "watch": "研发费用率和研发投入方向有没有继续支撑产品力。",
                "why": "上游高毛利公司如果不持续投入，很容易从壁垒故事变成景气跟随。",
                "up": "说明它还有可能继续维持较好的竞争位置。",
                "down": "说明高毛利未必可持续，壁垒也可能没想象中深。",
            },
            {
                "title": "增速和现金质量能否一起兑现",
                "watch": "收入增速、盈利兑现、存货和 OCF/净利有没有一起走稳。",
                "why": "高估值公司不能只看利润表，必须看兑现质量。",
                "up": "说明高增长不是账面繁荣，而是经营质量也能跟上。",
                "down": "说明高预期下可能藏着兑现和现金质量问题。",
            },
        ],
        "falsify": [
            "如果高毛利率维持不住，就要重估它到底是不是有足够产品力的卖铲子环节。",
            "如果高估值下兑现明显弱于预期，就说明当前赔率和安全边际都不够。",
            "如果研发投入没有继续转成竞争位置，或者景气放缓但预期没降下来，就要重新评估这张卡的核心逻辑。",
        ],
        "action": "当前更偏向“优先研究，但暂不下手”。因为它值得放在前排研究：高毛利、高研发、高估值三者结合，研究价值很强；但也正因为预期太满，必须先确认景气、高毛利和兑现节奏能一起走稳。",
        "next": [
            "先看高毛利率有没有守住，别让最核心的好信号先松。",
            "再看景气和业绩兑现有没有继续跟上当前高估值。",
            "最后看存货和现金转换有没有变差，确认高增长不是只停在利润表。",
        ],
    }
}


@dataclass
class AIComputeChainRow:
    stock: str
    name: str
    total_light: str = "-"
    observation_tag: str = "-"
    tag_reason: str = "-"
    observation_priority: str = "-"
    action_hint: str = "-"
    report_period: str = "-"
    price: str = "-"
    pe: str = "-"
    ps: str = "-"
    gross_margin: str = "-"
    rd_ratio: str = "-"
    inventory_to_revenue: str = "-"
    ocf_to_net_profit: str = "-"
    capex_to_revenue: str = "-"
    risk_tip: str = "-"
    conclusion: str = "-"


def _dash(value: str) -> str:
    text = str(value or "").strip()
    return "-" if text in {"", "NA", "None"} else text


def _clean_copy_text(value: str) -> str:
    text = str(value or "").replace("\u00a0", " ").replace("\u3000", " ").strip()
    text = re.sub(r"\s+", " ", text)
    text = re.sub(r"([\u4e00-\u9fff])\s+([\u4e00-\u9fff])", r"\1\2", text)
    text = re.sub(r"([，。！？；：])\s+", r"\1", text)
    return text


def _build_table_row(cells: Sequence[object]) -> str:
    rendered_cells: list[str] = []
    for cell in cells:
        text = str(cell or "-").strip()
        if text in {"", "NA", "None"}:
            text = "-"
        rendered_cells.append(text.replace("|", "\\|"))
    return "| " + " | ".join(rendered_cells) + " |"


def _write_raw_md(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


def _debug_print(debug_text: bool, label: str, value: object) -> None:
    if debug_text:
        print(f"[DEBUG {label}] {value!r}")


def _debug_compare_lines(debug_text: bool, ticker: str, prewrite_line: str, file_line: str) -> None:
    if not debug_text:
        return
    is_equal = prewrite_line == file_line
    print(f"[DEBUG equal {ticker}] {is_equal}")
    if is_equal:
        return

    diff_index = None
    limit = min(len(prewrite_line), len(file_line))
    for idx in range(limit):
        if prewrite_line[idx] != file_line[idx]:
            diff_index = idx
            break
    if diff_index is None:
        diff_index = limit

    start = max(0, diff_index - 12)
    end = diff_index + 12
    pre_char = ord(prewrite_line[diff_index]) if diff_index < len(prewrite_line) else None
    file_char = ord(file_line[diff_index]) if diff_index < len(file_line) else None

    print(f"[DEBUG diff {ticker} index] {diff_index}")
    print(f"[DEBUG diff {ticker} prewrite window] {prewrite_line[start:end]!r}")
    print(f"[DEBUG diff {ticker} file window] {file_line[start:end]!r}")
    print(f"[DEBUG diff {ticker} prewrite ord] {pre_char!r}")
    print(f"[DEBUG diff {ticker} file ord] {file_char!r}")
    print(f"[DEBUG diff {ticker} lens] prewrite={len(prewrite_line)} file={len(file_line)}")


def _build_update_watch_lines(row: AIComputeChainRow) -> list[str]:
    cfg = UPDATE_WATCH_MAP.get(row.stock)
    if cfg is None:
        return []
    lines = [f"### {row.stock} {row.name}", "- 先看："]
    for item in cfg["watch"]:
        lines.append(f"  - {item}")
    lines.append(f"- 升级研究触发：{cfg['upgrade']}")
    lines.append(f"- 降级/继续等待信号：{cfg['downgrade']}")
    lines.append("")
    return lines


def _priority_to_light(priority: str) -> str:
    if priority == "A":
        return "黄灯"
    if priority == "B":
        return "橙灯"
    return "红灯"


def _needs_enhanced_fields(row: AIComputeChainRow) -> bool:
    return any(
        value == "-"
        for value in [
            row.report_period,
            row.ps,
            row.gross_margin,
            row.rd_ratio,
        ]
    )


def build_ai_compute_chain_row(
    stock: str,
    spot_quote_map: Optional[dict[str, float]] = None,
    debug_text: bool = False,
) -> AIComputeChainRow:
    ticker = str(stock).zfill(6)
    profile = PROFILE_MAP.get(
        ticker,
        {
            "observation_tag": "观察型",
            "tag_reason": "先按 AI 算力链观察名单处理，后续再细分具体环节。",
            "observation_priority": "C",
            "action_hint": "边缘跟踪",
            "risk_tip": "风险在于环节定位还不够清楚，先别把主题热度直接当成兑现能力。",
            "conclusion": "更适合作为待分类观察标的，先把业务定位和兑现节奏盯清楚。",
        },
    )
    row = AIComputeChainRow(stock=ticker, name=COMPANY_NAME_MAP.get(ticker, ticker))
    snap = build_semiconductor_snapshot(ticker, allow_fetch=False, spot_quote_map=spot_quote_map)

    _debug_print(debug_text, f"raw {ticker} tag_reason", profile["tag_reason"])
    _debug_print(debug_text, f"raw {ticker} action_hint", profile["action_hint"])
    _debug_print(debug_text, f"raw {ticker} risk", profile["risk_tip"])
    _debug_print(debug_text, f"raw {ticker} conclusion", profile["conclusion"])

    row.total_light = _priority_to_light(profile["observation_priority"])
    row.observation_tag = _clean_copy_text(profile["observation_tag"])
    row.tag_reason = _clean_copy_text(profile["tag_reason"])
    row.observation_priority = _clean_copy_text(profile["observation_priority"])
    row.action_hint = _clean_copy_text(profile["action_hint"])
    row.report_period = _dash(snap.report_period or "-")
    row.price = _dash(_fmt_num(snap.price, 2))
    row.pe = _dash(_fmt_num(snap.pe, 2))
    row.ps = _dash(_fmt_num(snap.ps, 2))
    row.gross_margin = _dash(_fmt_pct(snap.gross_margin, 1))
    row.rd_ratio = _dash(_fmt_pct(snap.rd_ratio, 1))
    row.inventory_to_revenue = _dash(_fmt_pct(snap.inventory_ratio, 1))
    row.ocf_to_net_profit = "-" if snap.ocf_to_net_profit is None else f"{snap.ocf_to_net_profit:.2f}x"
    row.capex_to_revenue = _dash(_fmt_pct(snap.capex_to_revenue, 1))
    row.risk_tip = _clean_copy_text(profile["risk_tip"])
    row.conclusion = _clean_copy_text(profile["conclusion"])

    if _needs_enhanced_fields(row):
        try:
            fetched_snap = build_semiconductor_snapshot(ticker, allow_fetch=True, spot_quote_map=spot_quote_map)
            row.report_period = _dash(fetched_snap.report_period or row.report_period)
            row.ps = _dash(_fmt_num(fetched_snap.ps, 2)) if row.ps == "-" else row.ps
            row.gross_margin = _dash(_fmt_pct(fetched_snap.gross_margin, 1)) if row.gross_margin == "-" else row.gross_margin
            row.rd_ratio = _dash(_fmt_pct(fetched_snap.rd_ratio, 1)) if row.rd_ratio == "-" else row.rd_ratio
        except Exception:
            pass

    return row


def build_ai_compute_chain_summary_md(stocks: list[str], debug_text: bool = False) -> str:
    spot_quote_map = _load_spot_quote_map(stocks)
    rows = [
        build_ai_compute_chain_row(stock, spot_quote_map=spot_quote_map, debug_text=debug_text)
        for stock in stocks
    ]

    lines: list[str] = []
    lines.append("# AI 算力链行业入口卡 v0")
    lines.append("")
    lines.append(f"- 更新时间：{date.today()}")
    lines.append("")
    lines.append("## 怎么用（大白话）")
    lines.append("")
    lines.append(_clean_copy_text("- 这不是精确估值卡，而是一张研究排队卡 / 风险管理版观察卡。"))
    lines.append(_clean_copy_text("- 先看谁值得优先跟踪，再决定要不要升级到单卡或深卡。"))
    lines.append(_clean_copy_text("- 就算看起来便宜，也先别急着下结论，要先看景气、订单和现金转换。"))
    lines.append(_clean_copy_text("- 这次 v0 先把入口跑通，优先保证能稳定输出和能持续复盘。"))
    lines.append("")
    lines.append("## 先看结论")
    lines.append("")
    lines.append(_clean_copy_text("- AI 算力链是典型 B 类行业，景气、资本开支、订单节奏、技术迭代都会强烈影响波动。"))
    lines.append(_clean_copy_text("- 入口卡核心不是给精确内在价值，而是先做分类、排序、观察优先级和动作建议。"))
    lines.append(_clean_copy_text("- 光模块、服务器、IDC 属于不同风险暴露，不能只因为都沾算力就混在一起看。"))
    lines.append(_clean_copy_text("- 便宜不等于安全，增长也不等于兑现，关键还是看订单质量、利润率和现金转换。"))
    lines.append(_clean_copy_text("- 先盯值得排在前面的公司，再决定谁值得升级到单卡或深卡。"))
    lines.append("")
    lines.append("## 详细对比")
    lines.append("")
    lines.append("| stock | 总灯 | 观察标签 | 标签理由 | 观察优先级 | 动作建议 | 报告期 | P | PE | PS | 毛利率 | 研发费用率 | 存货/收入 | OCF/净利 | CAPEX/收入 | 一句话风险提示 | 一句话结论 |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    for row in rows:
        row_cells = [
            row.stock,
            row.total_light,
            row.observation_tag,
            row.tag_reason,
            row.observation_priority,
            row.action_hint,
            row.report_period,
            row.price,
            row.pe,
            row.ps,
            row.gross_margin,
            row.rd_ratio,
            row.inventory_to_revenue,
            row.ocf_to_net_profit,
            row.capex_to_revenue,
            row.risk_tip,
            row.conclusion,
        ]
        _debug_print(debug_text, f"row cells {row.stock}", row_cells)
        row_markdown = _build_table_row(row_cells)
        _debug_print(debug_text, f"row markdown {row.stock}", row_markdown)
        lines.append(row_markdown)

    lines.append("")
    lines.append("## 下一次更新看什么")
    lines.append("")
    for row in rows:
        lines.extend(_build_update_watch_lines(row))

    return "\n".join(lines).strip() + "\n"


def _build_obsidian_entry_md(md: str) -> str:
    header = [
        "---",
        "type: industry_entry",
        "industry: ai_compute_chain",
        f"updated: {date.today()}",
        "source: fundamentals_mvp/data/marts/ai_compute_chain_summary.md",
        "---",
        "",
    ]
    return "\n".join(header) + md


def _build_obsidian_deepcard_md(md: str, stock: str) -> str:
    header = [
        "---",
        "type: industry_deepcard",
        "industry: ai_compute_chain",
        f"stock: {stock}",
        f"updated: {date.today()}",
        f"source: fundamentals_mvp/data/marts/{stock}_{COMPANY_NAME_MAP.get(stock, stock)}_ai_compute_chain_deepcard.md",
        "---",
        "",
    ]
    return "\n".join(header) + md


def _build_obsidian_compare_md(md: str) -> str:
    header = [
        "---",
        "type: industry_compare",
        "industry: ai_compute_chain",
        f"updated: {date.today()}",
        "source: fundamentals_mvp/data/marts/ai_compute_chain_compare_300308_vs_300394.md",
        "---",
        "",
    ]
    return "\n".join(header) + md


def _build_obsidian_v0_summary_md(md: str) -> str:
    header = [
        "---",
        "type: industry_summary",
        "industry: ai_compute_chain",
        f"updated: {date.today()}",
        "source: fundamentals_mvp/data/marts/ai_compute_chain_v0_summary.md",
        "---",
        "",
    ]
    return "\n".join(header) + md


def build_ai_compute_chain_deepcard_md(stock: str) -> str:
    ticker = str(stock).zfill(6)
    if ticker not in DEEPCARD_SUMMARY_MAP:
        raise ValueError("ai compute chain deepcard v0 目前只支持 300308 / 300394")

    spot_quote_map = _load_spot_quote_map([ticker])
    row = build_ai_compute_chain_row(ticker, spot_quote_map=spot_quote_map, debug_text=False)
    cfg = DEEPCARD_SUMMARY_MAP[ticker]

    lines: list[str] = []
    lines.append(f"# {ticker} {row.name}深卡 v0")
    lines.append("")
    lines.append("## 1. 先看结论")
    lines.append("")
    for item in cfg["headline"]:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("## 2. 它到底靠什么赚钱（大白话）")
    lines.append("")
    for item in cfg["money"]:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("## 3. 当前快照（只放最有用的）")
    lines.append("")
    lines.append(f"- 报告期：{row.report_period}")
    lines.append(f"- P：{row.price}")
    lines.append(f"- PE：{row.pe}")
    lines.append(f"- PS：{row.ps}")
    lines.append(f"- 毛利率：{row.gross_margin}")
    lines.append(f"- 研发费用率：{row.rd_ratio}")
    lines.append(f"- 存货/收入：{row.inventory_to_revenue}")
    lines.append(f"- OCF/净利：{row.ocf_to_net_profit}")
    lines.append(f"- CAPEX/收入：{row.capex_to_revenue}")
    lines.append("")
    lines.append("## 4. 为什么它现在值得优先研究")
    lines.append("")
    for item in cfg["worth"]:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("## 5. 现在最该盯的 4 个信号")
    lines.append("")
    for idx, signal in enumerate(cfg["signals"], start=1):
        lines.append(f"### 信号 {idx}：{signal['title']}")
        lines.append(f"- 看什么：{signal['watch']}")
        lines.append(f"- 为什么重要：{signal['why']}")
        lines.append(f"- 变好意味着什么：{signal['up']}")
        lines.append(f"- 变坏意味着什么：{signal['down']}")
        lines.append("")
    lines.append("## 6. 当前最重要的证伪点")
    lines.append("")
    for item in cfg["falsify"]:
        lines.append(f"- {item}")
    lines.append("")
    lines.append("## 7. 现在属于哪种动作")
    lines.append("")
    lines.append(f"- {cfg['action']}")
    lines.append("")
    lines.append("## 8. 下一次更新先看什么")
    lines.append("")
    for idx, item in enumerate(cfg["next"], start=1):
        lines.append(f"{idx}. {item}")
    return "\n".join(lines).strip() + "\n"


def build_ai_compute_chain_compare_md(stocks: list[str]) -> str:
    tickers = [str(stock).zfill(6) for stock in stocks]
    if tickers != ["300308", "300394"]:
        raise ValueError("ai compute chain compare v0 目前只支持 300308 vs 300394")

    spot_quote_map = _load_spot_quote_map(tickers)
    rows = {ticker: build_ai_compute_chain_row(ticker, spot_quote_map=spot_quote_map) for ticker in tickers}
    row_308 = rows["300308"]
    row_394 = rows["300394"]

    lines: list[str] = []
    lines.append("# AI 算力链双深卡对照页：300308 vs 300394")
    lines.append("")
    lines.append("## 1. 先看结论")
    lines.append("")
    lines.append("- 300308 更像高景气、高弹性的核心环节代表，研究重点是订单、景气和估值怎么一起放大。")
    lines.append("- 300394 更像高毛利、卖铲子的上游代表，研究重点是产品力、高毛利和高估值能不能一起站住。")
    lines.append("- 两者最大的不同，不是都在 AI 链里，而是一个更吃景气弹性，一个更吃产品力溢价。")
    lines.append("- 300308 更像景气弹性标的，300394 更像产品力 / 卖铲子标的。")
    lines.append("- 如果先研究“景气和估值怎么联动”，优先看 300308；如果研究“高毛利能不能撑住高估值”，再看 300394。")
    lines.append("- 目前两者都更像优先研究而不是直接下手，其中 300394 对赔率的要求还要更高一点。")
    lines.append("")
    lines.append("## 2. 一眼看懂：它们根本不是同一种公司")
    lines.append("")
    lines.append("- 300308 更像景气放大器，行业一热，订单和预期都会先放大。")
    lines.append("- 300394 更像产品力溢价放大器，市场更愿意为高毛利和上游位置给溢价。")
    lines.append("- 300308 更怕订单和景气不兑现，300394 更怕高毛利和高估值逻辑一起松。")
    lines.append("- 300308 更像“先看需求强不强”，300394 更像“先看壁垒是不是还在”。")
    lines.append("- 300308 的波动更像预期波动，300394 的波动更像估值和产品力信心波动。")
    lines.append("")
    lines.append("## 3. 当前快照对照")
    lines.append("")
    lines.append("| stock | 类型 | P | PE | PS | 毛利率 | 研发费用率 | 存货/收入 | OCF/净利 | CAPEX/收入 | 当前动作 |")
    lines.append("| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |")
    lines.append(
        f"| {row_308.stock} | 高弹性核心环节 | {row_308.price} | {row_308.pe} | {row_308.ps} | {row_308.gross_margin} | {row_308.rd_ratio} | {row_308.inventory_to_revenue} | {row_308.ocf_to_net_profit} | {row_308.capex_to_revenue} | 优先研究，但暂不下手 |"
    )
    lines.append(
        f"| {row_394.stock} | 卖铲子上游环节 | {row_394.price} | {row_394.pe} | {row_394.ps} | {row_394.gross_margin} | {row_394.rd_ratio} | {row_394.inventory_to_revenue} | {row_394.ocf_to_net_profit} | {row_394.capex_to_revenue} | 优先研究，但更等赔率 |"
    )
    lines.append("")
    lines.append("## 4. 它们各自到底靠什么赚钱")
    lines.append("")
    lines.append("### 300308 更像……")
    lines.append("- 更像景气和订单弹性驱动的核心环节，公司好不好，先看需求和兑现强不强。")
    lines.append("- 市场给它高估值，本质上是在押景气延续、订单继续兑现、利润还能放大。")
    lines.append("")
    lines.append("### 300394 更像……")
    lines.append("- 更像上游卖铲子和产品力驱动的公司，赚钱不只是靠量，更靠高毛利和稳定交付。")
    lines.append("- 市场给它高估值，本质上是在押高毛利、研发投入和竞争位置还能继续转成利润。")
    lines.append("")
    lines.append("## 5. 谁更怕什么（最关键）")
    lines.append("")
    lines.append("### 300308 最怕什么")
    lines.append("- 最怕景气和订单兑现弱于预期，高弹性会先变成高回撤。")
    lines.append("- 最怕高预期下估值先掉，基本面稍慢一步就会被放大定价。")
    lines.append("- 最怕毛利率和现金质量先松，让高增长看起来像虚胖。")
    lines.append("")
    lines.append("### 300394 最怕什么")
    lines.append("- 最怕高毛利率维持不住，卖铲子逻辑会被直接打折。")
    lines.append("- 最怕高估值下兑现弱于预期，估值压缩会更快。")
    lines.append("- 最怕研发和产品力故事讲得太满，但经营兑现没有同步跟上。")
    lines.append("")
    lines.append("## 6. 谁更值得先研究，为什么")
    lines.append("")
    lines.append("- 如果只能先深挖一个，先挖 300308，因为它更适合做“AI 景气和估值怎么联动”的第一样本。")
    lines.append("- 第二个深挖 300394，因为它能补上“高毛利卖铲子逻辑能不能撑住高估值”的另一面。")
    lines.append("- 300308 在研究顺序里更像景气温度计，300394 更像产品力和壁垒检验器。")
    lines.append("- 这两个顺序连起来，刚好能把 AI 链里最容易混淆的两种贵公司分开看。")
    lines.append("")
    lines.append("## 7. 当前谁更接近“研究”，谁更接近“等待”")
    lines.append("")
    lines.append("- 300308 更接近“优先研究”，因为它的景气和订单弹性代表性更强。")
    lines.append("- 但 300308 也不能把高景气直接当买点，还是要先验证兑现和毛利率。")
    lines.append("- 300394 同样值得优先研究，但更接近“研究中等待更好赔率”这一路。")
    lines.append("- 两者都不适合仅凭题材热度直接下手，区别只是 300394 对高估值容错更低。")
    lines.append("")
    lines.append("## 8. 下一次更新时，最该对照看什么")
    lines.append("")
    lines.append("1. 对照看 300308 的景气/订单兑现，和 300394 的高毛利/高研发逻辑，到底谁更稳。")
    lines.append("2. 对照看下一次业绩里，谁的估值更容易被解释，谁更像预期先跑太快。")
    lines.append("3. 对照看谁的现金质量和经营质量更能撑住高预期，而不是只靠题材热度。")
    return "\n".join(lines).strip() + "\n"


def build_ai_compute_chain_v0_summary_md() -> str:
    lines: list[str] = []
    lines.append("# AI 算力链模块 v0 阶段总结")
    lines.append("")
    lines.append("## 1. 这次 v0 到底做出了什么")
    lines.append("")
    lines.append("- 行业入口卡：先把 AI 算力链做成一张能分类、排序、给动作建议的研究排队卡。")
    lines.append("- 深卡：先做了 `300308 中际旭创` 和 `300394 天孚通信` 两张深卡，开始把“值得研究”拆成可执行的跟踪框架。")
    lines.append("- 对照页：补了一张 `300308 vs 300394` 横向比较页，专门解决“贵公司和贵公司根本不是一类公司”的问题。")
    lines.append("- 这些产物合起来，已经能完成从入口筛选、到重点深挖、再到横向比较的最小闭环。")
    lines.append("")
    lines.append("## 2. AI 算力链这个行业，为什么必须按 B 类行业做")
    lines.append("")
    lines.append("- AI 算力链不适合照搬 A 类行业模板，因为它更受景气、订单、资本开支和技术迭代影响，波动比稳定型行业大得多。")
    lines.append("- 这类行业很难假装做精确 DCF，因为关键变量本身就在大幅波动，精确往往只会制造错觉。")
    lines.append("- 所以更合理的做法是先做“研究排队卡 + 观察执行卡”，先判断谁值得盯、盯什么、什么时候升级研究。")
    lines.append("- 先分类、再排序、再深挖，比一上来做全行业深研更有效，因为 B 类行业最怕研究铺太开但没有抓住关键样本。")
    lines.append("")
    lines.append("## 3. 这次 v0 最有价值的三层产物分别是什么")
    lines.append("")
    lines.append("### 第一层：入口卡")
    lines.append("- 用途是先把行业拆成不同风险暴露和不同观察优先级。")
    lines.append("- 它解决了“知道这个行业热，但不知道先看谁”的问题。")
    lines.append("")
    lines.append("### 第二层：深卡")
    lines.append("- 用途是把单个重点样本拆成赚钱机制、关键信号、证伪点和研究动作。")
    lines.append("- 它解决了“知道值得研究，但不知道下次更新先看什么”的问题。")
    lines.append("")
    lines.append("### 第三层：对照页")
    lines.append("- 用途是把看起来都很贵、都很热的公司横向拆开。")
    lines.append("- 它解决了“都叫 AI 链核心标的，但根本不是同一种公司”的问题。")
    lines.append("")
    lines.append("## 4. 这次 AI 算力链 v0 沉淀出来的研究方法")
    lines.append("")
    lines.append("- 先做行业分类，不急着做结论。")
    lines.append("- 先找代表样本，不急着铺满行业。")
    lines.append("- 先做“优先研究 / 持续观察 / 边缘跟踪”排序，再决定资源往哪里放。")
    lines.append("- B 类行业要重点写触发器和证伪点，不然更新时很容易只剩情绪判断。")
    lines.append("- 高预期标的要先研究赔率和兑现，不要先问便不便宜。")
    lines.append("- 对照页很关键，因为“贵公司”和“贵公司”可能根本不是一类公司。")
    lines.append("")
    lines.append("## 5. 300308 和 300394 这两个样本，各自代表什么")
    lines.append("")
    lines.append("- `300308` 代表“景气弹性样本”，最适合研究订单、景气、估值怎么一起放大。")
    lines.append("- `300394` 代表“卖铲子 / 高毛利样本”，最适合研究产品力、高毛利和高估值怎么互相支撑。")
    lines.append("- 先做这两个，不是因为它们最完整，而是因为它们最能把 AI 链里两种最典型的贵公司拆开看。")
    lines.append("")
    lines.append("## 6. 当前这个模块还没做什么")
    lines.append("")
    lines.append("- 还没做 `000977` 和 `300383` 的深卡。")
    lines.append("- 还没把样本扩到更大范围的 AI 算力链名单。")
    lines.append("- 还没把“下一次更新看什么”做成更结构化的更新机制。")
    lines.append("- 还没做更强的自动化更新和触发器跟踪。")
    lines.append("- 还没把击球区、赔率分层和更强的量化判断接进来。")
    lines.append("")
    lines.append("## 7. 下一步最合理的推进顺序")
    lines.append("")
    lines.append("1. 先收口当前模块，确认入口卡、深卡、对照页这套模板已经稳定。")
    lines.append("2. 再决定是否补 `000977 / 300383` 深卡，把平台型和承载型样本也补齐。")
    lines.append("3. 最后再考虑把触发器做成更结构化的更新机制，或迁移到下一个 B 类行业。")
    lines.append("")
    lines.append("## 8. 这次最可复用的一句话经验")
    lines.append("")
    lines.append("- B 类行业先做排序，不先做结论。")
    lines.append("- 高预期标的先研究证伪，不先研究想象空间。")
    lines.append("- 先用两个代表样本打穿，再扩样本，比一开始铺开更有效。")
    lines.append("- 对照页的价值，常常高于再多加一张单卡。")
    lines.append("- 入口卡解决的是“先看谁”，深卡解决的是“怎么看”，对照页解决的是“为什么不是一类东西”。")
    return "\n".join(lines).strip() + "\n"


def run_ai_compute_chain_deepcard(
    stock: str,
    obsidian_root: Optional[str] = None,
    obsidian_relpath: Optional[str] = None,
) -> tuple[Path, Path, Optional[Path]]:
    ticker = str(stock).zfill(6)
    name = COMPANY_NAME_MAP.get(ticker, ticker)
    md = build_ai_compute_chain_deepcard_md(ticker)
    marts_path = MARTS_DIR / f"{ticker}_{name}_ai_compute_chain_deepcard.md"
    _write_raw_md(marts_path, md)

    relpath = obsidian_relpath or f"行业/AI算力链/{ticker}_{name}_深卡.md"
    local_path = Path(relpath)
    wrapped_md = _build_obsidian_deepcard_md(md, ticker)
    _write_raw_md(local_path, wrapped_md)

    vault_out: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".md", delete=False) as tf:
            tf.write(wrapped_md)
            temp_path = Path(tf.name)
        try:
            vault_out = sync_md_to_obsidian(temp_path, rel_dst=relpath, obsidian_root=obsidian_root)
        finally:
            temp_path.unlink(missing_ok=True)
    except Exception:
        vault_out = None

    return marts_path, local_path, vault_out


def run_ai_compute_chain_compare(
    stocks: list[str],
    obsidian_root: Optional[str] = None,
    obsidian_relpath: Optional[str] = None,
) -> tuple[Path, Path, Optional[Path]]:
    md = build_ai_compute_chain_compare_md(stocks)
    marts_path = MARTS_DIR / "ai_compute_chain_compare_300308_vs_300394.md"
    _write_raw_md(marts_path, md)

    relpath = obsidian_relpath or "行业/AI算力链/300308_vs_300394_对照页.md"
    local_path = Path(relpath)
    wrapped_md = _build_obsidian_compare_md(md)
    _write_raw_md(local_path, wrapped_md)

    vault_out: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".md", delete=False) as tf:
            tf.write(wrapped_md)
            temp_path = Path(tf.name)
        try:
            vault_out = sync_md_to_obsidian(temp_path, rel_dst=relpath, obsidian_root=obsidian_root)
        finally:
            temp_path.unlink(missing_ok=True)
    except Exception:
        vault_out = None

    return marts_path, local_path, vault_out


def run_ai_compute_chain_v0_summary(
    obsidian_root: Optional[str] = None,
    obsidian_relpath: Optional[str] = None,
) -> tuple[Path, Path, Optional[Path]]:
    md = build_ai_compute_chain_v0_summary_md()
    marts_path = MARTS_DIR / "ai_compute_chain_v0_summary.md"
    _write_raw_md(marts_path, md)

    relpath = obsidian_relpath or "行业/AI算力链/00_阶段总结_AI算力链_v0.md"
    local_path = Path(relpath)
    wrapped_md = _build_obsidian_v0_summary_md(md)
    _write_raw_md(local_path, wrapped_md)

    vault_out: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".md", delete=False) as tf:
            tf.write(wrapped_md)
            temp_path = Path(tf.name)
        try:
            vault_out = sync_md_to_obsidian(temp_path, rel_dst=relpath, obsidian_root=obsidian_root)
        finally:
            temp_path.unlink(missing_ok=True)
    except Exception:
        vault_out = None

    return marts_path, local_path, vault_out


def run_ai_compute_chain_summary(
    stocks: list[str],
    obsidian_root: Optional[str] = None,
    obsidian_relpath: str = "行业/AI算力链/00_行业入口_AI算力链.md",
    debug_text: bool = False,
) -> tuple[Path, Path, Optional[Path]]:
    md = build_ai_compute_chain_summary_md(stocks, debug_text=debug_text)
    summary_path = MARTS_DIR / "ai_compute_chain_summary.md"
    prewrite_lines_by_ticker: dict[str, str] = {}

    if debug_text:
        for line in md.splitlines():
            for stock in stocks:
                ticker = str(stock).zfill(6)
                if f"| {ticker} |" in line:
                    prewrite_lines_by_ticker[ticker] = line
                    _debug_print(debug_text, f"prewrite line {ticker}", line)
                    break

    _write_raw_md(summary_path, md)

    if debug_text:
        try:
            for line in summary_path.read_text(encoding="utf-8").splitlines():
                for stock in stocks:
                    ticker = str(stock).zfill(6)
                    if f"| {ticker} |" in line:
                        _debug_print(debug_text, f"file line {ticker}", line)
                        prewrite_line = prewrite_lines_by_ticker.get(ticker)
                        if prewrite_line is not None:
                            _debug_compare_lines(debug_text, ticker, prewrite_line, line)
                        break
        except Exception as exc:
            _debug_print(debug_text, "file read error", str(exc))

    wrapped_md = _build_obsidian_entry_md(md)
    local_entry_path = Path(obsidian_relpath)
    _write_raw_md(local_entry_path, wrapped_md)

    vault_out: Optional[Path] = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".md", delete=False) as tf:
            tf.write(wrapped_md)
            temp_path = Path(tf.name)
        try:
            vault_out = sync_md_to_obsidian(temp_path, rel_dst=obsidian_relpath, obsidian_root=obsidian_root)
        finally:
            temp_path.unlink(missing_ok=True)
    except Exception:
        vault_out = None

    return summary_path, local_entry_path, vault_out


def build_ai_compute_chain_summary(stocks: list[str], debug_text: bool = False) -> None:
    run_ai_compute_chain_summary(stocks, debug_text=debug_text)
