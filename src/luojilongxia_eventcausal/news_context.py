"""Point-in-time title history used to judge whether an event is genuinely new."""

from __future__ import annotations

import re
from datetime import timedelta
from difflib import SequenceMatcher
from typing import Any

from .event_store import parse_dt
from .signals import Candidate


def _normalized_title(value: Any) -> str:
    return re.sub(r"\W+", "", str(value or "").lower(), flags=re.UNICODE)


def attach_novelty_context(
    candidates: list[Candidate],
    events_by_instrument: dict[str, list[dict[str, Any]]],
    *,
    lookback_days: int = 30,
    max_recent_titles: int = 3,
) -> list[Candidate]:
    for candidate in candidates:
        current_time = parse_dt(candidate.event_time)
        current_title = _normalized_title((candidate.evidence or {}).get("title"))
        if current_time is None or not current_title:
            context = {"available": False, "recent_similar_titles": []}
        else:
            cutoff = current_time - timedelta(days=lookback_days)
            similar: list[tuple[float, str, str]] = []
            exact_count = 0
            for event in events_by_instrument.get(candidate.instrument_id, []):
                event_time = parse_dt(event.get("event_time"))
                if event_time is None or not (cutoff <= event_time < current_time):
                    continue
                title = str(event.get("title") or "")
                normalized = _normalized_title(title)
                if not normalized:
                    continue
                score = SequenceMatcher(None, current_title, normalized).ratio()
                if normalized == current_title:
                    exact_count += 1
                similar.append((score, event_time.isoformat(), title))
            similar.sort(key=lambda row: row[0], reverse=True)
            context = {
                "available": True,
                "lookback_days": lookback_days,
                "exact_title_count": exact_count,
                "similar_title_count_80pct": sum(1 for score, _, _ in similar if score >= 0.8),
                "max_title_similarity": round(similar[0][0], 4) if similar else 0.0,
                "recent_similar_titles": [
                    {"similarity": round(score, 4), "event_time": event_time, "title": title}
                    for score, event_time, title in similar[:max_recent_titles]
                ],
            }
        candidate.evidence = {**(candidate.evidence or {}), "novelty_context": context}
    return candidates
