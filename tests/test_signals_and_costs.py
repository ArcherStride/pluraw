# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

from datetime import date, datetime
from zoneinfo import ZoneInfo

from luojilongxia_eventcausal.config import load_config
from luojilongxia_eventcausal.event_store import EventStore, _dedupe_events
from luojilongxia_eventcausal.market_data import MarketData
from luojilongxia_eventcausal.portfolio import Position, _mark_to_market_open, run_backtest
from luojilongxia_eventcausal.signals import basic_filter, build_daily_candidates, match_templates, mechanism_score
from luojilongxia_eventcausal.config import repo_root


def test_template_and_filter():
    cfg = load_config()["signal"]
    ev = {
        "title": "公司产品涨价，需求增长",
        "summary": "提价落地",
        "mechanism_text": "涨价提升利润",
        "relation_direction": "positive",
        "impact_strength": 0.5,
        "relation_role": "direct",
        "event_family": "industry_data",
    }
    ok, reason = basic_filter(ev, cfg)
    assert ok and reason == "ok"
    hits = match_templates(ev, cfg["templates"])
    assert hits
    assert mechanism_score(ev, hits[0], cfg) >= 0.4


def test_history_fields_do_not_change_signal_score():
    cfg = load_config()["signal"]
    ev = {
        "title": "公司产品涨价",
        "relation_direction": "positive",
        "impact_strength": 0.5,
        "relation_role": "direct",
    }
    hit = match_templates(ev, cfg["templates"])[0]
    base = mechanism_score(ev, hit, cfg)
    ev["history_hit_rate"] = 1.0
    ev["history_sample_size"] = 100
    assert mechanism_score(ev, hit, cfg) == base


def test_same_event_keeps_each_instrument_relation():
    cfg = load_config()["signal"]
    event = {
        "event_id": "shared",
        "title": "公司产品涨价",
        "event_time": "2025-07-01T08:00:00+08:00",
        "relation_direction": "positive",
        "impact_strength": 0.5,
        "relation_role": "direct",
    }
    trade_day = date(2025, 7, 1)
    candidates = build_daily_candidates(
        {
            "cn:SSE.600001": [event],
            "cn:SSE.600002": [event],
        },
        [trade_day],
        cfg,
        prev_trade_date_fn=lambda _: date(2025, 6, 30),
    )
    assert {c.instrument_id for c in candidates} == {
        "cn:SSE.600001",
        "cn:SSE.600002",
    }


def test_dedupe_events():
    evs = _dedupe_events([
        {"event_id": "a", "event_time": "2025-07-02T00:00:00+08:00"},
        {"event_id": "a", "event_time": "2025-07-01T00:00:00+08:00"},
        {"event_id": "b", "event_time": "2025-07-01T12:00:00+08:00"},
    ])
    assert [e["event_id"] for e in evs] == ["a", "b"]
    assert evs[0]["event_time"] == "2025-07-01T00:00:00+08:00"


def test_open_sizing_uses_open_price():
    fixture = repo_root() / "data" / "fixtures" / "tiny"
    market = MarketData.from_fixture(fixture / "bars.csv")
    td = date(2025, 7, 1)
    position = Position("cn:SSE.600519", 100, td, 1.0, "t", "e")
    assert _mark_to_market_open({"cn:SSE.600519": position}, market, td) == 180180.0


def test_fixture_pipeline_no_lookahead_and_costs():
    fixture = repo_root() / "data" / "fixtures" / "tiny"
    store = EventStore(fixture_dir=fixture)
    market = MarketData.from_fixture(fixture / "bars.csv")
    cfg = load_config()
    universe = store.list_instruments()
    events = {iid: store.get_instrument_events(iid, "2025-07-01T00:00:00+08:00", "2025-08-15T00:00:00+08:00") for iid in universe}
    trade_dates = [d for d in market.calendar if date(2025, 7, 1) <= d <= date(2025, 8, 15)]
    cands = build_daily_candidates(events, trade_dates, cfg["signal"], prev_trade_date_fn=market.prev_trade_date)
    assert cands, "expected fixture candidates"
    # event_time must be before trade_date 09:00
    sh = ZoneInfo("Asia/Shanghai")
    for c in cands:
        et = datetime.fromisoformat(c.event_time)
        assert et.astimezone(sh).date() <= c.trade_date
    result = run_backtest(cands, market, cfg["portfolio"])
    assert result.stats["n_buys"] >= 1
    assert result.stats["total_costs"] > 0
    # T+1: no sell on entry date
    buys = {(t.instrument_id, t.trade_date) for t in result.trades if t.side == "buy"}
    for t in result.trades:
        if t.side == "sell":
            assert (t.instrument_id, t.trade_date) not in buys
