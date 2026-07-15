from __future__ import annotations

import json
import re
import tempfile
from datetime import date
from pathlib import Path
from typing import Any, Optional

from .home_appliance import compute_vlow_home_appliance, load_market_cache
from .io_utils import write_md
from .obsidian_sync import sync_md_to_obsidian


MARTS_DIR = Path("data") / "marts"


def _normalize_light(s: str) -> str:
    x = str(s or "").strip().upper()
    mapping = {
        "GREEN": "绿灯",
        "YELLOW": "黄灯",
        "ORANGE": "橙灯",
        "RED": "红灯",
    }
    if x in mapping:
        return mapping[x]
    return str(s or "NA").strip() or "NA"


def _normalize_report_date(s: str) -> str:
    t = str(s or "").strip()
    if not t:
        return "NA"
    if " " in t:
        t = t.split(" ", 1)[0]
    return t


def _fmt_num(x: Optional[float], digits: int = 2) -> str:
    if x is None:
        return "NA"
    return f"{float(x):.{digits}f}"


def _fmt_pct(x: Optional[float], digits: int = 2) -> str:
    if x is None:
        return "NA"
    return f"{float(x) * 100:.{digits}f}%"


def _pick_home_appliance_scorecard_path(stock: str) -> Optional[Path]:
    t = str(stock).zfill(6)
    files = sorted(MARTS_DIR.glob(f"{t}_*_scorecard.md"))
    files = [p for p in files if "_utilities_" not in p.name]
    if not files:
        legacy = MARTS_DIR / f"{t}_scorecard.md"
        return legacy if legacy.exists() else None

    def _rank(p: Path) -> tuple[int, int, str]:
        has_cn = 1 if re.search(r"[\u4e00-\u9fff]", p.name) else 0
        return (has_cn, -len(p.name), p.name)

    return sorted(files, key=_rank, reverse=True)[0]


def _extract_fields_from_scorecard(text: str) -> tuple[str, str, str]:
    report_date = "NA"
    total_light = "NA"
    conclusion = "NA"

    m_date = re.search(r"最新报告期：\s*([^\n]+)", text)
    if m_date:
        report_date = _normalize_report_date(m_date.group(1).strip())

    m_light = re.search(r"\*\*总灯\*\*：\s*([^\s（\n]+)", text)
    if not m_light:
        m_light = re.search(r"总灯：\s*([^\s（\n]+)", text)
    if m_light:
        total_light = m_light.group(1).strip()

    m_con = re.search(r"一句话结论[:：]\s*([^\n]+)", text)
    if m_con:
        conclusion = m_con.group(1).strip()

    if conclusion == "NA":
        m_sec = re.search(r"##\s*结论（先看信号）([\s\S]*?)(\n##\s|\Z)", text)
        if m_sec:
            body = m_sec.group(1)
            for line in body.splitlines():
                ln = line.strip()
                if not ln.startswith("-"):
                    continue
                if "总灯" in ln or "最新报告期" in ln or "行情" in ln:
                    continue
                if "：" in ln:
                    ln = ln.split("：", 1)[1].strip()
                ln = ln.lstrip("- ").strip()
                if ln:
                    conclusion = ln
                    break

    if conclusion == "NA":
        m_con2 = re.search(r"-\s*\*\*一句话\*\*[:：]\s*([^\n]+)", text)
        if m_con2:
            conclusion = m_con2.group(1).strip()

    if conclusion == "NA":
        lines = text.splitlines()[:40]
        for line in lines:
            ln = line.strip()
            if not ln:
                continue
            if ln.startswith("#") or ln.startswith("|"):
                continue
            if ln.startswith("-"):
                cand = ln.lstrip("- ").strip()
                if cand and "总灯" not in cand and "最新报告期" not in cand and "行情" not in cand:
                    conclusion = cand
                    break

    total_light = _normalize_light(total_light)
    report_date = _normalize_report_date(report_date)
    return report_date, total_light, _clean_cell_text(_clean_conclusion_text(conclusion))


def _extract_extra_fields_from_scorecard(text: str) -> tuple[str, str, str, str, str, str, str, str]:
    p = "NA"
    pe = "NA"
    dy = "NA"
    coverage = "NA"
    runway_years = "NA"
    capex_ratio = "NA"
    fcf_ratio = "NA"
    net_cash = "NA"

    m_quote = re.search(r"行情（缓存）：\s*P=([0-9]+(?:\.[0-9]+)?)｜PE\(TTM\)=([0-9]+(?:\.[0-9]+)?)｜股息率\(TTM\)≈([0-9]+(?:\.[0-9]+)?%)", text)
    if m_quote:
        p = m_quote.group(1)
        pe = m_quote.group(2)
        dy = m_quote.group(3)

    m_cov = re.search(r"覆盖倍数\s*coverage[^\n]*：\s*([0-9]+(?:\.[0-9]+)?x|NAx|NA)", text)
    if m_cov:
        coverage = m_cov.group(1)
        if coverage == "NAx":
            coverage = "NA"

    m_run = re.search(r"Runway（还能撑几年）≈\s*([0-9]+(?:\.[0-9]+)?)\s*年", text)
    if m_run:
        runway_years = m_run.group(1)

    m_capex = re.search(r"CAPEX强度\(TTM\)=CAPEX/收入：\s*([-+]?[0-9]+(?:\.[0-9]+)?%)", text)
    if m_capex:
        capex_ratio = m_capex.group(1)

    m_fcf = re.search(r"FCF利润率\(TTM\)=FCF/收入：\s*([-+]?[0-9]+(?:\.[0-9]+)?%)", text)
    if m_fcf:
        fcf_ratio = m_fcf.group(1)

    m_cash = re.search(r"净现金（最新）：\s*([-+]?[0-9]+(?:\.[0-9]+)?亿)", text)
    if m_cash:
        net_cash = m_cash.group(1)

    return p, pe, dy, coverage, runway_years, capex_ratio, fcf_ratio, net_cash


def _clean_cn_spaces(s: str) -> str:
    if not s:
        return s
    s = (
        str(s)
        .replace("\u00A0", " ")
        .replace("\u3000", " ")
        .replace("\t", " ")
        .replace("\r", " ")
        .replace("\n", " ")
    )
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", s)
    return s


def _normalize_summary_text(s: str) -> str:
    if not s:
        return "NA"

    t = (
        str(s)
        .replace("\u00A0", " ")
        .replace("\u3000", " ")
        .replace("\t", " ")
        .replace("\r", " ")
        .replace("\n", " ")
    )
    t = re.sub(r"\s+", " ", t).strip()

    def repl(m: re.Match) -> str:
        inner = m.group(1)
        inner = _clean_cn_spaces(inner)
        return f"**{inner}**"

    t = re.sub(r"\*\*(.*?)\*\*", repl, t)
    t = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", t)
    return t or "NA"


def _clean_conclusion_text(s: str) -> str:
    return _normalize_summary_text(s)


def _clean_cell_text(s: str) -> str:
    t = str(s or "NA")
    t = t.replace("\u00A0", " ").replace("\u3000", " ")
    t = re.sub(r"\s+", " ", t).strip()
    t = re.sub(r"且\s*/\s*或", "且/或", t)
    t = re.sub(r"([\"“‘])\s+(?=[\u4e00-\u9fff])", r"\1", t)
    t = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", t)
    return t or "NA"


def _clean_cn_spaces_text(s: str) -> str:
    if s is None:
        return ""
    t = (
        str(s)
        .replace("\u00A0", " ")
        .replace("\u3000", " ")
        .replace("\t", " ")
        .replace("\r", " ")
        .replace("\n", " ")
    )
    t = re.sub(r"\s+", " ", t).strip()

    def repl(m: re.Match) -> str:
        inner = m.group(1)
        inner = re.sub(r"\s+", " ", inner).strip()
        inner = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", inner)
        return f"**{inner}**"

    t = re.sub(r"\*\*(.*?)\*\*", repl, t)
    t = re.sub(r"([\"“‘])\s+(?=[\u4e00-\u9fff])", r"\1", t)
    t = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", t)
    return t


def _final_normalize_markdown_tables(md: str) -> str:
    out: list[str] = []
    for line in md.splitlines():
        if line.startswith("|"):
            out.append(_clean_cn_spaces_text(line))
        else:
            out.append(line)
    return "\n".join(out)


def _load_market_snapshot(stock: str) -> tuple[Optional[float], Optional[float], Optional[float]]:
    p = MARTS_DIR / f"{stock}_market_snapshot.json"
    if not p.exists():
        return None, None, None
    try:
        obj = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None, None, None
    price = obj.get("price")
    pe = obj.get("pe_ttm")
    dy = obj.get("dividend_yield_ttm")
    try:
        price_f = float(price) if price is not None else None
    except Exception:
        price_f = None
    try:
        pe_f = float(pe) if pe is not None else None
    except Exception:
        pe_f = None
    try:
        dy_f = float(dy) if dy is not None else None
        if dy_f is not None and dy_f > 1:
            dy_f = dy_f / 100.0
    except Exception:
        dy_f = None
    return price_f, pe_f, dy_f


def _load_operating_quality(stock: str) -> tuple[str, str, str, str]:
    p = MARTS_DIR / f"{stock}_metrics.parquet"
    if not p.exists():
        return "NA", "NA", "NA", "NA"
    try:
        import pandas as pd

        df = pd.read_parquet(p)
        if df.empty:
            return "NA", "NA", "NA", "NA"
        latest = df.sort_values("date").iloc[-1]
    except Exception:
        return "NA", "NA", "NA", "NA"

    def _num(v: Any) -> Optional[float]:
        try:
            if v is None:
                return None
            x = float(v)
            if x != x:
                return None
            return x
        except Exception:
            return None

    gross_margin = _fmt_pct(_num(latest.get("gross_margin")), 1)
    net_margin = _fmt_pct(_num(latest.get("net_margin")), 1)

    ocf_to_ni = _num(latest.get("ocf_to_ni_ttm"))
    if ocf_to_ni is None:
        ocf_to_ni = _num(latest.get("ocf_to_ni"))
    ocf_to_ni_text = "NA" if ocf_to_ni is None else f"{ocf_to_ni:.2f}x"

    inventory = _num(latest.get("inventory"))
    revenue = _num(latest.get("revenue"))
    inventory_to_revenue = _fmt_pct(_safe_div(inventory, revenue), 1)

    return gross_margin, net_margin, ocf_to_ni_text, inventory_to_revenue


def _safe_div(a: Optional[float], b: Optional[float]) -> Optional[float]:
    try:
        if a is None or b is None or float(b) == 0:
            return None
        return float(a) / float(b)
    except Exception:
        return None


def _load_vlow_fields(stock: str) -> tuple[str, str]:
    p = MARTS_DIR / f"{stock}_metrics.parquet"
    if not p.exists():
        return "NA", "NA"
    try:
        import pandas as pd

        m = pd.read_parquet(p).sort_values("date").copy()
        mkt = load_market_cache(stock)
        if m.empty or mkt is None:
            return "NA", "NA"
        vlow = compute_vlow_home_appliance(m, mkt, y_req=0.07)
        v_low = getattr(vlow, "v_low_high", None)
        if v_low is None:
            return "NA", "NA"
        dist = _safe_div(float(mkt.price), float(v_low))
        dist_text = "NA" if dist is None else f"{(dist - 1.0) * 100:.1f}%"
        return f"{float(v_low):.1f}", dist_text
    except Exception:
        return "NA", "NA"


def _parse_pct_text(s: str) -> Optional[float]:
    try:
        t = str(s or "").strip().replace("%", "")
        if not t or t == "NA":
            return None
        return float(t)
    except Exception:
        return None


def _parse_x_text(s: str) -> Optional[float]:
    try:
        t = str(s or "").strip().replace("x", "")
        if not t or t == "NA":
            return None
        return float(t)
    except Exception:
        return None


def _parse_num_text(s: str) -> Optional[float]:
    try:
        t = str(s or "").strip()
        if not t or t == "NA":
            return None
        return float(t)
    except Exception:
        return None


def _build_observation_tag(
    total_light: str,
    pe_text: str,
    dy_text: str,
    coverage_text: str,
    runway_text: str,
    gross_margin_text: str,
    net_margin_text: str,
    ocf_to_ni_text: str,
) -> str:
    pe = _parse_num_text(pe_text)
    dy = _parse_pct_text(dy_text)
    coverage = _parse_x_text(coverage_text)
    runway = _parse_num_text(runway_text)
    gross_margin = _parse_pct_text(gross_margin_text)
    net_margin = _parse_pct_text(net_margin_text)
    ocf_to_ni = _parse_x_text(ocf_to_ni_text)

    if total_light == "红灯" or (runway is not None and runway < 1.0) or (coverage is not None and coverage < 1.2):
        return "谨慎观察型"

    if (
        dy is not None and dy >= 5.0 and
        pe is not None and pe <= 12.0 and
        coverage is not None and coverage >= 1.5 and
        runway is not None and runway >= 1.5
    ):
        return "高股息型"

    if (
        total_light != "红灯" and
        gross_margin is not None and gross_margin >= 20.0 and
        net_margin is not None and net_margin >= 8.0 and
        ocf_to_ni is not None and ocf_to_ni >= 1.0 and
        runway is not None and runway >= 1.2
    ):
        return "均衡龙头型"

    return "谨慎观察型"


def _build_action_hint(
    total_light: str,
    observation_tag: str,
    distance_to_zone_text: str,
    runway_text: str,
    coverage_text: str,
) -> str:
    distance = _parse_pct_text(distance_to_zone_text)
    runway = _parse_num_text(runway_text)
    coverage = _parse_x_text(coverage_text)

    if total_light == "红灯" or (runway is not None and runway < 1.0) or (coverage is not None and coverage < 1.2):
        return "便宜但谨慎"

    if distance is not None and distance <= 2.0:
        return "进入击球区"

    if distance is not None and distance <= 8.0:
        return "接近击球区"

    return "继续等待"


def build_home_appliance_summary_md(stocks: list[str]) -> str:
    lines: list[str] = []
    lines.append("# 家电行业入口卡（Home Appliance Summary）")
    lines.append("")
    lines.append(f"- 更新时间：{date.today()}")
    lines.append("")
    lines.append("| stock | 总灯 | 观察标签 | 动作建议 | 报告期 | P | V_low | 距击球区% | PE | 股息率 | 毛利率 | 净利率 | OCF/净利 | 存货/收入 | coverage | Runway(年) | CAPEX/收入 | FCF/收入 | 净现金 | 一句话结论 |")
    lines.append("|---|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|")

    for stock in stocks:
        t = str(stock).zfill(6)
        sc = _pick_home_appliance_scorecard_path(t)
        text = sc.read_text(encoding="utf-8") if sc and sc.exists() else ""
        report_date, total_light, conclusion = _extract_fields_from_scorecard(text)
        p_txt, pe_txt, dy_txt, coverage, runway_years, capex_ratio, fcf_ratio, net_cash = _extract_extra_fields_from_scorecard(text)
        cleaned_conclusion = _clean_cell_text(_normalize_summary_text(str(conclusion) if conclusion is not None else "NA"))

        p, pe, dy = _load_market_snapshot(t)
        v_low_text, distance_to_zone = _load_vlow_fields(t)
        gross_margin, net_margin, ocf_to_ni_text, inventory_to_revenue = _load_operating_quality(t)
        p_show = _clean_cell_text(p_txt if p_txt != "NA" else _fmt_num(p, 2))
        v_low_text = _clean_cell_text(v_low_text)
        distance_to_zone = _clean_cell_text(distance_to_zone)
        pe_show = _clean_cell_text(pe_txt if pe_txt != "NA" else _fmt_num(pe, 2))
        dy_show = _clean_cell_text(dy_txt if dy_txt != "NA" else _fmt_pct(dy, 2))
        gross_margin = _clean_cell_text(gross_margin)
        net_margin = _clean_cell_text(net_margin)
        ocf_to_ni_text = _clean_cell_text(ocf_to_ni_text)
        inventory_to_revenue = _clean_cell_text(inventory_to_revenue)
        observation_tag = _clean_cell_text(
            _build_observation_tag(
                total_light=total_light,
                pe_text=pe_show,
                dy_text=dy_show,
                coverage_text=coverage,
                runway_text=runway_years,
                gross_margin_text=gross_margin,
                net_margin_text=net_margin,
                ocf_to_ni_text=ocf_to_ni_text,
            )
        )
        action_hint = _clean_cell_text(
            _build_action_hint(
                total_light=total_light,
                observation_tag=observation_tag,
                distance_to_zone_text=distance_to_zone,
                runway_text=runway_years,
                coverage_text=coverage,
            )
        )
        coverage = _clean_cell_text(coverage)
        runway_years = _clean_cell_text(runway_years)
        capex_ratio = _clean_cell_text(capex_ratio)
        fcf_ratio = _clean_cell_text(fcf_ratio)
        net_cash = _clean_cell_text(net_cash)
        lines.append(
            "| " + " | ".join([
                _clean_cell_text(t),
                _clean_cell_text(total_light),
                _clean_cell_text(observation_tag),
                _clean_cell_text(action_hint),
                _clean_cell_text(report_date),
                _clean_cell_text(p_show),
                _clean_cell_text(v_low_text),
                _clean_cell_text(distance_to_zone),
                _clean_cell_text(pe_show),
                _clean_cell_text(dy_show),
                _clean_cell_text(gross_margin),
                _clean_cell_text(net_margin),
                _clean_cell_text(ocf_to_ni_text),
                _clean_cell_text(inventory_to_revenue),
                _clean_cell_text(coverage),
                _clean_cell_text(runway_years),
                _clean_cell_text(capex_ratio),
                _clean_cell_text(fcf_ratio),
                _clean_cell_text(net_cash),
                _clean_cell_text(cleaned_conclusion),
            ]) + " |"
        )

    lines.append("")
    md = "\n".join(lines)
    md = _final_normalize_markdown_tables(md)
    md = md.replace("“ 可算账", "“可算账")
    md = md.replace("净现金 垫子", "净现金垫子")
    return md


def _build_obsidian_entry_md(md: str) -> str:
    header = [
        "---",
        "type: industry_entry",
        "industry: home_appliance",
        f"updated: {date.today()}",
        "source: fundamentals_mvp/data/marts/home_appliance_summary.md",
        "---",
        "",
    ]
    return "\n".join(header) + md


def run_home_appliance_summary(
    stocks: list[str],
    obsidian_root: Optional[str] = None,
    obsidian_relpath: str = "行业/家电/00_行业入口_家电.md",
) -> tuple[Path, Optional[Path]]:
    marts = Path("data") / "marts"
    md = build_home_appliance_summary_md(stocks)
    out_path = marts / "home_appliance_summary.md"
    write_md(out_path, md, postprocess=False)

    wrapped_md = _build_obsidian_entry_md(md)
    vault_out: Optional[Path] = None
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".md", delete=False) as tf:
        tf.write(wrapped_md)
        temp_path = Path(tf.name)
    try:
        vault_out = sync_md_to_obsidian(temp_path, rel_dst=obsidian_relpath, obsidian_root=obsidian_root)
    except Exception:
        vault_out = None
    finally:
        try:
            temp_path.unlink(missing_ok=True)
        except Exception:
            pass
    return out_path, vault_out
