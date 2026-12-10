#!/usr/bin/env python3
# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""Plot normalized equity curves: Rule Baseline, DeepSeek Structural Veto, SSE Composite."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SSE_ID = "cn:idx.000001"
INITIAL_CASH = 1_000_000.0


def _load_strategy_nav(path: Path) -> pd.Series:
    df = pd.read_csv(path, parse_dates=["trade_date"])
    eq = df.set_index("trade_date")["equity"].astype(float)
    return eq / INITIAL_CASH


def _load_sse_nav(bars_path: Path, dates: pd.DatetimeIndex) -> pd.Series:
    bars = pd.read_parquet(bars_path)
    sse = bars[bars["instrument_id"] == SSE_ID].copy()
    sse["trade_date"] = pd.to_datetime(sse["trade_date"])
    sse = sse.sort_values("trade_date")
    # Same construction as MarketData.index_returns + metrics.compute_metrics.
    rets = sse["close"].astype(float).pct_change().fillna(0.0)
    rets.index = sse["trade_date"]
    aligned = rets.reindex(dates).fillna(0.0)
    return (1.0 + aligned).cumprod()


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--rule", default=str(ROOT / "artifacts" / "baseline" / "daily_equity.csv"))
    p.add_argument(
        "--llm",
        default=str(ROOT / "artifacts" / "baseline_llm_deepseek" / "daily_equity.csv"),
    )
    p.add_argument(
        "--bars",
        default=str(ROOT / "data" / "downloads" / "events_snapshot" / "market" / "bars.parquet"),
    )
    p.add_argument(
        "--out",
        default=str(ROOT / "docs" / "assets" / "equity-comparison.png"),
    )
    args = p.parse_args()

    rule = _load_strategy_nav(Path(args.rule))
    llm = _load_strategy_nav(Path(args.llm))
    dates = rule.index.union(llm.index).sort_values()
    rule = rule.reindex(dates).ffill()
    llm = llm.reindex(dates).ffill()
    sse = _load_sse_nav(Path(args.bars), dates)

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)

    fig, ax = plt.subplots(figsize=(10.5, 5.5), dpi=160)
    ax.plot(rule.index, rule.values, label="Rule Baseline", linewidth=2.0)
    ax.plot(llm.index, llm.values, label="DeepSeek Structural Veto", linewidth=2.0)
    ax.plot(sse.index, sse.values, label="SSE Composite", linewidth=2.0, alpha=0.9)
    ax.axhline(1.0, color="#888888", linewidth=0.8, linestyle="--")
    ax.set_title("Normalized Equity: 2025-06-01 to 2026-08-01")
    ax.set_xlabel("Trade Date")
    ax.set_ylabel("Normalized Equity (start = 1.0)")
    ax.grid(True, alpha=0.25)
    ax.legend(loc="upper left")
    fig.autofmt_xdate()
    fig.tight_layout()
    fig.savefig(out)
    plt.close(fig)

    mb = json.loads((ROOT / "artifacts" / "baseline" / "metrics.json").read_text())["metrics"]
    ml = json.loads((ROOT / "artifacts" / "baseline_llm_deepseek" / "metrics.json").read_text())["metrics"]
    print(
        {
            "out": str(out),
            "rule_end": float(rule.dropna().iloc[-1]),
            "llm_end": float(llm.dropna().iloc[-1]),
            "sse_end": float(sse.iloc[-1]),
            "expected_rule": 1.0 + float(mb["total_return"]),
            "expected_llm": 1.0 + float(ml["total_return"]),
            "expected_sse": 1.0 + float(mb["benchmark_SSE_total_return"]),
        }
    )


if __name__ == "__main__":
    main()
