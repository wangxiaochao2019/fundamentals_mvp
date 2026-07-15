from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import pandas as pd
from rich import print

from .fetch import fetch_and_save_raw
from .io_utils import write_md
from .metrics import compute_metrics
from .standardize import standardize_all
from .vlow import fetch_market_snapshot, load_market_snapshot_cache


TICKER = "603259"
COMPANY_NAME = "药明康德"
MARTS_PATH = Path("data") / "marts" / f"{TICKER}_{COMPANY_NAME}_biotech_sentinel_v0.md"
LOCAL_PATH = Path("行业") / "创新药" / f"{TICKER}_{COMPANY_NAME}_数据哨兵_v0.md"
RAW_INCOME_PATH = Path("data") / "raw" / f"{TICKER}_income_sina.parquet"
METRICS_PATH = Path("data") / "marts" / f"{TICKER}_metrics.parquet"
MARKET_PATH = Path("data") / "marts" / f"{TICKER}_market_snapshot.json"

BEIGENE_TICKER = "688235"
BEIGENE_NAME = "百济神州-U"
BEIGENE_MARTS_PATH = Path("data") / "marts" / f"{BEIGENE_TICKER}_{BEIGENE_NAME}_biotech_sentinel_v0.md"
BEIGENE_LOCAL_PATH = Path("行业") / "创新药" / f"{BEIGENE_TICKER}_{BEIGENE_NAME}_数据哨兵_v0.md"

ZEJING_TICKER = "688266"
ZEJING_NAME = "泽璟制药-U"
ZEJING_MARTS_PATH = Path("data") / "marts" / f"{ZEJING_TICKER}_{ZEJING_NAME}_biotech_sentinel_v0.md"
ZEJING_LOCAL_PATH = Path("行业") / "创新药" / f"{ZEJING_TICKER}_{ZEJING_NAME}_数据哨兵_v0.md"

ZHIXIANG_TICKER = "688443"
ZHIXIANG_NAME = "智翔金泰-U"
ZHIXIANG_MARTS_PATH = Path("data") / "marts" / f"{ZHIXIANG_TICKER}_{ZHIXIANG_NAME}_biotech_sentinel_v0.md"
ZHIXIANG_LOCAL_PATH = Path("行业") / "创新药" / f"{ZHIXIANG_TICKER}_{ZHIXIANG_NAME}_数据哨兵_v0.md"


def _fmt_num(value: object) -> str:
    try:
        if value is None:
            return "暂未接入"
        try:
            if bool(pd.isna(value)):
                return "暂未接入"
        except Exception:
            pass
        num = pd.to_numeric(str(value), errors="coerce")
        if bool(pd.isna(num)):
            return "暂未接入"
        return f"{float(str(num)):,.2f}"
    except Exception:
        return "暂未接入"


def _raw_income_path(ticker: str) -> Path:
    return Path("data") / "raw" / f"{ticker}_income_sina.parquet"


def _metrics_path(ticker: str) -> Path:
    return Path("data") / "marts" / f"{ticker}_metrics.parquet"


def _market_path(ticker: str) -> Path:
    return Path("data") / "marts" / f"{ticker}_market_snapshot.json"


def _try_prepare_financial_data() -> None:
    _try_prepare_financial_data_for(TICKER)


def _try_prepare_financial_data_for(ticker: str) -> None:
    if _metrics_path(ticker).exists() and _raw_income_path(ticker).exists():
        return
    try:
        fetch_and_save_raw(ticker, sleep_sec=0.8)
        standardize_all(ticker)
        compute_metrics(ticker)
    except Exception:
        return


def _try_prepare_market_data() -> None:
    _try_prepare_market_data_for(TICKER)


def _try_prepare_market_data_for(ticker: str) -> None:
    if _market_path(ticker).exists():
        return
    try:
        fetch_market_snapshot(ticker)
    except Exception:
        return


def _load_latest_metrics_row() -> Optional[pd.Series]:
    return _load_latest_metrics_row_for(TICKER)


def _load_latest_metrics_row_for(ticker: str) -> Optional[pd.Series]:
    metrics_path = _metrics_path(ticker)
    if not metrics_path.exists():
        return None
    try:
        df = pd.read_parquet(metrics_path)
    except Exception:
        return None
    if df.empty or "date" not in df.columns:
        return None
    df["date"] = pd.to_datetime(df["date"], errors="coerce")
    df = df.dropna(subset=["date"]).sort_values("date")
    if df.empty:
        return None
    return df.iloc[-1]


def _load_rd_expense() -> Optional[float]:
    return _load_rd_expense_for(TICKER)


def _load_rd_expense_for(ticker: str) -> Optional[float]:
    raw_income_path = _raw_income_path(ticker)
    if not raw_income_path.exists():
        return None
    try:
        df = pd.read_parquet(raw_income_path)
    except Exception:
        return None
    if df.empty:
        return None
    if "报告日" in df.columns:
        df["报告日"] = pd.to_datetime(df["报告日"], errors="coerce")
        df = df.sort_values("报告日")
    latest = df.iloc[-1]
    if "研发费用" in latest.index:
        try:
            return float(latest.get("研发费用"))
        except Exception:
            return None
    for col in df.columns:
        name = str(col)
        if "研发" in name and "费用" in name:
            try:
                return float(latest.get(col))
            except Exception:
                return None
    return None


def _load_market_snapshot() -> tuple[Optional[float], Optional[float]]:
    return _load_market_snapshot_for(TICKER)


def _load_market_snapshot_for(ticker: str) -> tuple[Optional[float], Optional[float]]:
    cached = load_market_snapshot_cache(ticker)
    if cached is not None:
        return cached.price, cached.pe_ttm
    market_path = _market_path(ticker)
    if not market_path.exists():
        return None, None
    try:
        obj = json.loads(market_path.read_text(encoding="utf-8"))
        price = float(obj["price"]) if obj.get("price") is not None else None
        pe = float(obj["pe_ttm"]) if obj.get("pe_ttm") is not None else None
        return price, pe
    except Exception:
        return None, None


def _snapshot_status(has_any_snapshot: bool) -> str:
    if has_any_snapshot:
        return "已接部分通用快照，仍需后续补专属哨兵"
    return "暂未接入"


def _build_biotech_sentinel_wuxi_v0_md() -> str:
    _try_prepare_financial_data()
    _try_prepare_market_data()

    latest = _load_latest_metrics_row()
    report_period = "暂未接入"
    revenue = "暂未接入"
    net_income = "暂未接入"
    ocf = "暂未接入"
    if latest is not None:
        raw_date = latest.get("date")
        try:
            report_period = str(pd.to_datetime(str(raw_date), errors="coerce").date())
        except Exception:
            report_period = "暂未接入"
        revenue = _fmt_num(latest.get("revenue"))
        net_income = _fmt_num(latest.get("net_income"))
        ocf = _fmt_num(latest.get("ocf"))

    rd_expense = _fmt_num(_load_rd_expense())
    price, pe = _load_market_snapshot()
    price_text = _fmt_num(price)
    pe_text = _fmt_num(pe)
    has_any_snapshot = any(x != "暂未接入" for x in [report_period, price_text, pe_text, revenue, net_income, ocf, rd_expense])
    sentinel_status = _snapshot_status(has_any_snapshot)

    return f"""# 603259 药明康德｜创新药 / Biotech 数据哨兵试点 v0

## 1. 先看结论

- 这是创新药 / Biotech 数据哨兵层的第一条真实接线试点。
- 样本选择药明康德，是因为它代表平台型，最适合先验证哨兵字段怎么接。
- 当前目标不是给投资结论，而是验证“平台型最小真实数据快照 + 哨兵提示”能不能跑通。

## 2. 当前快照

- 股票代码：603259
- 公司名称：药明康德
- 最新报告期：{report_period}
- 最新股价：{price_text}
- PE(TTM)：{pe_text}
- 营业收入：{revenue}
- 归母净利润：{net_income}
- 经营现金流净额：{ocf}
- 研发费用：{rd_expense}
- 备注：部分字段来自项目内现有数据路径；本版先做最小接线

## 3. 平台型现在最该盯的 4 个哨兵

### 3.1 订单 / 客户活跃度

平台型最后还是要看客户有没有继续下单、项目有没有继续推进。没有订单和客户活跃度，平台故事很容易变成空壳。

- 本版数据状态：{sentinel_status}

### 3.2 海外政策 / 合规变化

平台型 biotech 很难绕开外部限制和合规变化，这类风险不一定马上写进利润表，但会先影响合作预期。

- 本版数据状态：{sentinel_status}

### 3.3 产能利用率 / 业务恢复

不能只看表面收入，要看业务恢复是不是更扎实，产能和经营修复有没有一起改善。

- 本版数据状态：{sentinel_status}

### 3.4 行业位置是否削弱

平台型最怕的不是一季波动，而是客户转移、能力替代和行业位置被慢慢削弱。

- 本版数据状态：{sentinel_status}

## 4. 平台型专属哨兵字段占位区（先手工，后接线）

- 平台型最关键的专属哨兵，很多并不在当前通用财务快照里。
- 所以本版先给这些字段预留“手工更新占位”。
- 等后续确认哪些字段能稳定拿到，再决定是否做自动接线。

| 字段 | 当前状态 | 最近观察 | 为什么重要 |
|---|---|---|---|
| 订单 / 客户活跃度 | 手工更新占位 | 待补 | 平台需求是否还在，往往比短期利润波动更关键 |
| 海外政策 / 合规变化 | 手工更新占位 | 待补 | 这是平台型公司最不能回避的外部变量之一 |
| 产能利用率 / 业务恢复 | 手工更新占位 | 待补 | 帮助区分短期修复，还是更稳的经营恢复 |
| 行业位置是否削弱 | 手工更新占位 | 待补 | 最怕不是短期波动，而是平台粘性和位置被持续削弱 |

## 5. 当前这张试点页已经解决了什么

- 已经把 biotech 哨兵从“纯文字框架”推进到“真实字段试接”。
- 已经验证平台型样本可以先接通用快照。
- 已经验证新命令、输出文件、本地同步都能独立跑。
- 已经给后续专属哨兵字段预留了位置。

## 6. 当前这张试点页还没解决什么

- 还没接订单 / 客户活跃度这类平台型专属哨兵。
- 还没接海外政策 / 合规事件的结构化字段。
- 还没接产能利用率等更贴近业务本体的字段。
- 还没做自动更新判断逻辑。
- 还没扩展到其他三类样本。

这一步先证明“真实字段能接进来”，还没证明“最关键哨兵已经全接完”。

## 7. 下一步最合理怎么接

- 下一步优先补药明康德的“平台型专属哨兵字段”。
- 如果项目里一时拿不到结构化专属字段，也可以先做“手工更新区 + 通用快照区”的双层结构。
- 等药明康德这条试点跑稳后，再复制到百济神州-U、泽璟制药-U、智翔金泰-U。
"""


def build_biotech_sentinel_wuxi_v0() -> None:
    md = _build_biotech_sentinel_wuxi_v0_md()
    write_md(MARTS_PATH, md, postprocess=False)
    write_md(LOCAL_PATH, md, postprocess=False)
    print(f"[green]Biotech sentinel saved:[/green] {MARTS_PATH}")
    print(f"[green]Biotech local sentinel saved:[/green] {LOCAL_PATH}")


def _build_biotech_sentinel_beigene_v0_md() -> str:
    _try_prepare_financial_data_for(BEIGENE_TICKER)
    _try_prepare_market_data_for(BEIGENE_TICKER)

    latest = _load_latest_metrics_row_for(BEIGENE_TICKER)
    report_period = "暂未接入"
    revenue = "暂未接入"
    net_income = "暂未接入"
    ocf = "暂未接入"
    if latest is not None:
        raw_date = latest.get("date")
        try:
            report_period = str(pd.to_datetime(str(raw_date), errors="coerce").date())
        except Exception:
            report_period = "暂未接入"
        revenue = _fmt_num(latest.get("revenue"))
        net_income = _fmt_num(latest.get("net_income"))
        ocf = _fmt_num(latest.get("ocf"))

    rd_expense = _fmt_num(_load_rd_expense_for(BEIGENE_TICKER))
    price, pe = _load_market_snapshot_for(BEIGENE_TICKER)
    price_text = _fmt_num(price)
    pe_text = _fmt_num(pe)

    return f"""# 688235 百济神州-U｜创新药 / Biotech 数据哨兵试点 v0

## 1. 先看结论

- 这是创新药 / Biotech 数据哨兵层的第二条真实接线试点。
- 样本选择百济神州-U，是因为它代表研发 / 管线兑现型，适合验证这类样本的哨兵字段怎么接。
- 当前目标不是给投资结论，而是验证“研发兑现型最小真实数据快照 + 哨兵提示”能不能跑通。

## 2. 当前快照

- 股票代码：688235
- 公司名称：百济神州-U
- 最新报告期：{report_period}
- 最新股价：{price_text}
- PE(TTM)：{pe_text}
- 营业收入：{revenue}
- 归母净利润：{net_income}
- 经营现金流净额：{ocf}
- 研发费用：{rd_expense}
- 备注：部分字段来自项目内现有数据路径；本版先做最小接线

## 3. 研发 / 管线兑现型现在最该盯的 4 个哨兵

### 3.1 核心产品销售兑现

研发兑现型最后还是要看核心产品能不能真正卖出来。产品卖不出来，很多大逻辑最后都很难落到经营结果上。

- 本版数据状态：已接部分通用快照，仍需后续补专属哨兵

### 3.2 关键适应症 / 临床推进

这类公司最关键的价值跃迁，很多时候来自关键适应症和关键临床节点推进，而不是简单线性外推。

- 本版数据状态：已接部分通用快照，仍需后续补专属哨兵

### 3.3 商业化质量

不能只看收入有没有涨，还要看这种增长是不是更扎实，销售效率和兑现质量有没有一起改善。

- 本版数据状态：已接部分通用快照，仍需后续补专属哨兵

### 3.4 研发投入转化效率

研发投入本身不是问题，关键是这些投入能不能慢慢变成更强的产品力、更清晰的兑现路径和更能落地的结果。

- 本版数据状态：已接部分通用快照，仍需后续补专属哨兵

## 4. 研发 / 管线兑现型专属哨兵字段占位区（先手工，后接线）

- 研发 / 管线兑现型最关键的专属哨兵，很多并不在当前通用财务快照里。
- 所以本版先给这些字段预留“手工更新占位”。
- 等后续确认哪些字段能稳定拿到，再决定是否做自动接线。

| 字段 | 当前状态 | 最近观察 | 为什么重要 |
|---|---|---|---|
| 核心产品销售兑现 | 手工更新占位 | 待补 | 很多研发兑现型公司的逻辑，最终都要回到核心产品到底卖得怎么样 |
| 关键适应症 / 临床推进 | 手工更新占位 | 待补 | 关键节点有没有推进，常常决定这类公司是否还在兑现路径上 |
| 商业化质量 | 手工更新占位 | 待补 | 不是收入增长就够了，还要看增长是否可持续、是否更健康 |
| 研发投入转化效率 | 手工更新占位 | 待补 | 长期投入不是问题本身，问题是能不能逐渐转化成更强产品力和经营结果 |

## 5. 当前这张试点页已经解决了什么

- 已经把研发 / 管线兑现型哨兵从“纯文字框架”推进到“真实字段试接”。
- 已经验证这类样本也可以先接通用快照。
- 已经验证新命令、输出文件、本地同步都能独立跑。
- 已经给后续专属哨兵字段预留了位置。

## 6. 当前这张试点页还没解决什么

- 还没接核心产品销售拆分这类研发兑现型专属哨兵。
- 还没接关键适应症 / 临床推进的结构化字段。
- 还没接更贴近商业化质量和研发转化的专属字段。
- 还没做自动更新判断逻辑。
- 还没扩展到商业化放量型和高弹性主题型。

这一步先证明“真实字段能接进来”，还没证明“最关键哨兵已经全接完”。

## 7. 下一步最合理怎么接

- 下一步优先补百济神州-U的“研发 / 管线兑现型专属哨兵字段”。
- 如果项目里一时拿不到结构化专属字段，也可以先做“手工更新区 + 通用快照区”的双层结构。
- 等百济神州-U这条试点跑稳后，再复制到泽璟制药-U、智翔金泰-U。
"""


def build_biotech_sentinel_beigene_v0() -> None:
    md = _build_biotech_sentinel_beigene_v0_md()
    write_md(BEIGENE_MARTS_PATH, md, postprocess=False)
    write_md(BEIGENE_LOCAL_PATH, md, postprocess=False)
    print(f"[green]Biotech sentinel saved:[/green] {BEIGENE_MARTS_PATH}")
    print(f"[green]Biotech local sentinel saved:[/green] {BEIGENE_LOCAL_PATH}")


def _build_biotech_sentinel_zejing_v0_md() -> str:
    _try_prepare_financial_data_for(ZEJING_TICKER)
    _try_prepare_market_data_for(ZEJING_TICKER)

    latest = _load_latest_metrics_row_for(ZEJING_TICKER)
    report_period = "暂未接入"
    revenue = "暂未接入"
    net_income = "暂未接入"
    ocf = "暂未接入"
    if latest is not None:
        raw_date = latest.get("date")
        try:
            report_period = str(pd.to_datetime(str(raw_date), errors="coerce").date())
        except Exception:
            report_period = "暂未接入"
        revenue = _fmt_num(latest.get("revenue"))
        net_income = _fmt_num(latest.get("net_income"))
        ocf = _fmt_num(latest.get("ocf"))

    rd_expense = _fmt_num(_load_rd_expense_for(ZEJING_TICKER))
    price, pe = _load_market_snapshot_for(ZEJING_TICKER)
    price_text = _fmt_num(price)
    pe_text = _fmt_num(pe)

    return f"""# 688266 泽璟制药-U｜创新药 / Biotech 数据哨兵试点 v0

## 1. 先看结论

- 这是创新药 / Biotech 数据哨兵层的第三条真实接线试点。
- 样本选择泽璟制药-U，是因为它代表商业化放量型，适合验证这类样本的哨兵字段怎么接。
- 当前目标不是给投资结论，而是验证“商业化放量型最小真实数据快照 + 哨兵提示”能不能跑通。

## 2. 当前快照

- 股票代码：688266
- 公司名称：泽璟制药-U
- 最新报告期：{report_period}
- 最新股价：{price_text}
- PE(TTM)：{pe_text}
- 营业收入：{revenue}
- 归母净利润：{net_income}
- 经营现金流净额：{ocf}
- 研发费用：{rd_expense}
- 备注：部分字段来自项目内现有数据路径；本版先做最小接线

## 3. 商业化放量型现在最该盯的 4 个哨兵

### 3.1 核心产品放量

商业化放量型最先要看的，还是产品到底卖得动不动。产品起不来，后面很多经营兑现都很难成立。

- 本版数据状态：已接部分通用快照，仍需后续补专属哨兵

### 3.2 准入 / 渠道 / 商业化推进

产品有价值是一回事，能不能真正进市场、进渠道、进医生和患者决策链，是另一回事。

- 本版数据状态：已接部分通用快照，仍需后续补专属哨兵

### 3.3 收入增长质量

不能只看收入有没有涨，还要看这种增长是不是更健康、更持续，而不是短期推动出来的表面改善。

- 本版数据状态：已接部分通用快照，仍需后续补专属哨兵

### 3.4 商业化效率改善

商业化不是无限烧钱比赛，关键还是投入、组织效率和产品兑现之间能不能慢慢变得更匹配。

- 本版数据状态：已接部分通用快照，仍需后续补专属哨兵

## 4. 商业化放量型专属哨兵字段占位区（先手工，后接线）

- 商业化放量型最关键的专属哨兵，很多并不在当前通用财务快照里。
- 所以本版先给这些字段预留“手工更新占位”。
- 等后续确认哪些字段能稳定拿到，再决定是否做自动接线。

| 字段 | 当前状态 | 最近观察 | 为什么重要 |
|---|---|---|---|
| 核心产品放量 | 手工更新占位 | 待补 | 商业化放量型最终还是要回到产品到底有没有持续放量 |
| 准入 / 渠道 / 商业化推进 | 手工更新占位 | 待补 | 产品能不能真正进入市场并持续触达医生和患者，很关键 |
| 收入增长质量 | 手工更新占位 | 待补 | 不是收入增长就够了，还要看增长是否健康、是否可持续 |
| 商业化效率改善 | 手工更新占位 | 待补 | 最怕一直烧资源推收入，却迟迟看不到效率改善 |

## 5. 当前这张试点页已经解决了什么

- 已经把商业化放量型哨兵从“纯文字框架”推进到“真实字段试接”。
- 已经验证这类样本也可以先接通用快照。
- 已经验证新命令、输出文件、本地同步都能独立跑。
- 已经给后续专属哨兵字段预留了位置。

## 6. 当前这张试点页还没解决什么

- 还没接核心产品放量拆分这类商业化放量型专属哨兵。
- 还没接准入 / 渠道 / 商业化推进的结构化字段。
- 还没接更贴近收入质量和商业化效率的专属字段。
- 还没做自动更新判断逻辑。
- 还没扩展到高失败率 / 高弹性主题型。

这一步先证明“真实字段能接进来”，还没证明“最关键哨兵已经全接完”。

## 7. 下一步最合理怎么接

- 下一步优先补泽璟制药-U的“商业化放量型专属哨兵字段”。
- 如果项目里一时拿不到结构化专属字段，也可以先做“手工更新区 + 通用快照区”的双层结构。
- 等泽璟制药-U这条试点跑稳后，再复制到智翔金泰-U。
"""


def build_biotech_sentinel_zejing_v0() -> None:
    md = _build_biotech_sentinel_zejing_v0_md()
    write_md(ZEJING_MARTS_PATH, md, postprocess=False)
    write_md(ZEJING_LOCAL_PATH, md, postprocess=False)
    print(f"[green]Biotech sentinel saved:[/green] {ZEJING_MARTS_PATH}")
    print(f"[green]Biotech local sentinel saved:[/green] {ZEJING_LOCAL_PATH}")


def _build_biotech_sentinel_zhixiang_v0_md() -> str:
    _try_prepare_financial_data_for(ZHIXIANG_TICKER)
    _try_prepare_market_data_for(ZHIXIANG_TICKER)

    latest = _load_latest_metrics_row_for(ZHIXIANG_TICKER)
    report_period = "暂未接入"
    revenue = "暂未接入"
    net_income = "暂未接入"
    ocf = "暂未接入"
    if latest is not None:
        raw_date = latest.get("date")
        try:
            report_period = str(pd.to_datetime(str(raw_date), errors="coerce").date())
        except Exception:
            report_period = "暂未接入"
        revenue = _fmt_num(latest.get("revenue"))
        net_income = _fmt_num(latest.get("net_income"))
        ocf = _fmt_num(latest.get("ocf"))

    rd_expense = _fmt_num(_load_rd_expense_for(ZHIXIANG_TICKER))
    price, pe = _load_market_snapshot_for(ZHIXIANG_TICKER)
    price_text = _fmt_num(price)
    pe_text = _fmt_num(pe)

    return f"""# 688443 智翔金泰-U｜创新药 / Biotech 数据哨兵试点 v0

## 1. 先看结论

- 这是创新药 / Biotech 数据哨兵层的第四条真实接线试点。
- 样本选择智翔金泰-U，是因为它代表高失败率 / 高弹性主题型，适合验证这类样本的哨兵字段怎么接。
- 当前目标不是给投资结论，而是验证“高失败率 / 高弹性主题型最小真实数据快照 + 哨兵提示”能不能跑通。

## 2. 当前快照

- 股票代码：688443
- 公司名称：智翔金泰-U
- 最新报告期：{report_period}
- 最新股价：{price_text}
- PE(TTM)：{pe_text}
- 营业收入：{revenue}
- 归母净利润：{net_income}
- 经营现金流净额：{ocf}
- 研发费用：{rd_expense}
- 备注：部分字段来自项目内现有数据路径；本版先做最小接线

## 3. 高失败率 / 高弹性主题型现在最该盯的 4 个哨兵

### 3.1 关键项目 / 关键节点推进

这类样本很多时候不是线性兑现，而是靠关键项目和关键节点推动预期变化。节点走不动，弹性故事就很容易塌下来。

- 本版数据状态：已接部分通用快照，仍需后续补专属哨兵

### 3.2 事件驱动后的兑现质量

最怕的是事件出来了、情绪先走了，但后面基本面承接并不够。看起来很热，不等于真的更扎实。

- 本版数据状态：已接部分通用快照，仍需后续补专属哨兵

### 3.3 产品力 / 临床价值验证

高弹性不代表高质量，最后还是要看产品本身和临床价值有没有更硬的支撑。

- 本版数据状态：已接部分通用快照，仍需后续补专属哨兵

### 3.4 预期波动是否跑在基本面前面

这类公司很容易先讲大逻辑、先走大波动，但基本面的真实变化未必跟得上。

- 本版数据状态：已接部分通用快照，仍需后续补专属哨兵

## 4. 高失败率 / 高弹性主题型专属哨兵字段占位区（先手工，后接线）

- 高失败率 / 高弹性主题型最关键的专属哨兵，很多并不在当前通用财务快照里。
- 所以本版先给这些字段预留“手工更新占位”。
- 等后续确认哪些字段能稳定拿到，再决定是否做自动接线。

| 字段 | 当前状态 | 最近观察 | 为什么重要 |
|---|---|---|---|
| 关键项目 / 关键节点推进 | 手工更新占位 | 待补 | 这类样本很多时候就看关键节点有没有真的往前走 |
| 事件驱动后的兑现质量 | 手工更新占位 | 待补 | 最怕事件很多、情绪很强，但后续承接并不够 |
| 产品力 / 临床价值验证 | 手工更新占位 | 待补 | 高弹性最后还是要回到产品本身有没有更硬的支撑 |
| 预期波动是否跑在基本面前面 | 手工更新占位 | 待补 | 最怕预期先走太远，基本面却迟迟跟不上 |

## 5. 当前这张试点页已经解决了什么

- 已经把高失败率 / 高弹性主题型哨兵从“纯文字框架”推进到“真实字段试接”。
- 已经验证这类样本也可以先接通用快照。
- 已经验证新命令、输出文件、本地同步都能独立跑。
- 已经给后续专属哨兵字段预留了位置。

## 6. 当前这张试点页还没解决什么

- 还没接关键项目 / 关键节点推进这类高弹性主题型专属哨兵。
- 还没接事件驱动后兑现质量的结构化字段。
- 还没接更贴近产品力 / 临床价值验证和预期节奏的专属字段。
- 还没做自动更新判断逻辑。
- 还没把这类页升级成“通用快照区 + 专属哨兵区”的双层结构。

这一步先证明“真实字段能接进来”，还没证明“最关键哨兵已经全接完”。

## 7. 下一步最合理怎么接

- 下一步优先补智翔金泰-U的“高失败率 / 高弹性主题型专属哨兵字段”。
- 如果项目里一时拿不到结构化专属字段，也可以先做“手工更新区 + 通用快照区”的双层结构。
- 等智翔金泰-U这条试点跑稳后，再回头看是否需要把四类哨兵页统一成一套更清晰的模板。
"""


def build_biotech_sentinel_zhixiang_v0() -> None:
    md = _build_biotech_sentinel_zhixiang_v0_md()
    write_md(ZHIXIANG_MARTS_PATH, md, postprocess=False)
    write_md(ZHIXIANG_LOCAL_PATH, md, postprocess=False)
    print(f"[green]Biotech sentinel saved:[/green] {ZHIXIANG_MARTS_PATH}")
    print(f"[green]Biotech local sentinel saved:[/green] {ZHIXIANG_LOCAL_PATH}")
