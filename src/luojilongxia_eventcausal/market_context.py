# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""Pre-event market features for the LLM gate.

Every feature uses bars strictly before Candidate.trade_date, so a strategy
that buys at that day's open cannot see its own fill price or later prices.
"""

from __future__ import annotations

from typing import Any

import numpy as np

from .market_data import MarketData
from .signals import Candidate


def _round(value: float | None) -> float | None:
    return None if value is None or not np.isfinite(value) else round(float(value), 4)


def _return_pct(closes: np.ndarray, days: int) -> float | None:
    if len(closes) <= days or closes[-days - 1] <= 0:
        return None
    return 100.0 * (float(closes[-1]) / float(closes[-days - 1]) - 1.0)


def _log_slope_pct_per_day(closes: np.ndarray) -> float | None:
    if len(closes) < 5 or np.any(closes <= 0):
        return None
    slope = np.polyfit(np.arange(len(closes), dtype=float), np.log(closes), 1)[0]
    return 100.0 * float(np.expm1(slope))


def build_market_context(
    market: MarketData,
    candidate: Candidate,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute point-in-time price/volume context before the candidate session."""
    cfg = cfg or {}
    bars = market.bars(candidate.instrument_id)
    hist = bars[bars["trade_date"] < candidate.trade_date].tail(90)
    if hist.empty:
        return {"available": False, "as_of_date": None}

    closes = hist["close"].astype(float).to_numpy()
    volumes = hist["volume"].astype(float).to_numpy()
    recent_slope = _log_slope_pct_per_day(closes[-5:]) if len(closes) >= 5 else None
    prior_slope = _log_slope_pct_per_day(closes[-10:-5]) if len(closes) >= 10 else None
    slope_change = (
        recent_slope - prior_slope
        if recent_slope is not None and prior_slope is not None
        else None
    )
    return_5d = _return_pct(closes, 5)

    reference = np.array([], dtype=float)
    if len(closes) >= 30:
        older = closes[:-5]
        reference = 100.0 * (older[5:] / older[:-5] - 1.0)
        reference = reference[np.isfinite(reference)][-60:]
    return_5d_zscore = None
    if return_5d is not None and len(reference) >= 20 and float(reference.std()) > 0:
        return_5d_zscore = (return_5d - float(reference.mean())) / float(reference.std())

    volume_ratio = None
    if len(volumes) >= 25 and float(volumes[-25:-5].mean()) > 0:
        volume_ratio = float(volumes[-5:].mean() / volumes[-25:-5].mean())

    distance_to_high = None
    if len(closes) >= 20 and float(closes[-20:].max()) > 0:
        distance_to_high = 100.0 * (float(closes[-1]) / float(closes[-20:].max()) - 1.0)

    significant = bool(
        return_5d is not None
        and recent_slope is not None
        and slope_change is not None
        and return_5d_zscore is not None
        and return_5d >= float(cfg.get("significant_return_5d_pct", 5.0))
        and recent_slope >= float(cfg.get("significant_slope_pct_per_day", 0.8))
        and slope_change >= float(cfg.get("significant_slope_change_pct_per_day", 0.5))
        and return_5d_zscore >= float(cfg.get("significant_return_zscore", 1.5))
    )

    if significant:
        regime = "significant_accelerating_rise"
    elif recent_slope is not None and slope_change is not None and recent_slope > 0 and slope_change > 0:
        regime = "accelerating_rise"
    elif recent_slope is not None and recent_slope > 0:
        regime = "steady_rise"
    else:
        regime = "flat_or_falling"

    return {
        "available": True,
        "as_of_date": hist.iloc[-1]["trade_date"].isoformat(),
        "bars_used": int(len(hist)),
        "return_1d_pct": _round(_return_pct(closes, 1)),
        "return_3d_pct": _round(_return_pct(closes, 3)),
        "return_5d_pct": _round(return_5d),
        "return_10d_pct": _round(_return_pct(closes, 10)),
        "return_20d_pct": _round(_return_pct(closes, 20)),
        "recent_5d_slope_pct_per_day": _round(recent_slope),
        "prior_5d_slope_pct_per_day": _round(prior_slope),
        "slope_change_pct_per_day": _round(slope_change),
        "return_5d_zscore": _round(return_5d_zscore),
        "volume_ratio_5d_vs_prior20d": _round(volume_ratio),
        "distance_to_20d_high_pct": _round(distance_to_high),
        "trend_regime": regime,
        "significant_pre_event_rise": significant,
    }


def attach_market_context(
    candidates: list[Candidate],
    market: MarketData,
    cfg: dict[str, Any] | None = None,
) -> list[Candidate]:
    for candidate in candidates:
        candidate.evidence = {
            **(candidate.evidence or {}),
            "market_context": build_market_context(market, candidate, cfg),
        }
    return candidates
