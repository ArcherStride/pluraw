# Designing a new EventCausal study

## 1. Copy a baseline config

```bash
cp configs/baseline.yaml configs/my_study.yaml
# or start from the gated case:
cp configs/baseline_llm_deepseek.yaml configs/my_gate_study.yaml
```

Edit only what you intend to test:

- `signal.templates` keywords / `base_score`
- `signal.min_impact_strength`, `min_mechanism_score`
- `portfolio` costs, hold days, EMA span, position caps
- `study.start_date` / `end_date`

## 2. Run into a fresh artifact directory

```bash
python scripts/run_study.py --config configs/my_study.yaml --out artifacts/my_study
```

Do **not** overwrite:

- `artifacts/baseline`
- `artifacts/baseline_llm_deepseek`

unless the user explicitly asks and passes `--force`.

Outputs:

- `metrics.json` — returns, drawdown, Sharpe, costs, benchmarks
- `trades.csv` — every buy/sell with fees
- `daily_equity.csv` — portfolio path
- `candidates.json` — auditable why each name was selected
- `config.lock.yaml` — frozen config copy
- `report.md` — human summary

Locked study window for the published case: **2025-06-01 → 2026-08-01**.

## 3. Compare fairly

Keep the same:

- event snapshot checksum
- market bars file
- date range
- cost model

Change one hypothesis at a time (e.g. only templates).

## 4. Optional: post-cutoff live research

Only needed after the frozen window. Probe the API first — cheap way to catch a
bad/missing key before spending a full study run:

```bash
export LUOJILONGXIA_API_KEY=...
PYTHONPATH=src python scripts/probe_events.py --instrument <INSTRUMENT_ID> --start <ISO8601> --end <ISO8601>
PYTHONPATH=src python scripts/probe_market.py --count 1
```

See `skills/luojilongxia-eventcausal/API_REFERENCE.md` and `docs/LIVE_API.md` for
error meanings (401/402/403/429).

Then run the study:

```bash
cp configs/live_tail.example.yaml configs/live_tail.yaml
# edit end_date and set max_universe explicitly
PYTHONPATH=src python scripts/run_study.py --config configs/live_tail.yaml --out artifacts/live_tail
```

The research path uses `instrument-events` for the explicit universe, matching
the frozen sample row shape. `recent-events` is discovery-only.

## 5. DeepSeek Top50 structural gate

- Config: `configs/baseline_llm_deepseek.yaml`
- Prompt: `prompts/llm_gate_prompt.md`
- Meaning: personalized structural deep-processing on frozen events; not a second trading system
- Viewing locked artifacts needs no key
- Recomputing requires user-provided `DEEPSEEK_API_KEY`
- Never embed third-party keys; never claim offline replay without a key

## 6. What not to claim

- Do not claim statistical causality
- Do not hide costs / limit-up skips / T+1
- Do not overwrite the published baseline artifacts for experiments
- Do not present this case as the only valid research method
