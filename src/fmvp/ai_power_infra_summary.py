from pathlib import Path


MARTS_DIR = Path("data") / "marts"
OUT_PATH = MARTS_DIR / "ai_power_infra_summary.md"

AI_POWER_STOCKS = [
    {
        "stock": "000400",
        "name": "许继电气",
        "segment": "特高压直流 / 电网二次设备",
        "relation": "承接电网扩容与特高压输电，属于算力增量用电背后的电网硬件侧。",
        "watch": "特高压中标、现金流质量、电网投资兑现。",
        "risk": "订单节奏、应收账款与收入兑现周期。",
        "action": "可深挖",
        "deep_card": "000400_许继电气_ai_power_deep_card.md",
        "priority_reason": "电网硬资产属性最直接，已有特高压订单验证入口。",
        "questions": [
            "特高压与电网订单是否能持续转成收入和利润？",
            "应收账款、毛利率和经营现金流能否同步守住？",
            "新增算力负荷对直流输电与配网升级需求的传导强度有多高？",
        ],
    },
    {
        "stock": "600845",
        "name": "宝信软件",
        "segment": "数据中心 / 工业软件 / 算力服务",
        "relation": "更靠近算力承载与工业数字化，不是电力设备本体。",
        "watch": "数据中心和智算节点运营质量、工业软件场景粘性。",
        "risk": "CAPEX、客户结构与算力投入回报周期。",
        "action": "可深挖",
        "priority_reason": "算力侧关联度高，适合作为软件与数据中心承载环节对照。",
        "questions": [
            "数据中心与智算业务的新增需求、利用率和回报率如何验证？",
            "工业软件主业能否提供足够稳定的利润与现金流底座？",
            "算力扩张是否带来资本开支压力或客户集中风险？",
        ],
    },
    {
        "stock": "002270",
        "name": "华明装备",
        "segment": "变压器分接开关 / 输配电设备",
        "relation": "位于变压器核心部件链条，受电网、配电与海外电力设备投资拉动。",
        "watch": "分接开关壁垒、海外订单、现金流与股东回报。",
        "risk": "出口节奏、行业需求波动与估值预期透支。",
        "action": "可深挖",
        "deep_card": "002270_华明装备_ai_power_deep_card.md",
        "valuation_watch": "002270_华明装备_valuation_watch.md",
        "data_gap": "002270_华明装备_data_gap.md",
        "candidate_watch": "002270_华明装备_candidate_watch.md",
        "valuation_percentile": "002270_华明装备_valuation_percentile.md",
        "priority_reason": "环节较窄但辨识度高，适合验证电力设备景气向部件利润的传导。",
        "questions": [
            "国内与海外分接开关需求各自的增长驱动是什么？",
            "产品壁垒能否持续转成毛利率和现金回款优势？",
            "AI 用电叙事之外，电网与变压器投资周期是否足以支撑研究升级？",
        ],
    },
    {
        "stock": "600312",
        "name": "平高电气",
        "segment": "高压 / 特高压开关设备",
        "relation": "连接高压电网扩容与电力输送，是电力设备硬件侧候选。",
        "watch": "特高压开关需求、订单兑现、应收与现金转换。",
        "risk": "项目制波动、回款周期和盈利质量不稳。",
        "action": "观察",
        "deep_card": "600312_平高电气_ai_power_deep_card.md",
        "priority_reason": "硬资产链条位置清晰，但先验证订单和现金转换。",
        "questions": [
            "高压与特高压订单的持续性和交付节奏如何？",
            "经营现金流偏弱时，利润质量是否足够支撑升级研究？",
            "国内电网投资与海外业务的贡献结构是否发生变化？",
        ],
    },
    {
        "stock": "688676",
        "name": "金盘科技",
        "segment": "干式变压器 / 储能 / 配电设备",
        "relation": "连接数据中心配电、清洁能源与变压器需求。",
        "watch": "数据中心相关订单、海外扩张、储能与现金流。",
        "risk": "估值偏高、资本开支与回款承压。",
        "action": "观察",
        "deep_card": "688676_金盘科技_ai_power_deep_card.md",
        "valuation_watch": "688676_金盘科技_valuation_watch.md",
        "valuation_percentile": "688676_金盘科技_valuation_percentile.md",
        "data_gap": "688676_金盘科技_data_gap.md",
        "manual_inputs_check": "688676_金盘科技_manual_inputs_check.md",
        "priority_reason": "赛道叙事有吸引力，但现金流和估值需要先降噪。",
        "questions": [
            "数据中心相关变压器需求占比和订单质量能否验证？",
            "海外产能与储能布局是否改善利润率还是抬高投入？",
            "经营现金流和 FCF 能否跟上收入扩张？",
        ],
    },
    {
        "stock": "000977",
        "name": "浪潮信息",
        "segment": "服务器 / AI 算力硬件",
        "relation": "更靠近算力服务器，不属于电力设备但能反映算力侧需求兑现。",
        "watch": "AI 服务器订单、毛利率、存货与现金转换。",
        "risk": "服务器竞争、供应链约束与现金流波动。",
        "action": "观察",
        "priority_reason": "算力暴露直接，但需先把收入规模和盈利质量拆开看。",
        "questions": [
            "AI 服务器需求能否体现为高质量订单而不只是收入放量？",
            "毛利率、存货和经营现金流是否改善？",
            "服务器链条波动与电力基础设施投资之间应如何分层跟踪？",
        ],
    },
]


def build_ai_power_infra_summary() -> str:
    lines = [
        "# AI 算力能源底座｜A股研究入口 v0.1",
        "",
        "## 0. 一句话结论",
        "",
        "- 许继电气、平高电气、华明装备更偏电网与电力设备硬资产，研究重点是订单、回款和利润兑现。",
        "- 宝信软件、浪潮信息更偏算力承载、软件与服务器；金盘科技处在变压器、配电和数据中心需求的交叉位置。",
        "- 当前优先深挖许继电气、宝信软件、华明装备，先建立电网硬件、算力承载、核心部件三类对照。",
        "- 平高电气、金盘科技、浪潮信息先观察，避免把行业叙事直接等同于个股确定性。",
        "",
        "## 1. 六标的一览表",
        "",
        "| 股票代码 | 公司 | 所属环节 | 和AI算力能源底座的关系 | 初步看点 | 主要风险 | 当前动作 |",
        "|---|---|---|---|---|---|---|",
    ]
    for row in AI_POWER_STOCKS:
        lines.append(
            f"| {row['stock']} | {row['name']} | {row['segment']} | {row['relation']} | "
            f"{row['watch']} | {row['risk']} | {row['action']} |"
        )

    lines.extend([
        "",
        "## 2. 初步排序",
        "",
        "以下是研究优先级，不是投资建议，也不是买入顺序。",
        "",
    ])
    for idx, row in enumerate(AI_POWER_STOCKS, start=1):
        lines.append(f"{idx}. {row['name']}：{row['priority_reason']}")

    lines.extend([
        "",
        "- 阶段收口页 v1：[阶段收口页 v1](ai_power_stage_review.md)",
        "- 对照页 v0.1：[华明装备 vs 许继电气](ai_power_compare_002270_000400.md)",
        "- 华明装备 vs 金盘科技 对照页 v0.1：[华明装备 vs 金盘科技](ai_power_compare_002270_688676.md)",
        "- 电网设备三角对照页 v0.2：[华明装备 vs 许继电气 vs 平高电气](ai_power_compare_grid_equipment.md)",
        "",
        "## 3. 后续深挖清单",
        "",
    ])
    for row in AI_POWER_STOCKS:
        lines.append(f"### {row['name']}")
        if row.get("deep_card"):
            lines.append(f"- 深卡 v1：[深卡 v1]({row['deep_card']})")
        if row.get("valuation_watch"):
            lines.append(f"- 估值与跟踪层 v1：[估值与跟踪层 v1]({row['valuation_watch']})")
        if row.get("data_gap"):
            lines.append(f"- 补数清单 v1：[补数清单 v1]({row['data_gap']})")
        if row.get("manual_inputs_check"):
            lines.append(f"- P1 手工补数检查报告：[P1 手工补数检查报告]({row['manual_inputs_check']})")
        if row.get("candidate_watch"):
            lines.append(f"- 候选池观察结论页 v1：[候选池观察结论页 v1]({row['candidate_watch']})")
        if row.get("valuation_percentile"):
            lines.append(f"- 估值历史分位 v1：[估值历史分位 v1]({row['valuation_percentile']})")
        for question in row["questions"]:
            lines.append(f"- {question}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def save_ai_power_infra_summary() -> Path:
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(build_ai_power_infra_summary(), encoding="utf-8")
    return OUT_PATH
