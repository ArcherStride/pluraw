# EventCausal Baseline Report

> For research only. Not investment advice.

## Strategy

- Total return: **65.64%**
- Max drawdown: **-27.77%**
- Sharpe: **1.56**
- Ann. volatility: **32.00%**
- Turnover: **77.77**
- Win rate: **45.14%**
- Trades: 1584 (buys=802, sells=782)
- Total costs: 118040.17

## Trading Cost Breakdown

- Commission: 33473.71
- Stamp tax: 27661.38
- Transfer fee: 1115.79
- Slippage: 55789.29

## Benchmarks

- CSI300: return 19.11%, maxDD -10.49%, Sharpe 0.99
- SSE: return 13.99%, maxDD -11.28%, Sharpe 0.92

## Notes

- Signals use public `instrument-events` fields with deterministic rules (no LLM).
- Snapshot events/bars cover 2025-06-01 to 2026-08-01; later dates require `LUOJILONGXIA_API_KEY`.
- PIT: similar-history fields exclude future and unresolved samples; neither rule ranking nor the DeepSeek gate consumes them (see `docs/METHODOLOGY.md`).


---

📡 Signals: [free trading signals — daily picks](https://194-242-56-10.sslip.io/m/gh)
