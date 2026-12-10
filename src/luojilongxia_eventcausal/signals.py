"""Auditable rule-based EventCausal signal generation."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from .event_store import parse_dt, to_shanghai_date

SHANGHAI = ZoneInfo("Asia/Shanghai")

RISK_FAMILIES = {
    "risk", "litigation", "scandal", "penalty", "default", "delist",
    "监管处罚", "诉讼", "违规", "爆雷",
}
HEAT_ONLY = {"热度", "heat", " buzz", "舆情热度"}


@dataclass
class TemplateHit:
    template_id: str
    score: float
    matched_terms: list[str] = field(default_factory=list)


@dataclass
class Candidate:
    trade_date: date
    instrument_id: str
    event_id: str
    event_time: str
    template_id: str
    mechanism_score: float
    impact_strength: float
    evidence: dict[str, Any]
    rank_score: float


def _text_blob(event: dict[str, Any]) -> str:
    parts = [
        str(event.get("title") or ""),
        str(event.get("summary") or ""),
        str(event.get("mechanism_text") or ""),
        str(event.get("relation_reason") or event.get("link_reason") or ""),
        str(event.get("impact_label") or ""),
        str(event.get("event_family") or ""),
    ]
    return "\n".join(parts)


def match_templates(event: dict[str, Any], templates: list[dict[str, Any]]) -> list[TemplateHit]:
    text = _text_blob(event).lower()
    hits: list[TemplateHit] = []
    for tmpl in templates:
        terms = [str(t).lower() for t in (tmpl.get("keywords") or [])]
        matched = [t for t in terms if t and t in text]
        if not matched:
            continue
        base = float(tmpl.get("base_score", 0.35))
        bonus = min(0.35, 0.05 * len(matched))
        hits.append(
            TemplateHit(
                template_id=str(tmpl["id"]),
                score=min(1.0, base + bonus),
                matched_terms=matched[:8],
            )
        )
    hits.sort(key=lambda h: h.score, reverse=True)
    return hits


def mechanism_score(event: dict[str, Any], hit: TemplateHit, cfg: dict[str, Any]) -> float:
    score = hit.score
    strength = float(event.get("impact_strength") or 0.0)
    score += 0.15 * min(1.0, max(0.0, strength))
    # Keep history fields for research, but do not use query-window scores or
    # historical hit rates to filter, score, or rank this fixed-rule baseline.
    # hard evidence markers
    blob = _text_blob(event)
    hard_terms = cfg.get("hard_evidence_terms") or ["订单", "涨价", "扩产", "中标", "批复", "量产", "签约"]
    hard_hits = sum(1 for t in hard_terms if t in blob)
    score += min(0.12, 0.03 * hard_hits)
    # negatives
    neg_terms = cfg.get("negative_terms") or ["下调", "亏损", "减持", "调查", "违约", "召回", "造假"]
    neg_hits = sum(1 for t in neg_terms if t in blob)
    score -= min(0.25, 0.05 * neg_hits)
    return max(0.0, min(1.0, score))


def basic_filter(event: dict[str, Any], cfg: dict[str, Any]) -> tuple[bool, str]:
    direction = str(event.get("relation_direction") or event.get("direction") or "").lower()
    if direction not in set(cfg.get("allowed_directions") or ["positive", "bullish", "利多"]):
        # also accept Chinese
        if direction not in {"positive", "利多", "看多", "偏多"}:
            return False, "non_positive_direction"
    strength = float(event.get("impact_strength") or 0.0)
    min_strength = float(cfg.get("min_impact_strength", 0.3))
    if strength < min_strength:
        return False, "weak_impact"
    role = str(event.get("relation_role") or event.get("link_role") or "").lower()
    if role in {"weak", "unknown", ""} and cfg.get("require_clear_role", True):
        # allow direct/indirect/core/supporting
        if role not in {"direct", "indirect", "core", "supporting"}:
            return False, "unclear_role"
    family = str(event.get("event_family") or "").lower()
    for bad in RISK_FAMILIES:
        if bad.lower() in family or bad in str(event.get("title") or ""):
            return False, "risk_family"
    for heat in HEAT_ONLY:
        if heat.strip() and heat.lower() in family and strength < 0.5:
            return False, "heat_only"
    return True, "ok"


def in_premarket_window(event: dict[str, Any], trade_date: date, cfg: dict[str, Any]) -> bool:
    """Previous trade-day 15:00 to current day 09:00 (Shanghai). Caller passes trade_date."""
    et = parse_dt(event.get("event_time"))
    if et is None:
        return False
    local = et.astimezone(SHANGHAI)
    start_hour = int(cfg.get("premarket_start_hour", 15))
    end_hour = int(cfg.get("premarket_end_hour", 9))
    # window relative to trade_date: [trade_date-1 15:00, trade_date 09:00)
    # previous calendar day approximation; trading calendar refinement done by caller dates
    prev = trade_date - timedelta(days=1)
    start = datetime.combine(prev, time(start_hour, 0), tzinfo=SHANGHAI)
    end = datetime.combine(trade_date, time(end_hour, 0), tzinfo=SHANGHAI)
    return start <= local < end


def build_daily_candidates(
    events_by_instrument: dict[str, list[dict[str, Any]]],
    trade_dates: list[date],
    cfg: dict[str, Any],
    *,
    prev_trade_date_fn,
) -> list[Candidate]:
    templates = cfg.get("templates") or []
    min_mech = float(cfg.get("min_mechanism_score", 0.40))
    max_per_day = int(cfg.get("max_entries_per_day", 10))
    max_per_template = int(cfg.get("max_per_template_per_day", 3))

    start_hour = int(cfg.get("premarket_start_hour", 15))
    end_hour = int(cfg.get("premarket_end_hour", 9))

    # Map each event to the trade_date whose premarket window contains it.
    # Window: prev_trade 15:00 <= t < current_trade 09:00.
    trade_set = set(trade_dates)
    by_day: dict[date, list[tuple[str, dict[str, Any]]]] = {d: [] for d in trade_dates}
    for iid, evs in events_by_instrument.items():
        for ev in evs:
            et = parse_dt(ev.get("event_time"))
            if et is None:
                continue
            local = et.astimezone(SHANGHAI)
            local_date = local.date()
            # If event is before 09:00, it belongs to local_date session; else next trade day.
            if local.time() < time(end_hour, 0):
                td = local_date if local_date in trade_set else None
                if td is None:
                    # find next trade date >= local_date
                    for x in trade_dates:
                        if x >= local_date:
                            td = x
                            break
            else:
                td = None
                for x in trade_dates:
                    if x > local_date:
                        td = x
                        break
            if td is None:
                continue
            prev = prev_trade_date_fn(td)
            if prev is None:
                continue
            start = datetime.combine(prev, time(start_hour, 0), tzinfo=SHANGHAI)
            end = datetime.combine(td, time(end_hour, 0), tzinfo=SHANGHAI)
            if start <= local < end:
                by_day[td].append((iid, ev))

    out: list[Candidate] = []
    for td in trade_dates:
        day_cands: list[Candidate] = []
        seen_pairs: set[tuple[str, str]] = set()
        for iid, ev in by_day.get(td, []):
            ok, reason = basic_filter(ev, cfg)
            if not ok:
                continue
            hits = match_templates(ev, templates)
            if not hits:
                continue
            hit = hits[0]
            mech = mechanism_score(ev, hit, cfg)
            if mech < min_mech:
                continue
            eid = str(ev.get("event_id") or "")
            pair = (eid, iid)
            if eid and pair in seen_pairs:
                continue
            if eid:
                seen_pairs.add(pair)
            rank = mech + 0.05 * float(ev.get("impact_strength") or 0.0)
            day_cands.append(
                Candidate(
                    trade_date=td,
                    instrument_id=iid,
                    event_id=eid,
                    event_time=str(ev.get("event_time") or ""),
                    template_id=hit.template_id,
                    mechanism_score=mech,
                    impact_strength=float(ev.get("impact_strength") or 0.0),
                    evidence={
                        "matched_terms": hit.matched_terms,
                        "title": ev.get("title"),
                        "summary": ev.get("summary"),
                        "mechanism_text": ev.get("mechanism_text"),
                        "relation_reason": ev.get("relation_reason") or ev.get("link_reason"),
                        "relation_role": ev.get("relation_role") or ev.get("link_role"),
                        "relation_direction": ev.get("relation_direction") or ev.get("direction"),
                        "event_family": ev.get("event_family"),
                        "impact_label": ev.get("impact_label"),
                        "related_instruments": [
                            {
                                "instrument_id": x.get("instrument_id"),
                                "role": x.get("role"),
                                "direction": x.get("direction"),
                                "reason": x.get("reason"),
                            }
                            for x in (ev.get("related_instruments") or [])[:5]
                            if isinstance(x, dict)
                        ],
                        "filter": reason,
                    },
                    rank_score=rank,
                )
            )

        day_cands.sort(
            key=lambda c: (
                -c.rank_score,
                -c.impact_strength,
                c.event_id,
                c.instrument_id,
            )
        )
        selected: list[Candidate] = []
        template_counts: dict[str, int] = {}
        held_today: set[str] = set()
        for c in day_cands:
            if c.instrument_id in held_today:
                continue
            if template_counts.get(c.template_id, 0) >= max_per_template:
                continue
            selected.append(c)
            held_today.add(c.instrument_id)
            template_counts[c.template_id] = template_counts.get(c.template_id, 0) + 1
            if len(selected) >= max_per_day:
                break
        out.extend(selected)
    return out
