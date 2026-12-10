---
name: luojilongxia-eventcausal
description: >-
  Run auditable A-share event-driven research with luojilongxia instrument-events
  (frozen snapshot 2025-06-01 to 2026-08-01). Use when introducing the EventCausal
  research case to a user, reproducing the rule baseline, explaining the DeepSeek
  structural veto, or optionally extending post-cutoff studies.
---

# LuoJiLongXia EventCausal Research

## How to introduce this repo to a human (required order)

When the user asks what this repository is, or before helping them run it, explain in this order using plain language:

1. **从新闻直觉到可验证研究**：先用一句话和例子说明案例在做什么；强调这是启发，不是唯一方法，也不是投资建议。
2. **先给结果**：展示 2025-06-01→2026-08-01 的规则版 / DeepSeek 结构否决版 / 上证对照，并声明历史不代表未来。
3. **三个快速开始方案**：只看结果、小样本试跑、下载离线数据包复现规则版。
4. **鼓励问 Agent**：用户可直接问数据、策略、结果，或用这份数据构建/融入自己的策略；本案例只是启发。
5. **逻辑龙虾事件 API 在做什么**：公开信息 → 结构化事件；本仓库用离线样本做研究示范。
6. **离线数据包是什么**：约 91MB；5600 只 A 股；154738 条事件×标的关联记录；同窗口日线；下载后可离线复现。
7. **两套策略差异**：规则版是对照组；DeepSeek 只做结构否决，不预测涨跌、不重排、不另定买卖规则。
8. **未来扩展（可选）**：只有要把窗口延长到 2026-08-01 之后时，才需要购买 Event API。

Never claim statistical causality. Never present backtest returns as future performance. Never hardcode API keys.

## Facts agents must preserve

1. Published backtests use the frozen, per-instrument `instrument-events` shape.
   `recent-events` is optional discovery/probing and is not a backtest input.
2. Keep one row per `(event_id, instrument_id)`. A shared event may legitimately
   produce candidates for multiple stocks, each with its own relation fields.
3. The study is point-in-time: first-seen event time, event-time text enrichment,
   fixed model with a May 2025 training-data cutoff, and pre-event market context.
   Historical fields include only earlier similar events with completed horizons;
   future and unresolved samples are excluded. The rule baseline does not use
   those fields or query-window importance flags for filtering or ranking.
4. This is a fixed-rule reproducibility example, not a parameter search,
   out-of-sample claim, or production trading system.

## When to use

- Introduce / reproduce the public EventCausal research case
- Compare rule-only vs DeepSeek structural veto
- Optionally extend studies past the frozen cutoff with a purchased API key
- Help the user design a new study config without overwriting locked artifacts

## Quick start

```bash
cd /path/to/luojilongxia-eventcausal-research
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
PYTHONPATH=src python scripts/prepare_data.py
PYTHONPATH=src python scripts/run_baseline.py --fixture --out artifacts/baseline_fixture
PYTHONPATH=src python scripts/run_baseline.py --out artifacts/baseline_recheck
```

This skill folder is optional documentation for AI coding assistants.  
Do **not** require copying it into any editor-specific directory.

## Data rules

1. **2025-06-01 to 2026-08-01**: frozen snapshot via `prepare_data.py` (GitHub Release + SHA256).
2. **> 2026-08-01** (optional future path): live API with `LUOJILONGXIA_API_KEY`.
3. Sample license: research/teaching only — no commercial use, no redistribution (`DATA_LICENSE.md`).
4. Never mention or invent third-party market-data vendor names. Public paths are frozen sample + official luojilongxia API only.
5. Dedupe by `(event_id, instrument_id)` across stocks; only dedupe by `event_id`
   inside one instrument's own event list.
6. If the GitHub repo is still private, anonymous Release download may fail; use authenticated `gh release download` or manual placement under `data/downloads/`.

## Baseline workflow checklist

```text
Task Progress:
- [ ] prepare_data (snapshot present + sha256 ok)
- [ ] run_baseline into a new out dir (do not overwrite artifacts/baseline without --force)
- [ ] optional: show locked DeepSeek results; only re-run with DEEPSEEK_API_KEY into a new out dir
- [ ] verify metrics.json + trades.csv + daily_equity.csv
- [ ] for a new study: copy config -> configs/my_study.yaml, out -> artifacts/my_study
```

```bash
PYTHONPATH=src python scripts/prepare_data.py
PYTHONPATH=src python scripts/run_baseline.py --out artifacts/baseline_recheck

# View locked DeepSeek report (no key)
# cat artifacts/baseline_llm_deepseek/report.md

# Recompute structural veto (BYO DeepSeek key — never embed a key)
export DEEPSEEK_API_KEY=sk-...
PYTHONPATH=src python scripts/run_llm_deepseek.py --out artifacts/baseline_llm_recheck
```

Expected locked window: **2025-06-01 → 2026-08-01**.  
Rough rule baseline: about +65.64% total return, Sharpe ~1.56, ~1584 trades.

## Research constraints

- Excess return in docs is total-return difference vs index, not statistical alpha.
- Read `docs/METHODOLOGY.md` before making any look-ahead/PIT claim.
- Do not overwrite `artifacts/baseline/` or `artifacts/baseline_llm_deepseek/` unless the user explicitly asks with `--force`.
