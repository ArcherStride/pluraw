# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""End-to-end research pipeline."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

from .config import SNAPSHOT_CUTOFF, load_config, repo_root
from .event_store import EventStore, _dedupe_events, parse_dt, to_shanghai_date
from .market_data import (
    BENCHMARK_IDS,
    MarketData,
    default_market_parquet,
    download_luojilongxia_bars,
    sample_market_parquet,
    synthesize_index_from_universe,
)
from .llm_gate import run_deepseek_gate
from .market_context import attach_market_context
from .metrics import compute_metrics, write_artifacts
from .news_context import attach_novelty_context
from .portfolio import run_backtest
from .signals import Candidate, build_daily_candidates


def prepare_data(*, use_fixture: bool = False, download_market: bool = False) -> dict[str, Any]:
    if use_fixture:
        fixture = repo_root() / "data" / "fixtures" / "tiny"
        store = EventStore(fixture_dir=fixture)
        root = store.ensure_snapshot(allow_download=False)
        market_path = fixture / "bars.csv"
        return {
            "events_root": str(root),
            "market_path": str(market_path),
            "mode": "fixture",
        }

    store = EventStore()
    root = store.ensure_snapshot(allow_download=True)
    instruments = store.list_instruments()
    market_path = default_market_parquet()
    info: dict[str, Any] = {
        "events_root": str(root),
        "n_instruments": len(instruments),
        "market_path": str(market_path),
        "market_source": "sample" if market_path == sample_market_parquet() and market_path.exists() else "api_cache",
        "mode": "snapshot",
    }
    if download_market:
        # Only fill API cache when frozen sample market is absent.
        if not sample_market_parquet().exists() and not market_path.exists():
            sample = instruments[:50]
            download_luojilongxia_bars(sample, "2025-05-01", SNAPSHOT_CUTOFF, market_path)
        info["market_ready"] = default_market_parquet().exists()
        info["market_path"] = str(default_market_parquet())
    return info


def run_study(
    config_path: str | Path | None = None,
    *,
    out_dir: str | Path | None = None,
    use_fixture: bool = False,
    instruments: list[str] | None = None,
) -> dict[str, Any]:
    cfg = load_config(config_path)
    study = cfg.get("study") or {}
    start = str(study.get("start_date", "2025-06-01"))
    end = str(study.get("end_date", "2026-08-01"))
    start_dt = parse_dt(start + "T00:00:00+08:00")
    end_dt = parse_dt(end + "T23:59:59+08:00")
    assert start_dt and end_dt

    if use_fixture or study.get("use_fixture"):
        fixture = repo_root() / "data" / "fixtures" / "tiny"
        store = EventStore(fixture_dir=fixture)
        market = MarketData.from_fixture(fixture / "bars.csv")
        universe = instruments or store.list_instruments()
        # Clamp to fixture calendar for smoke runs.
        start = str(market.calendar[0])
        end = str(market.calendar[-1])
        start_dt = parse_dt(start + "T00:00:00+08:00")
        end_dt = parse_dt(end + "T23:59:59+08:00")
        assert start_dt and end_dt
    else:
        store = EventStore()
        store.ensure_snapshot(allow_download=True)
        universe = instruments or store.list_instruments()
        market_path = Path(study.get("market_path") or default_market_parquet())
        if not market_path.exists():
            print("[pipeline] market bars missing; downloading index calendar/benchmarks via API")
            api_cache = repo_root() / "data" / "downloads" / "market_bars.parquet"
            download_luojilongxia_bars([], start, end, api_cache, include_indexes=True)
            market_path = api_cache
        print(f"[pipeline] market_path={market_path}")
        market = MarketData.from_parquet(market_path)

    # Limit universe optionally
    max_universe = study.get("max_universe")
    if max_universe:
        universe = universe[: int(max_universe)]

    events_by_instrument: dict[str, list[dict]] = {iid: [] for iid in universe}
    universe_set = set(universe)
    # Snapshot and post-cutoff research share the instrument-events row shape.
    for iid, ev in store.iter_snapshot_events(start_dt, min(end_dt, store._cutoff_end), instruments=universe_set):
        events_by_instrument.setdefault(iid, []).append(ev)
    if end_dt > store._cutoff_end:
        if not max_universe and instruments is None:
            raise ValueError(
                "post-cutoff research requires study.max_universe or an explicit instruments list"
            )
        live_map = store.fetch_live_events_by_instrument(
            store._cutoff_end,
            end_dt,
            instruments=universe_set,
        )
        for iid, live in live_map.items():
            if universe_set and iid not in universe_set and max_universe:
                continue
            events_by_instrument.setdefault(iid, []).extend(live)
    # drop empties for speed later
    events_by_instrument = {k: _dedupe_events(v) for k, v in events_by_instrument.items() if v}

    start_d = to_shanghai_date(start_dt)
    end_d = to_shanghai_date(end_dt)
    trade_dates = [d for d in market.calendar if start_d <= d <= end_d]
    print(f"[pipeline] scanning signals on {len(trade_dates)} trade days, {len(events_by_instrument)} names with events")
    candidates = build_daily_candidates(
        events_by_instrument,
        trade_dates,
        cfg.get("signal") or {},
        prev_trade_date_fn=market.prev_trade_date,
    )
    print(f"[pipeline] rule-recall candidates={len(candidates)}")
    out = Path(out_dir) if out_dir else (repo_root() / "artifacts" / "baseline")
    if str((cfg.get("gate") or {}).get("mode") or "none").lower() == "deepseek":
        attach_novelty_context(candidates, events_by_instrument)
        attach_market_context(candidates, market, (cfg.get("gate") or {}).get("market_context"))
    candidates = apply_optional_gate(candidates, cfg.get("gate") or {}, usage_dir=out / "data")
    print(f"[pipeline] selected {len(candidates)} daily candidates after gate")

    # Autofetch bars only when missing (post-cutoff window or incomplete sample).
    needed = sorted({c.instrument_id for c in candidates})
    still_missing = [iid for iid in needed if market.bars(iid).empty]
    end_beyond_sample = end > SNAPSHOT_CUTOFF
    if still_missing and (use_fixture is False) and study.get("autofetch_missing_bars", True):
        if end_beyond_sample or not sample_market_parquet().exists():
            print(f"[pipeline] downloading bars via API for {len(still_missing)} candidate instruments")
            path = repo_root() / "data" / "downloads" / "market_bars.parquet"
            download_luojilongxia_bars(
                still_missing,
                start,
                end,
                path,
                include_indexes=False,
            )
            # Merge sample + API cache when both exist.
            frames = [pd.read_parquet(path)]
            sample_path = sample_market_parquet()
            if sample_path.exists() and path.resolve() != sample_path.resolve():
                frames.append(pd.read_parquet(sample_path))
            merged = pd.concat(frames, ignore_index=True).drop_duplicates(
                ["instrument_id", "trade_date"], keep="last"
            )
            path.parent.mkdir(parents=True, exist_ok=True)
            merged.to_parquet(path, index=False)
            market = MarketData(merged)
        else:
            print(
                f"[pipeline] {len(still_missing)} candidates lack bars in sample; "
                "skip autofetch inside frozen window (set autofetch_missing_bars + API key to force)"
            )

    for idx_id in BENCHMARK_IDS:
        if market.bars(idx_id).empty:
            # fixture / legacy id fallback
            legacy = {
                "cn:idx.000001": "index:SSE.000001",
                "cn:idx.000300": "index:SSE.000300",
            }.get(idx_id)
            if legacy and not market.bars(legacy).empty:
                continue
            members = [i for i in needed if not market.bars(i).empty][:20]
            if members:
                market = synthesize_index_from_universe(market, idx_id, members)

    result = run_backtest(candidates, market, cfg.get("portfolio") or {})
    def _bench(name_ids: tuple[str, ...]):
        if not trade_dates:
            return None
        for iid in name_ids:
            s = market.index_returns(iid, trade_dates[0], trade_dates[-1])
            if s is not None and not s.empty:
                return s
        return None

    bench = {
        "SSE": _bench(("cn:idx.000001", "index:SSE.000001")),
        "CSI300": _bench(("cn:idx.000300", "index:SSE.000300")),
    }
    metrics = compute_metrics(result, benchmark_returns={k: v for k, v in bench.items() if v is not None and not v.empty})

    llm_cost = None
    cost_path = out / "data" / "llm_cost_summary.json"
    if cost_path.exists():
        llm_cost = json.loads(cost_path.read_text(encoding="utf-8"))
    write_artifacts(
        out,
        config=cfg,
        metrics=metrics,
        result=result,
        extra_meta={
            "n_candidates": len(candidates),
            "n_instruments_scanned": len(universe),
            "start": start,
            "end": end,
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "llm_cost": llm_cost,
        },
    )
    # also dump candidates for audit
    cand_rows = [
        {
            "trade_date": c.trade_date.isoformat(),
            "instrument_id": c.instrument_id,
            "event_id": c.event_id,
            "template_id": c.template_id,
            "mechanism_score": c.mechanism_score,
            "impact_strength": c.impact_strength,
            "rank_score": c.rank_score,
            "evidence": c.evidence,
        }
        for c in candidates
    ]
    (out / "candidates.json").write_text(json.dumps(cand_rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[pipeline] wrote artifacts to {out}")
    print(json.dumps({k: metrics[k] for k in ("total_return", "max_drawdown", "sharpe", "n_trades", "total_costs") if k in metrics}, indent=2))
    return {"out_dir": str(out), "metrics": metrics, "n_candidates": len(candidates)}


def apply_optional_gate(
    candidates: list[Candidate],
    gate_cfg: dict[str, Any],
    *,
    usage_dir: Path | None = None,
) -> list[Candidate]:
    mode = str((gate_cfg or {}).get("mode") or "none").lower()
    if mode in {"", "none", "off", "rule_only"}:
        return candidates
    if mode == "deepseek":
        print("[pipeline] applying DeepSeek LLM gate (user-provided DEEPSEEK_API_KEY)")
        return run_deepseek_gate(candidates, gate_cfg, usage_dir=usage_dir)
    raise ValueError(f"unsupported gate.mode={mode!r}; use none|deepseek")


def collect_rule_candidates(
    config_path: str | Path | None = None,
    *,
    use_fixture: bool = False,
) -> tuple[list[Candidate], dict[str, Any]]:
    """Build rule-recall candidates only (no gate / no backtest)."""
    cfg = load_config(config_path)
    study = cfg.get("study") or {}
    start = str(study.get("start_date", "2025-06-01"))
    end = str(study.get("end_date", "2026-08-01"))
    start_dt = parse_dt(start + "T00:00:00+08:00")
    end_dt = parse_dt(end + "T23:59:59+08:00")
    assert start_dt and end_dt

    if use_fixture or study.get("use_fixture"):
        fixture = repo_root() / "data" / "fixtures" / "tiny"
        store = EventStore(fixture_dir=fixture)
        market = MarketData.from_fixture(fixture / "bars.csv")
        universe = store.list_instruments()
        start = str(market.calendar[0])
        end = str(market.calendar[-1])
        start_dt = parse_dt(start + "T00:00:00+08:00")
        end_dt = parse_dt(end + "T23:59:59+08:00")
        assert start_dt and end_dt
    else:
        store = EventStore()
        store.ensure_snapshot(allow_download=True)
        universe = store.list_instruments()
        market_path = Path(study.get("market_path") or default_market_parquet())
        if not market_path.exists():
            raise FileNotFoundError(f"market bars missing: {market_path}")
        market = MarketData.from_parquet(market_path)

    max_universe = study.get("max_universe")
    if max_universe:
        universe = universe[: int(max_universe)]
    events_by_instrument: dict[str, list[dict]] = {iid: [] for iid in universe}
    universe_set = set(universe)
    for iid, ev in store.iter_snapshot_events(start_dt, min(end_dt, store._cutoff_end), instruments=universe_set):
        events_by_instrument.setdefault(iid, []).append(ev)
    if end_dt > store._cutoff_end:
        if not max_universe:
            raise ValueError("post-cutoff research requires study.max_universe")
        live_map = store.fetch_live_events_by_instrument(
            store._cutoff_end,
            end_dt,
            instruments=universe_set,
        )
        for iid, live in live_map.items():
            if universe_set and iid not in universe_set and max_universe:
                continue
            events_by_instrument.setdefault(iid, []).extend(live)
    events_by_instrument = {k: _dedupe_events(v) for k, v in events_by_instrument.items() if v}
    start_d = to_shanghai_date(start_dt)
    end_d = to_shanghai_date(end_dt)
    trade_dates = [d for d in market.calendar if start_d <= d <= end_d]
    candidates = build_daily_candidates(
        events_by_instrument,
        trade_dates,
        cfg.get("signal") or {},
        prev_trade_date_fn=market.prev_trade_date,
    )
    if str((cfg.get("gate") or {}).get("mode") or "none").lower() == "deepseek":
        attach_novelty_context(candidates, events_by_instrument)
        attach_market_context(candidates, market, (cfg.get("gate") or {}).get("market_context"))
    return candidates, cfg
