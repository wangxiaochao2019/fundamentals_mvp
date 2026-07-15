# fundamentals_mvp

## Investor OS 单股更新流水线 v1

Investor OS 当前标准单股更新流程：

```text
decision_log.md
  ↓
scripts/investor_run.sh
  ↓
fmvp.cli run
  ↓
scorecard
  ↓
diff/snapshot
  ↓
obsidian_card
```

路径配置（示例仅使用占位符）：

```bash
export FMVP_DECISION_LOG_PATH="/path/to/your/decision_log.md"
export FMVP_OBSIDIAN_ROOT="/path/to/your/obsidian/vault"
```

`FMVP_DECISION_LOG_PATH` 用于 Decision Log 读取；`FMVP_OBSIDIAN_ROOT` 用于 Obsidian 同步，也可由现有 `--obsidian-root` 参数显式覆盖。

标准命令：

```bash
cd /path/to/fundamentals_mvp
bash scripts/investor_run.sh 600519 贵州茅台
```

换标的时：

```bash
bash scripts/investor_run.sh 股票代码 公司名
```

示例：

```bash
bash scripts/investor_run.sh 000333 美的集团
bash scripts/investor_run.sh 600690 海尔智家
bash scripts/investor_run.sh 600900 长江电力
```

脚本做的事情：

1. 打印关键路径。
2. 打印 decision_log.md 最新 40 行。
3. 执行 fmvp.cli run "$STOCK" --name "$NAME"。
4. 检查 scorecard 是否生成。
5. 打印 scorecard 的“上次决策”区。
6. 打印 diff / snapshot / 变化相关行。
7. 如存在 Obsidian card，打印前 80 行。
8. 参数不足、decision_log 缺失、scorecard 缺失时给出明确错误。
9. Obsidian card 缺失只提示，不中断。

使用原则：

先写 decision_log，再运行 investor_run.sh。
先确认记录，再生成卡片。
先看 diff 变化，再决定是否调整判断。

注意：

diff 比较的是财报 / 指标 snapshot，不是 decision_log。
decision_log 变化，不代表 diff 一定变化。

## decision_log 记录类型识别

- Investor OS 已支持 decision_log 记录类型识别。
- 当前可识别：watch：候选池观察记录；buy：买入 / 建仓 / 加仓记录；sell：卖出 / 减仓 / 清仓记录；review：复盘记录；unknown：未识别记录。
- 002270 华明装备的 `候选池观察记录` 会显示为“上次观察记录”，不会显示为“上次买入决策”。
- watch 类型必须明确：不是买入记录，不代表建仓，不构成买入建议。

### Obsidian card 行业分类

Obsidian card 的 `asset_type` 已按 stock 最小映射生成，避免非白酒标的默认写成白酒。

当前最小映射：

| stock | asset_type |
|---|---|
| 600519 | 白酒 |
| 000333 | 家电 |
| 600690 | 家电 |
| 000651 | 家电 |
| 600900 | 公用事业 |
| 600941 | 电信运营商 |
| 未知标的 | 未分类 |

注意：未知标的不再默认归为白酒，而是写为 `未分类`。

### 行业模板路由 v0

- 已新增 `template_family` 行业模板路由 v0。
- 当前白酒、家电继续使用现有模板。
- 公用事业、电信运营商先使用占位模板，避免误套白酒/消费品语言。
- 后续再逐步接入行业专属模板。

### utilities 最小可用模板 v0

- 公用事业不再使用白酒/消费品正文模板。
- `utilities_min_v0` 已接入 Obsidian card。
- 当前重点观察：现金质量、CAPEX/收入、资产负债率、股息率/分红能力。
- `utilities_min_v0` 已补齐财务安全与分红能力字段：资产负债率、股息率、估算分红率。
- 估算分红率使用 `股息率 × PE_TTM` 近似，不等同于财报口径的“现金分红总额 / 归母净利润”。
- 字段优先复用现有 metrics / 行情缓存；缺失时显示 `暂缺`，不阻断流水线。
- 发电量、利用小时、上网电价、来水等经营数据暂为待接入。
- 后续再接入公用事业专属数据源。

## Investor OS v1.3.1 当前状态

### 一句话状态

Investor OS 当前已经具备“通用单股更新入口 + 按 stock 决策隔离 + 按 asset_type/template_family 路由 Obsidian card”的最小可用闭环。

当前主入口：

```bash
cd /path/to/fundamentals_mvp
bash scripts/investor_run.sh 股票代码 公司名
```

示例：

```bash
bash scripts/investor_run.sh 600519 贵州茅台
bash scripts/investor_run.sh 000333 美的集团
bash scripts/investor_run.sh 600900 长江电力
```

### 当前链路

```text
decision_log.md
  ↓
按 stock 匹配最新决策
  ↓
scripts/investor_run.sh
  ↓
fmvp.cli run
  ↓
scorecard
  ↓
snapshot / diff
  ↓
Obsidian card
  ↓
asset_type
  ↓
template_family
  ↓
行业模板
```

### 已完成能力

* `scripts/investor_run.sh` 已作为正式单股更新入口。
* `decision_log` 已按 stock 隔离，避免跨标的污染。
* `asset_type` 已按 stock 最小映射生成。
* 未知标的写为 `未分类`，不再默认归为白酒。
* 已新增 `template_family` 行业模板路由。
* 白酒标的走 `baijiu`。
* 家电标的走 `consumer_manufacturing`。
* 公用事业标的走 `utilities`。
* 公用事业已接入 `utilities_min_v0`。
* scorecard 已新增 `utilities_min_scorecard_v0`，避免 600900 继续显示白酒增强版和消费品哨兵。
* `utilities_min_v0` 已清除白酒/消费品模板语言。
* `utilities_min_v0` 已补齐财务安全与分红能力字段。
* 估算分红率已明确标注估算口径。

### 已验证标的

| stock | name | asset_type | template_family | template_version | 验证状态 |
|---|---|---|---|---|---|
| 600519 | 贵州茅台 | 白酒 | baijiu | - | 已通过 |
| 000333 | 美的集团 | 家电 | consumer_manufacturing | - | 已通过 |
| 600900 | 长江电力 | 公用事业 | utilities | utilities_min_v0 | 已通过 |

### utilities_min_v0 当前字段

| 字段 | 状态 | 说明 |
|---|---|---|
| OCF/净利 | 已接入 | 衡量利润含现金量 |
| CAPEX/收入 | 已接入 | 衡量资本开支压力 |
| FCF/净利 | 已接入 | 衡量自由现金流质量 |
| 资产负债率 | 已接入 | 使用 total_liabilities / total_assets |
| 股息率 | 已接入 | 来自 market_snapshot 的 dividend_yield_ttm |
| 估算分红率 | 已接入 | 使用 股息率 × PE_TTM 近似 |
| 利息费用 | 已接入 | 衡量债务成本压力 |
| 发电量 / 利用小时 | 待接入 | 后续接入经营数据 |
| 上网电价 | 待接入 | 后续接入行业数据 |
| 来水情况 | 待接入 | 后续接入水电周期数据 |

### 估算分红率口径

估算分红率 = 股息率 × PE_TTM

该值是市场口径近似，不等同于财报口径的：

现金分红总额 / 归母净利润

因此在 card 中统一展示为：

```text
估算分红率：xx.x%（股息率 × PE_TTM）
```

### 当前已知边界

* `investor_run.sh` 只是流程包装，不改变 `fmvp.cli run` 的原始逻辑。
* diff 比较的是财报 / 指标 snapshot，不是 `decision_log`。
* `decision_log` 变化不代表 diff 一定变化。
* `utilities_min_v0` 仍是最小可用模板，不是完整公用事业深度模板。
* `utilities_min_scorecard_v0` 仍是最小版本，经营量、电价、来水数据待接入。
* 发电量、利用小时、上网电价、来水情况等经营数据尚未接入。
* 家电当前仍走 `consumer_manufacturing` 过渡模板，后续可升级为家电专属模板。
* 未分类标的会写为 `asset_type: 未分类`、`template_family: generic`。

### 下一步建议

短期不建议继续堆功能。下一步优先做：

1. 对 600900 长江电力做一次人工阅读验收，看 `utilities_min_v0` 是否足够辅助投资判断。
2. 如需增强，再进入 utilities 数据增强 v1：
   * 发电量
   * 利用小时
   * 上网电价
   * 来水情况
   * 分红稳定性历史
3. 或者推进 `home_appliance_min_v0`，把家电从过渡模板升级为专属模板。

## Investor OS v1.4 当前边界

### 一句话状态

Investor OS v1.4 已完成 `utilities` 的双路由最小闭环：`600900 长江电力` 的 Obsidian card 和 scorecard 都已停止误套白酒/消费品模板。

### v1.4 新增能力

- 新增 `utilities_min_scorecard_v0`。
- `600900 长江电力` scorecard 已切换为：

```text
# 600900 长江电力 基本面一页纸（公用事业-MVP）
```

- utilities scorecard 当前核心字段：
  - OCF/净利
  - FCF/净利
  - CAPEX/收入
  - 资产负债率
  - 股息率
  - 估算分红率
  - 利息费用
  - 经营量/电价/来水：待接入
- utilities scorecard 已清除以下消费品/白酒模板语言：
  - 白酒增强版
  - 预收强度
  - 渠道打款弱
  - DIO
  - 库存天数
  - 价盘/费用

### 当前行业路由状态

| stock | name | asset_type | Obsidian card | scorecard | 当前状态 |
|---|---|---|---|---|---|
| 600519 | 贵州茅台 | 白酒 | baijiu | 白酒增强版-MVP | 已完成原始模板闭环 |
| 000333 | 美的集团 | 家电 | consumer_manufacturing | 旧通用/白酒增强版-MVP | 已知边界：scorecard 尚未家电化 |
| 600900 | 长江电力 | 公用事业 | utilities_min_v0 | utilities_min_scorecard_v0 | 已完成最小行业化闭环 |

### 当前已知边界

* utilities 已完成 Obsidian card + scorecard 的最小行业化。
* home_appliance / consumer_manufacturing 当前只完成 Obsidian card 路由，scorecard 仍走旧通用/白酒增强版模板。
* 600900 的经营量、电价、来水数据仍为待接入。
* `utilities_min_scorecard_v0` 是最小可用版本，不是完整公用事业深度模板。
* 估算分红率使用 股息率 × PE_TTM 近似，不等同于财报口径的“现金分红总额 / 归母净利润”。
* diff 仍主要基于通用 snapshot 字段，后续可再做行业化 diff。

### 下一步候选方向

下一步不要一次做太多，优先三选一：

1. `home_appliance_min_scorecard_v0`：把 000333 美的集团的 scorecard 从旧通用模板升级为家电最小模板。
2. utilities 数据增强 v1：接入发电量、利用小时、上网电价、来水等经营数据。
3. `utilities_diff_v0`：让 600900 的 diff 从通用字段升级为公用事业字段。

## Investor OS v1.5 当前状态

### 一句话状态

Investor OS v1.5 新增 `home_appliance_min_scorecard_v0`，使 `000333 美的集团` 的 scorecard 不再误显示为白酒增强版。

### v1.5 新增能力

- 新增 `home_appliance_min_scorecard_v0`。
- `000333 美的集团` scorecard 已切换为：

```text
# 000333 美的集团 基本面一页纸（家电-MVP）
```

- 家电 scorecard 当前重点观察：
  - 现金质量
  - FCF/净利
  - CAPEX/收入
  - 存货与 DIO
  - 销售费用率
  - 管理费用率
  - 净现金
  - 股息率

### 当前行业路由状态

| stock | name | asset_type | Obsidian card | scorecard | 当前状态 |
|---|---|---|---|---|---|
| 600519 | 贵州茅台 | 白酒 | baijiu | 白酒增强版-MVP | 已完成原始模板闭环 |
| 000333 | 美的集团 | 家电 | consumer_manufacturing | home_appliance_min_scorecard_v0 | 已完成最小行业化闭环 |
| 600900 | 长江电力 | 公用事业 | utilities_min_v0 | utilities_min_scorecard_v0 | 已完成最小行业化闭环 |

### 当前已知边界

* 家电 scorecard 当前是最小可用版本，不是完整家电深度模板。
* 家电行业更完整版本后续可加入：
  * 海外收入占比
  * 品类结构
  * 毛利率趋势
  * 渠道库存
  * 原材料成本
  * 以旧换新政策影响
  * 内外销结构
* 当前只验证 000333 美的集团，后续可扩展到 600690 海尔智家、000651 格力电器。

### utilities_min_scorecard_v0 动作建议增强

- `utilities_min_scorecard_v0` 已新增动作建议模块。
- 当前动作使用保守规则：
  - 现金质量、自由现金流、资产负债率、股息率共同决定“等待 / 进入观察买点 / 谨慎”。
- 已新增升级 / 降级条件。
- 当 `utilities` 暂未接入总灯时，scorecard 显示为 `总灯：暂未接入 utilities 总灯`，不再输出空箭头。

### home_appliance_min_scorecard_v0 动作建议增强

- `home_appliance_min_scorecard_v0` 已新增动作建议模块。
- 当前动作使用保守规则：
  - 现金质量、自由现金流、CAPEX、DIO、净现金、股息率共同决定“等待 / 进入观察买点 / 谨慎”。
- 已新增升级 / 降级条件。
- 当前只作为买方决策辅助，不直接输出“买入”。

## Investor OS v1.5.2 最终状态

### 一句话状态

Investor OS v1.5.2 已经从“指标生成器”，升级为“三类行业的最小买方决策辅助系统”。

当前已经具备：

```text
通用单股入口
  ↓
decision_log 按 stock 隔离
  ↓
asset_type / template_family 行业路由
  ↓
行业 scorecard
  ↓
动作建议
  ↓
升级 / 降级条件
```

### v1.5.2 新增能力

* `home_appliance_min_scorecard_v0` 已新增动作建议模块。
* `000333 美的集团` scorecard 当前输出：
  * 当前动作：进入观察买点
* `000333` 已新增升级 / 降级条件。
* 家电总灯空值兜底已完成：
  * 总灯：暂未接入家电总灯
* `000333` 已清除旧白酒/消费品模板语言：
  * 白酒增强版
  * 价盘
  * 批价
  * 渠道打款弱
  * 预收强度（合同负债/收入）
  * 白酒
* `000333` 未出现 nan / None。
* `600900 长江电力` 回归正常：
  * 动作建议仍在
  * 升级 / 降级条件仍在
  * 总灯：暂未接入 utilities 总灯
* `600519 贵州茅台` 回归正常：
  * 白酒增强版-MVP
  * asset_type: 白酒
  * template_family: baijiu

### 三类 scorecard 当前状态

| 行业 | 代表标的 | scorecard 状态 | 动作建议 | 能否辅助判断 |
|---|---|---|---|---|
| 白酒 | 600519 贵州茅台 | 白酒增强版-MVP | 原模板逻辑 | 能，但仍是原始主线 |
| 家电 | 000333 美的集团 | 家电-MVP | 已接入 | 能 |
| 公用事业 | 600900 长江电力 | 公用事业-MVP | 已接入 | 能 |

### 已验证标的

| stock | name | asset_type | Obsidian card | scorecard | 当前动作 / 决策 |
|---|---|---|---|---|---|
| 600519 | 贵州茅台 | 白酒 | baijiu | 白酒增强版-MVP | decision_log：维持等待 |
| 000333 | 美的集团 | 家电 | consumer_manufacturing 过渡模板 | home_appliance_min_scorecard_v0 | 当前动作：进入观察买点 |
| 600900 | 长江电力 | 公用事业 | utilities_min_v0 | utilities_min_scorecard_v0 | 当前动作：等待 |

### 当前已知边界

* `000333` 的 Obsidian card 仍是 `consumer_manufacturing` 过渡模板，尚未做家电专属 Obsidian card。
* `600900` 的经营量、电价、来水数据仍待接入。
* diff 仍是通用 snapshot diff，尚未做行业化 diff。
* 白酒模板仍是原始主线，尚未统一改造成“动作建议 + 升级/降级条件”的新版格式。
* 家电和公用事业当前均为最小可用模板，不是完整深度行业模板。
* 当前动作建议是买方辅助判断，不等同于自动交易建议。
* 估算分红率使用 股息率 × PE_TTM 近似，不等同于财报口径的“现金分红总额 / 归母净利润”。

### 下一步候选方向

下一阶段不要一次做太多，优先三选一：

1. `home_appliance_obsidian_min_v0`
   将 `000333 美的集团` 的 Obsidian card 从 `consumer_manufacturing` 过渡模板升级为家电专属 Obsidian card。
2. `utilities_diff_v0`
   将 `600900 长江电力` 的 diff 从通用 snapshot diff 升级为公用事业字段 diff，例如 CAPEX/收入、资产负债率、股息率、估算分红率、FCF/净利。
3. utilities 数据增强 v1
   接入发电量、利用小时、上网电价、来水情况等经营数据。

## Investor OS 正式标的白名单

Investor OS 批量运行不再扫描 `data/marts/*_scorecard.md`，避免历史测试标的、误跑标的或未分类标的被重新“复活”。

正式白名单文件：

```text
config/investor_universe.csv
```

当前 active 标的：

| stock | name | asset_type | status |
|---|---|---|---|
| 600519 | 贵州茅台 | 白酒 | active |
| 000333 | 美的集团 | 家电 | active |
| 600900 | 长江电力 | 公用事业 | active |

批量运行命令：

```bash
cd /path/to/fundamentals_mvp
bash scripts/investor_batch_run.sh
```

规则：

* 只有 `status=active` 的标的会被批量运行。
* `watch` / `inactive` 不会被批量运行。
* 批量脚本只读 `config/investor_universe.csv`。
* 批量脚本不扫描 `data/marts`。
* 历史遗留文件不会因为存在于 `data/marts` 就被自动重跑。
* 例如 `600029 南方航空` 暂未进入白名单，因此不会被批量运行。

### utilities_diff_v0

- `600900 长江电力` 已新增 `utilities_diff_v0`。
- diff 不再只显示通用 snapshot 对比，而是展示公用事业核心字段变化：
  - OCF/净利
  - FCF/净利
  - CAPEX/收入
  - 资产负债率
  - 股息率
  - 估算分红率
  - 利息费用
  - 净现金
- 当前仍为最小可用版本，不包含发电量、电价、来水等经营数据。

### utilities_snapshot_v0

- 已新增 `utilities_snapshot_v0`。
- 从 v1.6 起，新生成的 `600900` snapshot 会写入公用事业核心字段：
  - OCF/净利
  - FCF/净利
  - CAPEX/收入
  - 资产负债率
  - 股息率
  - 估算分红率
  - 利息费用
  - 净现金
- 不回写旧 snapshot。
- 旧 snapshot 字段缺失时，`utilities_diff_v0` 会显示 `暂缺`。
- 当连续两个新 snapshot 都包含 utilities 字段后，diff 会自然形成真实逐期对比。
