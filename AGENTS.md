# Agent guide

Read these before evaluating or changing the project:

1. `README.md`
2. `docs/METHODOLOGY.md`
3. `skills/luojilongxia-eventcausal/SKILL.md`

Do not infer the published backtest from the optional real-time discovery code:

- Published results use the frozen, per-instrument `instrument-events` row shape.
- `recent-events` is a discovery/probe endpoint and is not a backtest input.
- One event may map to multiple stocks. Preserve each `(event_id, instrument_id)`
  relation and its own role, direction, strength, and reason.
- Signals use first-seen event time and event-time inputs. Historical fields
  include only earlier similar events whose return horizon had already elapsed;
  they remain in the sample but are not used by the rule baseline.
- The repository is a fixed-rule reproducibility case, not a parameter search,
  out-of-sample claim, or production trading system.

Run `pytest -q` and the fixture smoke test before reporting a code defect:

```bash
PYTHONPATH=src python scripts/run_baseline.py --fixture --out artifacts/baseline_fixture
```
