from __future__ import annotations

from datetime import date

import pandas as pd

from luojilongxia_eventcausal.llm_gate import GateJudgment, apply_gate, judgment_from_dict
from luojilongxia_eventcausal.market_context import build_market_context
from luojilongxia_eventcausal.market_data import MarketData
from luojilongxia_eventcausal.signals import Candidate


def _cand(eid: str = "e1", mech: float = 0.5) -> Candidate:
    return Candidate(
        trade_date=date(2025, 7, 2),
        instrument_id="cn:SSE.600519",
        event_id=eid,
        event_time="2025-07-01T18:00:00+08:00",
        template_id="product_price_hike",
        mechanism_score=mech,
        impact_strength=0.55,
        evidence={
            "title": "产品提价",
            "summary": "公司宣布主要产品提价10%",
            "relation_direction": "positive",
            "relation_role": "direct",
            "relation_reason": "直接受益于提价",
        },
        rank_score=mech,
    )


def test_judgment_pass_fail():
    cfg = {}
    good = judgment_from_dict(
        {
            "template_supported": "yes",
            "link_supported": "yes",
            "event_kind": "hard_fact",
            "has_new_fact_vs_recent": "yes",
            "stale_or_repeated": "no",
            "pre_event_already_moved": "no",
            "action": "keep",
            "mismatch_fields": [],
        }
    )
    assert good.passes(cfg)
    bad = judgment_from_dict(
        {
            "template_supported": "no",
            "link_supported": "yes",
            "event_kind": "theme",
            "has_new_fact_vs_recent": "no",
            "stale_or_repeated": "yes",
            "pre_event_already_moved": "yes",
            "action": "veto",
            "mismatch_fields": ["template_id"],
        }
    )
    assert not bad.passes(cfg)


def test_apply_gate_preserves_rule_order_and_caps():
    cfg = {
        "min_mechanism_for_trade": 0.45,
        "max_entries_after": 1,
    }
    c_low = _cand("e_low", 0.5)
    c_high = _cand("e_high", 0.55)
    c_high.instrument_id = "cn:SZSE.300750"

    def judge(c: Candidate) -> GateJudgment:
        return GateJudgment(
            template_supported="yes",
            link_supported="yes",
            event_kind="hard_fact",
            has_new_fact_vs_recent="yes",
            stale_or_repeated="no",
            pre_event_already_moved="no",
            action="keep",
            mismatch_fields=[],
        )

    out = apply_gate([c_low, c_high], cfg, judge)
    assert len(out) == 1
    assert out[0].event_id == "e_low"
    assert "gate" in (out[0].evidence or {})


def test_market_context_uses_only_bars_before_event():
    dates = pd.date_range("2025-05-01", periods=40, freq="B").date
    closes = [10 + 0.02 * i for i in range(34)] + [11, 11.5, 12, 12.8, 13.8, 99]
    frame = pd.DataFrame(
        {
            "instrument_id": "cn:SSE.600519",
            "trade_date": dates,
            "open": closes,
            "high": closes,
            "low": closes,
            "close": closes,
            "pre_close": closes,
            "volume": 1000,
            "suspended": False,
            "limit_up": [x * 1.1 for x in closes],
            "limit_down": [x * 0.9 for x in closes],
        }
    )
    candidate = _cand()
    candidate.trade_date = dates[-1]
    context = build_market_context(MarketData(frame), candidate)
    assert context["as_of_date"] == dates[-2].isoformat()
    assert context["significant_pre_event_rise"] is True
    assert context["return_5d_pct"] < 100
