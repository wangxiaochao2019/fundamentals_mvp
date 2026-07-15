from __future__ import annotations


TERMINAL_RISK_MARKER = "<!-- terminal_risk_section:v0 -->"
TERMINAL_RISK_HEADING = "## 终局错误避雷"

TERMINAL_RISK_SECTION = f"""
---
{TERMINAL_RISK_MARKER}
{TERMINAL_RISK_HEADING}
> 目标：防止把“看好”变成无退出条件的自我叙事。
> 本模块用于买入前、加仓前、持有复盘时检查终局错误。

### 1）当前最大终局风险
- 最大风险不是短期下跌，而是：
- 本轮判断最可能错在：

### 2）高危信号检查
- FOMO：
- 不甘心：
- 翻本心理：
- 圈层共识：
- 看不懂赚钱机制：
- 估值透支：
- 财报证伪：
- 仓位过大：
- 无退出条件：
- 其他：

### 3）可逆 / 不可逆分类
- 本次动作属于：可逆 / 半可逆 / 不可逆
- 如果错了，12 个月内能否恢复：
- 是否影响家庭安全资金：
- 是否存在杠杆 / 隐性杠杆：

### 4）证伪条件
如果以下情况发生，说明原始判断需要重新评估：
1.
2.
3.

### 5）仓位建议
- 观察仓：
- 正常仓：
- 上限仓：
- 禁止加仓条件：

### 6）退出预演
#### 卖出 / 减仓条件
1.
2.
3.

#### 继续持有条件
1.
2.
3.

#### 如果下跌 30%
- 基本面没变：
- 基本面变坏：
- 只是情绪恐慌：

#### 如果上涨 50%
- 是否估值过热：
- 是否需要减仓：
- 是否仍符合原始买入理由：

### 7）下一次复查
- 最晚复查日期：
- 触发复查事件：
  - [ ] 下一次财报
  - [ ] 股价大幅上涨
  - [ ] 股价大幅下跌
  - [ ] 行业逻辑变化
  - [ ] 原始买入理由变化
""".strip()


def terminal_risk_section() -> str:
    """Return the fixed terminal-risk placeholder section for asset cards."""
    return TERMINAL_RISK_SECTION


def append_terminal_risk_section(content: str | None) -> str:
    """Append terminal risk section once.

    The function is idempotent:
    - if the marker already exists, return content unchanged
    - if the heading already exists, return content unchanged
    """
    if content is None:
        content = ""
    if TERMINAL_RISK_MARKER in content or TERMINAL_RISK_HEADING in content:
        return content

    base = content.rstrip()
    section = terminal_risk_section().strip()
    if not base:
        return section + "\n"
    return base + "\n\n" + section + "\n"
