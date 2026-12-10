# EventCausal Baseline Report

> For research only. Not investment advice.

## Strategy

- Total return: **69.41%**
- Max drawdown: **-20.48%**
- Sharpe: **1.62**
- Ann. volatility: **31.76%**
- Turnover: **76.23**
- Win rate: **45.55%**
- Trades: 1570 (buys=795, sells=775)
- Total costs: 113183.47

## Trading Cost Breakdown

- Commission: 32115.80
- Stamp tax: 26513.21
- Transfer fee: 1069.70
- Slippage: 53484.76

## DeepSeek LLM Gate Cost

- Model: deepseek-v4-flash
- Thinking: disabled
- API calls: 6665 (local cache hits: 0)
- Prompt tokens: 8771563 (cache hit=6644096, miss=2127467)
- Completion tokens: 835267 (reasoning=0)
- **Total LLM cost: ¥3.9309 CNY**
- Pricing (CNY / 1M tokens): hit=0.02, miss=1.0, output=2.0
- Audit files: `data/llm_usage.jsonl`, `data/llm_cost_summary.json`, `data/llm_io/`

## Benchmarks

- CSI300: return 19.11%, maxDD -10.49%, Sharpe 0.99
- SSE: return 13.99%, maxDD -11.28%, Sharpe 0.92

## Notes

- Rule recall is Top50/day; structural vetoes keep survivors in rule order and cap at Top10.
- Snapshot events/bars cover 2025-06-01 to 2026-08-01; later dates require `LUOJILONGXIA_API_KEY`.
- PIT: similar-history fields exclude future and unresolved samples; neither rule ranking nor the DeepSeek gate consumes them (see `docs/METHODOLOGY.md`).
- DeepSeek pricing lives in `configs/deepseek_pricing.yaml` (no API keys).


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
