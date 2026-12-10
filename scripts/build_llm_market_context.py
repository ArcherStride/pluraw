#!/usr/bin/env python3
# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Export point-in-time market context used by the LLM gate."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from luojilongxia_eventcausal.pipeline import collect_rule_candidates


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", default=str(ROOT / "configs" / "baseline_llm_deepseek.yaml"))
    parser.add_argument(
        "--out",
        default=str(ROOT / "data" / "downloads" / "llm_market_context.jsonl"),
    )
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()

    candidates, _ = collect_rule_candidates(args.config)
    if args.limit:
        candidates = candidates[: args.limit]

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as handle:
        for candidate in candidates:
            handle.write(
                json.dumps(
                    {
                        "trade_date": candidate.trade_date.isoformat(),
                        "instrument_id": candidate.instrument_id,
                        "event_id": candidate.event_id,
                        "title": (candidate.evidence or {}).get("title"),
                        "market_before_event": (candidate.evidence or {}).get("market_context"),
                    },
                    ensure_ascii=False,
                )
                + "\n"
            )
    print(f"wrote {len(candidates)} rows to {out}")


if __name__ == "__main__":
    main()
