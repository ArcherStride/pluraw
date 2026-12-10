# 文件结构与数据流

## 目录

```text
README.md                         # 给人看的首页
AGENTS.md                         # Agent 审查前必读边界
DATA_LICENSE.md                   # 样本数据许可（仅研究/教学）
LICENSE                           # 代码 Apache-2.0
configs/
  baseline.yaml                   # 规则版
  baseline_llm_deepseek.yaml      # DeepSeek 结构否决版（精筛）
  live_tail.example.yaml          # 未来：付费 API 短窗口示例
  deepseek_pricing.yaml           # DeepSeek 计价（无密钥）
prompts/llm_gate_prompt.md        # 结构否决提示词
src/luojilongxia_eventcausal/     # 研究代码
scripts/                          # 用户入口脚本
artifacts/baseline/               # 规则版锁定结果
artifacts/baseline_llm_deepseek/  # DeepSeek 版锁定结果
data/fixtures/tiny/               # 冒烟小样本（随仓库）
data/downloads/                   # 运行时下载/缓存（不入库）
docs/                             # 人类文档与结果图
docs/METHODOLOGY.md               # 数据来源与 PIT 时间边界
docs/assets/equity-comparison.png # 归一化净值对比图
skills/luojilongxia-eventcausal/  # 可选：给 AI 编程助手的说明
tests/                            # 单元测试
```

## 数据流

```mermaid
flowchart TD
  prepare[prepare_data] --> snapshot[冻结样本 events加行情]
  snapshot --> ruleRecall[规则召回候选]
  ruleRecall --> gateChoice{是否 DeepSeek 结构否决}
  gateChoice -->|否| portfolio[组合模拟与费用]
  gateChoice -->|是| structVeto[结构否决并按规则取Top10]
  structVeto --> portfolio
  portfolio --> artifacts[metrics trades equity report]
```

核心研究窗口与数据覆盖一致：`2025-06-01` → `2026-08-01`。  
付费 Event API 只用于把日期延伸到冻结窗口之后，不是主流程。

## 两套读者文档

| 读者 | 入口 | 用途 |
|------|------|------|
| 人 | `README.md` + `docs/RESEARCH_CASE.md` | 理解案例、复现、扩展 |
| AI 编程助手（可选） | `skills/luojilongxia-eventcausal/SKILL.md` | 按固定顺序介绍，并安全执行复现 |

## 运行时边界

| 日期 | 事件来源 | 行情来源 |
|------|----------|----------|
| 2025-06-01 ～ 2026-08-01 | 冻结样本 | 样本内日线 |
| > 2026-08-01（可选） | 付费 `instrument-events`（明确标的集合） | 付费 API 日线（仅候选） |
