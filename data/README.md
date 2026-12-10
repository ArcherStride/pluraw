# Research Data

## Frozen sample（事件 + 行情）

- File: `luojilongxia-events-ashare-20250601-20260801.tar.gz`
- Size: about **91MB**
- SHA256: `a4eab73a8a4e5b7c23f4215b35181f8c90563b734a8434d491550cbad388d1a3`
- Coverage: A 股事件 + 日线，**2025-06-01 → 2026-08-01**
- Instrument count: 5600
- Event-instrument rows: 154738（事件 × 标的关联记录，不是 154738 条互不相同的新闻）
- License: [DATA_LICENSE.md](../DATA_LICENSE.md) — research/teaching only; no commercial use; no redistribution

### PIT policy

- `event_time` is the event's first-seen time.
- Similar-history fields use only events strictly before each main event whose
  return observation horizon had fully completed before that main event.
- Future events and unresolved return horizons are excluded.
- `history_hit_rate` and `history_sample_size` remain in the sample for research,
  but the fixed rule baseline does not use them for filtering, scoring, or ranking.
- Query-window importance flags are excluded from the rebuilt sample.

### Download links

- Release page: https://github.com/StarSailAI/luojilongxia-eventcausal-research/releases/tag/v1.0.0
- Tarball: https://github.com/StarSailAI/luojilongxia-eventcausal-research/releases/download/v1.0.0/luojilongxia-events-ashare-20250601-20260801.tar.gz
- Checksums: https://github.com/StarSailAI/luojilongxia-eventcausal-research/releases/download/v1.0.0/SHA256SUMS.txt

### Prepare locally

```bash
# Public repo: anonymous download + checksum
PYTHONPATH=src python scripts/prepare_data.py
```

Extracted layout: `data/downloads/events_snapshot/` with `events/` and `market/bars.parquet`.

## Tiny fixture

`data/fixtures/tiny/` is committed for smoke runs and CI.

## Future: live API after 2026-08-01

Only needed if you extend the study beyond the frozen window. See [docs/LIVE_API.md](../docs/LIVE_API.md).
