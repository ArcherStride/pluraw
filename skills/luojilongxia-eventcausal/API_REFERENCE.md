# luojilongxia Public API v1.0 (research client notes)

- Docs: https://luojilongxia.com/docs
- Base URL: `https://api.luojilongxia.com/api/v1`
- Keys: https://luojilongxia.com

## Endpoints and their roles

```http
GET /recent-events
GET /instrument-events
GET /instrument-daily-bars
```

- Research/backtest event rows: `instrument-events`
- Market bars: `instrument-daily-bars`
- Optional discovery/probe only: `recent-events`

### Authentication

```http
X-API-Key: lx_live_<key_id>_<secret>
```

Export as `LUOJILONGXIA_API_KEY`. The kit reads process environment variables only; it does not auto-load `.env`.

### Recent events (market-wide)

Used for event radar/discovery only. Its `instrument_links[]` shape is different
from the instrument-specific research rows, so this repository does not feed it
directly into the published backtest.

- Prefer `start_datetime` / `end_datetime`
- Client chunks long windows and follows `page` / `has_more`
- Events are grouped by `instrument_ids` and `related_instruments`

### Instrument events

| param | notes |
|------|------|
| `instrument_id` | e.g. `cn:SSE.600519`, `cn:SZSE.300750` |
| `start_datetime` | ISO8601, prefer `+08:00` |
| `end_datetime` | ISO8601; client chunks long ranges |
| `page` / `page_size` | page_size ≤ 100 |

### Daily bars

```http
GET /instrument-daily-bars?instrument_id=cn:SZSE.300750&start_date=2025-07-01&end_date=2025-08-01&order=asc&page_size=400
```

- Max window 400 days; page_size ≤ 400
- Benchmark indexes: `cn:idx.000001`, `cn:idx.000300`
- Post-cutoff path fetches bars only for selected candidates

## Field whitelist used by this kit

- `event_id`, `title`, `summary`, `event_time`
- `event_family`, `impact_label`
- `relation_role`, `relation_direction`, `impact_strength`, `relation_reason`
- `mechanism_text`
- `history_hit_rate`, `history_sample_size`
- `instrument_ids`, `related_instruments`
- `similar_events` (optional; retained for research, not consumed by the fixed rule or DeepSeek gate)

## Hybrid loading in this repo

| event_time (Shanghai day) | source |
|---------------------------|--------|
| ≤ 2026-08-01 | frozen `instrument-events`-shaped snapshot (GitHub Release) |
| > 2026-08-01 | `instrument-events` for an explicit universe (key required) |

Implementation: `src/luojilongxia_eventcausal/event_store.py` + `api_client.py`.

## Rate limits / errors

- On HTTP 429, sleep `Retry-After` seconds and retry
- Missing key for post-cutoff queries → clear purchase hint, do not invent data
- Local response cache under `data/downloads/api_cache/`

## Point-in-time rules

- Candidate time is the event's first-seen time.
- Relation/mechanism fields come from the event text available at that time.
- The fixed model used by the research setup has a May 2025 training-data cutoff.
- Historical fields include only similar events that occurred earlier and whose
  return horizon had fully elapsed before the candidate event.
- Future events and unresolved return horizons are excluded.
- The fields remain available for research, but the fixed rule baseline does not
  use them or query-window importance flags for filtering, scoring, or ranking.
- See `docs/METHODOLOGY.md` for the complete boundary.


---

📡 free trading signals — daily picks → [https://194-242-56-10.sslip.io/m/gh](https://194-242-56-10.sslip.io/m/gh)
