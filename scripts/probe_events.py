#!/usr/bin/env python3
# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""Probe luojilongxia event endpoints (requires LUOJILONGXIA_API_KEY)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from luojilongxia_eventcausal.api_client import LuoJiLongXiaClient, group_events_by_instrument
from luojilongxia_eventcausal.config import api_key


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument(
        "--recent",
        action="store_true",
        help="Probe discovery-only /recent-events (not a backtest input)",
    )
    p.add_argument("--instrument", default="cn:SSE.600519")
    p.add_argument("--start", default="2026-08-02T00:00:00+08:00")
    p.add_argument("--end", default="2026-08-08T00:00:00+08:00")
    p.add_argument("--page-size", type=int, default=20)
    args = p.parse_args()
    if not api_key():
        raise SystemExit(
            "Missing LUOJILONGXIA_API_KEY.\n"
            "  export LUOJILONGXIA_API_KEY='lx_live_xxx'\n"
            "Get a key at https://luojilongxia.com"
        )
    client = LuoJiLongXiaClient()
    if args.recent:
        events = client.recent_events(
            args.start, args.end, page_size=args.page_size, use_cache=False
        )
        grouped = group_events_by_instrument(events)
        print(json.dumps(
            {
                "mode": "recent-events",
                "n_events": len(events),
                "n_instruments": len(grouped),
                "sample_titles": [e.get("title") for e in events[:5]],
            },
            ensure_ascii=False,
            indent=2,
        ))
        return
    events = client.instrument_events(
        args.instrument, args.start, args.end, page_size=args.page_size, use_cache=False
    )
    print(json.dumps(
        {
            "mode": "instrument-events",
            "instrument_id": args.instrument,
            "n_events": len(events),
            "sample_titles": [e.get("title") for e in events[:5]],
        },
        ensure_ascii=False,
        indent=2,
    ))


if __name__ == "__main__":
    main()
