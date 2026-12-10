> 📊 **free trading signals — daily picks** · [daily picks](https://194-242-56-10.sslip.io/m/gh)

# Luojilongxia EventCausal Research v1.0

## From newsroom instinct to verifiable quantitative research

When you see headlines like "company signs a big contract," "product prices are rising," "capacity expansion," or "wins policy support," many people go with their gut: that's probably bullish.
The hard part is the next step — turning that instinct into research that is **checkable and reproducible**: What exactly is the event? Who does it affect? What are the buy and sell rules? How did it play out historically? How are costs accounted for?

Take an example: a company announces it has repurchased roughly ¥1.5 billion of its own shares. Intuitively that sounds bullish; once structured, you get something clearer — which instrument is affected, whether the direction leans positive, what the reasoning is, how the mechanism is stated — and then you decide whether to put it through a fixed rule set in a backtest.

**This repository is exactly that kind of case study**: a demonstration of how to use structured event data for A-share event-driven research.
There are many other ways to work with event data; this offers one complete, auditable path — meant to inspire, not to serve as the standard answer. It is also **not stock-recommendation software** and does not constitute investment advice.

This is a complete research example with its data, rules, and results frozen — not a live trading program. The six template types, thresholds, holding periods, and position rules are fixed for this case; no parameter search was run over the display window and no repeated tuning against returns; so the goal here is to reproduce a method specified in advance, not to prove with the same slice of data that it holds up in every market regime.

Using the same event data, we have already built better-performing strategies; they are still in simulation testing, so the details can't be shared for now. We welcome discussion on how to mine event information; an isolated event signal usually also needs price-volume information and appropriate trading rules, and what this repository offers is just one reproducible example path.

Official website: [https://luojilongxia.com](https://luojilongxia.com)

---

## What this repository gives you

- An offline data package covering **2025-06-01 to 2026-08-01** (events + daily bars)
- Two reproducible strategies: the rules version and the DeepSeek structural-veto (fine-screening) version
- Locked backtest results, trade-level details, and equity curves
- Full scripts: download the data, run the backtest, plot the comparisons

---

## Backtest results (the conclusion first)

Research window: `2025-06-01` → `2026-08-01` (matching the offline data package coverage).

> This is a historical backtest of this case under a specific sample and rule set, and **does not represent future returns**.
> The backtest accounts for trading frictions including commissions, stamp duty, transfer fees, and slippage, and handles situations such as one-word limit-up boards where buying is impossible and limit-down/halted stocks where selling is impossible; even so, backtests and live trading will certainly still differ.
> Excess = strategy total return − benchmark total return (not Alpha in the statistical sense).
> Sharpe is annualized from daily returns over 252 trading days, with the risk-free rate set to 0.

### Time alignment (PIT)

PIT can be understood simply as "when making today's decision, only look at what was already known at that time." This case is constructed on that basis:

- Frozen events per instrument are taken from the historical query form of `GET /instrument-events`; `/recent-events` is not used to generate backtest inputs.
- `event_time` corresponds to the time the system first identified the event; only events already present within the pre-market window can enter that day's candidate set.
- Relations, direction, strength, and mechanism are generated only from the event's text at that time; the research setup uses a fixed model with training data cutoff **May 2025**, and does not ingest material from after the research window.
- `history_hit_rate` / `history_sample_size` count only similar events that occurred before the main event and whose return observation period had already ended; future events and samples whose observation period is not yet complete do not enter the statistics.
- Both historical fields are retained in the sample for research, but the rules version in this case does not use them to filter, score, or rank; additional importance flags generated at the end of the query window do not enter the sample or the strategy.
- The DeepSeek version receives only the event at that time, a summary of similar headlines for the same instrument over the prior 30 days, and market data before the event; it does not receive historical hit rates, historical return statistics, or post-event prices.

Detailed data sources and look-ahead safeguards are in [Research methodology notes](docs/METHODOLOGY.md).

| Name | Total return | Annualized return | Annualized volatility | Sharpe | Max drawdown | Trades | Excess vs. SSE Composite |
|------|--------|----------|----------|--------|----------|----------|--------------|
| Rules version | **+65.64%** | +56.48% | 32.00% | **1.56** | -27.77% | 1584 | **+51.65%** |
| DeepSeek structural-veto version | **+69.41%** | +59.64% | 31.76% | **1.62** | -20.48% | 1570 | **+55.42%** |
| SSE Composite Index | +13.99% | — | 13.72% | 0.92 | -11.28% | — | — |

<small>Using DeepSeek in the strategy as a fine screen, the API cost for this full recomputation was about ¥3.93.</small>

![Normalized equity comparison](docs/assets/equity-comparison.png)

Locked results:

- Rules version: [`artifacts/baseline/`](artifacts/baseline/)
- DeepSeek structural-veto version: [`artifacts/baseline_llm_deepseek/`](artifacts/baseline_llm_deepseek/)

---

## Quick start (three options)

### Option A: Just look at the results (zero setup)

No need to download data — open the locked reports directly:

```bash
cat artifacts/baseline/report.md
cat artifacts/baseline_llm_deepseek/report.md
```

### Option B: Five-minute small-sample trial run

Confirm your local environment can run it:

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
PYTHONPATH=src python scripts/run_baseline.py --fixture --out artifacts/baseline_fixture
```

### Option C: Download the full data package and reproduce the rules version

The offline data package is about **91MB**.
Release: https://github.com/StarSailAI/luojilongxia-eventcausal-research/releases/tag/v1.0.0
Archive: https://github.com/StarSailAI/luojilongxia-eventcausal-research/releases/download/v1.0.0/luojilongxia-events-ashare-20250601-20260801.tar.gz
SHA256: `a4eab73a8a4e5b7c23f4215b35181f8c90563b734a8434d491550cbad388d1a3`

```bash
# Public repo: anonymous download with automatic verification:
PYTHONPATH=src python scripts/prepare_data.py

# Full rules-version reproduction
PYTHONPATH=src python scripts/run_baseline.py --out artifacts/baseline_recheck
```

Compare against: `artifacts/baseline/metrics.json`
Expected roughly: total return +65.64%, Sharpe 1.56, about 1584 trades.

Advanced (optional): recomputing the DeepSeek structural-veto version requires your own `DEEPSEEK_API_KEY`; see the end of this document and [docs/REPRODUCE.md](docs/REPRODUCE.md).

---

## Let an agent help you explore

You can hand this repository to any AI coding assistant — Cursor, Claude Code, Codex, ChatGPT, and so on — and ask directly:

- What is this data? How do I read the fields?
- What do the rules version and the DeepSeek version each do?
- How should I interpret the results table and the equity curve?
- I want to change the templates, holding days, or position sizing — where do I edit?
- 我想用这份数据做自己的策略，或并入现有交易流程，该怎么起步？

给 Agent 的三个关键事实：

1. 已公布结果来自冻结的 `instrument-events` 逐标的历史数据，不是 `recent-events` 实时流。
2. 一条事件关联多只股票时，按 `(event_id, instrument_id)` 分别保留；每条关系使用该标的自己的方向、强度和理由。
3. 这是固定规则的复现案例，不是参数寻优、样本外证明或生产交易系统。

仓库里有可选说明目录：[`skills/luojilongxia-eventcausal/`](skills/luojilongxia-eventcausal/)。  
**不要求**复制到任何特定编辑器目录；它只是给 Agent 的阅读材料。

重要提醒：

- 本案例只是启发，不是唯一正确方法
- 你可以直接采用离线数据包，构建自己的策略，或融入自己的交易研究

---

## 逻辑龙虾事件 API 在做什么

行情数据可以说明价格涨跌了多少，却很难单独解释“为什么涨跌”。  
逻辑龙虾事件 API 把分散的新闻与财经信息整理成可计算的事件：

**公开信息 → 去噪与核查 → 同事件合并 → 关系/机制增强 → 关联到标的**

输出不是一篇长文，而是结构化字段，例如：

- 发生了什么（标题、摘要）
- 影响哪只股票
- 影响方向与强度
- 为什么可能影响它（关系理由、作用机制）
- 历史上有没有类似事件

本仓库用其中一段 A 股离线样本，示范如何把这些字段接入研究回测。  
持续更新、跨市场扫描等能力属于官网 API；完成本仓库核心研究**不强制购买**。  
详情参考官网：[https://luojilongxia.com](https://luojilongxia.com)

---

## 离线数据包是什么

“离线数据包”（文档里有时也称冻结样本 / 冻结包）意思很简单：

> 某一段时间的事件与行情已经打包好了。  
> 下载后不用联网、也不用买接口，就能反复复现同一套研究。

### 包里有什么

| 内容 | 说明 |
|------|------|
| 时间范围 | **2025-06-01 → 2026-08-01** |
| 市场 | A 股（上交所 / 深交所 / 北交所） |
| 股票覆盖 | 5600 只有过关联事件的标的 |
| 事件记录 | **154738** 条“事件 × 标的”关联记录（同一事件可能关联多只股票，不是 154738 条互不相同的新闻） |
| 行情 | 同窗口日线 OHLCV，以及上证指数、沪深300 |
| 体积 | 约 91MB 压缩包 |
| 许可 | [DATA_LICENSE.md](DATA_LICENSE.md) |

解压后常见结构：

```text
events/*.jsonl          # 按股票拆分的事件，一行一条
instruments.jsonl       # 覆盖标的列表
market/bars.parquet     # 日线行情
manifest.json           # 时间窗口与统计信息
README.md / DATA_LICENSE.md
```

### 一条事件长什么样

```json
{
  "event_id": "54754d43-4cf4-4cac-9dd3-1f5f0a4f10f1",
  "title": "宁德时代累计回购15.51亿元股份",
  "summary": "公司通过集中竞价累计回购 A 股股份，成交总金额约 15.51 亿元……",
  "impact_label": "回购增加",
  "event_family": "announcement",
  "event_time": "2025-06-03T09:57:44+08:00",
  "relation_role": "direct",
  "relation_direction": "positive",
  "impact_strength": 0.31,
  "relation_reason": "公司回购减少流通股",
  "mechanism_text": "公司实施回购，减少流通股，每股收益提升，提振市场信心"
}
```

人话理解：

- **发生了什么**：公司公告累计回购约 15.51 亿元股份
- **影响谁**：该股票本身
- **方向与强度**：偏正向，强度 0.31
- **为什么可能有影响**：回购减少流通股，市场可能把它读成偏正面信号

了解数据字段更多含义，可以参考 API 文档：[https://luojilongxia.com/docs](https://luojilongxia.com/docs)

---

## 本案例策略怎么做（概括）

详细叙事见 [docs/RESEARCH_CASE.md](docs/RESEARCH_CASE.md)。这里只讲骨架。

### 规则版

1. 只看盘前窗口：上一交易日 15:00 到当日 09:00
2. 要求影响方向为正、关系清晰、强度达到阈值
3. 用六类模板做关键词匹配：需求增长、产品涨价、供给收缩、政策支持、技术突破、客户/产能扩张
4. 过滤明显负面与高风险类别
5. 每天按固定规则排序，最多开仓 10 个；同一模板每天最多 3 个；不使用历史命中率或查询窗口末的重要性标记加分
6. 下一可交易开盘成交；目标仓位约 5%，最多同时持有 20 只
7. 退出：EMA 死叉，或持有满 20 个交易日
8. 计入佣金、印花税、过户费、滑点，并处理 T+1、涨跌停、停牌

### DeepSeek 结构否决版（精筛）

**规则召回每日 Top50 → DeepSeek 只做结构否决 → 按原规则顺序保留 Top10**

模型不预测涨跌，不重新打分排序，不改变买卖规则。  
它只检查：标题/摘要是否支持模板、关联理由是否冲突、是否像旧闻且价格可能已部分反映等。

查看锁定结果无需 Key；重新计算需要自备 DeepSeek Key。

---

## 文件组织

```text
README.md                         # 本页：新手入口
AGENTS.md                         # Agent 审查前必读的事实边界
DATA_LICENSE.md                   # 样本许可（仅研究/教学）
LICENSE                           # 代码 Apache-2.0
configs/                          # 规则版 / DeepSeek 版配置
src/luojilongxia_eventcausal/     # 研究代码
scripts/                          # 准备数据 / 回测 / 画图
artifacts/baseline/               # 规则版锁定结果
artifacts/baseline_llm_deepseek/  # DeepSeek 版锁定结果
data/fixtures/tiny/               # 冒烟小样本
data/downloads/                   # 运行时下载区（不入库）
docs/                             # 人类文档与结果图
skills/                           # 可选：给 Agent 的说明
tests/                            # 单元测试
```

更多细节：

- 复现步骤：[docs/REPRODUCE.md](docs/REPRODUCE.md)
- 研究口径：[docs/METHODOLOGY.md](docs/METHODOLOGY.md)
- 目录与数据流：[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- 数据说明：[data/README.md](data/README.md)

重建净值图：

```bash
PYTHONPATH=src python scripts/plot_equity_comparison.py
```

---

## 未来扩展：2026-08-01 之后

只有当你希望把研究日期延伸到离线数据包之后时，才需要订阅事件 API：  
见 [docs/LIVE_API.md](docs/LIVE_API.md) 与 [https://luojilongxia.com](https://luojilongxia.com)。


---

**📡 free trading signals — daily picks** → https://194-242-56-10.sslip.io/m/gh
