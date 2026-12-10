#!/usr/bin/env python3
"""Probe official luojilongxia daily bars API.

Usage:
  export LUOJILONGXIA_API_KEY='lx_live_xxx_xxx'
  PYTHONPATH=src python scripts/probe_market.py
  PYTHONPATH=src python scripts/probe_market.py --count 3 --start 2025-07-01 --end 2025-08-01
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from luojilongxia_eventcausal.api_client import LuoJiLongXiaClient
from luojilongxia_eventcausal.config import DEFAULT_API_BASE, api_key
from luojilongxia_eventcausal.market_data import MarketData, download_luojilongxia_bars


def main() -> None:
    p = argparse.ArgumentParser(description="Probe luojilongxia instrument-daily-bars")
    p.add_argument("--start", default="2025-07-01")
    p.add_argument("--end", default="2025-08-01")
    p.add_argument("--count", type=int, default=2, help="extra A-share names besides indexes")
    p.add_argument("--out", default="data/downloads/_market_probe.parquet")
    p.add_argument("--sleep", type=float, default=6.5, help="sleep between requests (rate limit)")
    args = p.parse_args()

    if not api_key():
        raise SystemExit(
            "Missing LUOJILONGXIA_API_KEY.\n"
            "  export LUOJILONGXIA_API_KEY='lx_live_xxx_xxx'\n"
            "Get a key at https://luojilongxia.com"
        )

    client = LuoJiLongXiaClient()
    print(f"base={DEFAULT_API_BASE}")
    # single-call smoke first
    bars = client.instrument_daily_bars(
        "cn:SZSE.300750", args.start, args.end, page_size=400, use_cache=False
    )
    print(f"smoke cn:SZSE.300750 bars={len(bars)} first={bars[0] if bars else None}")

    instruments = ["cn:SZSE.300750", "cn:SSE.600519"][: max(0, args.count)]
    out = Path(args.out)
    if out.exists():
        out.unlink()
    t0 = time.time()
    download_luojilongxia_bars(
        instruments,
        args.start,
        args.end,
        out,
        include_indexes=True,
        sleep_sec=args.sleep,
    )
    md = MarketData.from_parquet(out)
    print("=== market probe ok ===")
    print(f"source=luojilongxia_instrument_daily_bars key_set={bool(api_key())}")
    print(f"elapsed_sec={time.time()-t0:.2f}")
    print(f"rows={len(md.df)} instruments={md.df['instrument_id'].nunique()}")
    print(f"calendar={md.calendar[0]} -> {md.calendar[-1]} ({len(md.calendar)} days)")
    for iid in sorted(md.df["instrument_id"].unique()):
        g = md.bars(iid)
        last = g.iloc[-1]
        print(
            f"  {iid}: n={len(g)} last={last['trade_date']} "
            f"o={last['open']} c={last['close']} pre={last['pre_close']}"
        )


if __name__ == "__main__":
    main()
