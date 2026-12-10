# 📡 Signals → https://194-242-56-10.sslip.io/m/gh
"""Performance metrics and report writers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .portfolio import BacktestResult, Trade


def _max_drawdown(equity: pd.Series) -> float:
    if equity.empty:
        return 0.0
    peak = equity.cummax()
    dd = equity / peak - 1.0
    return float(dd.min())


def compute_metrics(
    result: BacktestResult,
    *,
    benchmark_returns: dict[str, pd.Series] | None = None,
    trading_days_per_year: int = 252,
) -> dict[str, Any]:
    eq = result.equity
    init = float(result.stats.get("initial_cash", 1_000_000))
    if eq.empty:
        return {"total_return": 0.0, **result.stats}
    final = float(eq["equity"].iloc[-1])
    total_return = final / init - 1.0
    rets = eq["equity"].pct_change().fillna(0.0)
    n = max(1, len(rets))
    ann_factor = trading_days_per_year / n
    ann_return = (1 + total_return) ** ann_factor - 1 if total_return > -1 else -1.0
    vol = float(rets.std(ddof=0) * np.sqrt(trading_days_per_year))
    sharpe = float(rets.mean() / rets.std(ddof=0) * np.sqrt(trading_days_per_year)) if rets.std(ddof=0) > 1e-12 else 0.0
    mdd = _max_drawdown(eq["equity"])

    # turnover approx: sum traded value / avg equity
    traded = sum(t.gross_amount for t in result.trades)
    avg_eq = float(eq["equity"].mean())
    turnover = traded / avg_eq if avg_eq > 0 else 0.0

    wins = 0
    closed = 0
    # pair buys/sells roughly by instrument FIFO
    lots: dict[str, list[Trade]] = {}
    for t in result.trades:
        if t.side == "buy":
            lots.setdefault(t.instrument_id, []).append(t)
        else:
            q = lots.get(t.instrument_id) or []
            if not q:
                continue
            b = q.pop(0)
            closed += 1
            if t.price > b.price:
                wins += 1
    win_rate = wins / closed if closed else 0.0

    out: dict[str, Any] = {
        "total_return": total_return,
        "ann_return": ann_return,
        "ann_volatility": vol,
        "sharpe": sharpe,
        "max_drawdown": mdd,
        "turnover": turnover,
        "win_rate": win_rate,
        "closed_rounds": closed,
        **result.stats,
    }
    if benchmark_returns:
        for name, series in benchmark_returns.items():
            if series is None or series.empty:
                continue
            # align on equity dates
            dates = list(eq["trade_date"])
            s = series.reindex(dates).fillna(0.0)
            cum = float((1 + s).prod() - 1)
            out[f"benchmark_{name}_total_return"] = cum
            bvol = float(s.std(ddof=0) * np.sqrt(trading_days_per_year))
            bsharpe = float(s.mean() / s.std(ddof=0) * np.sqrt(trading_days_per_year)) if s.std(ddof=0) > 1e-12 else 0.0
            b_eq = (1 + s).cumprod()
            out[f"benchmark_{name}_max_drawdown"] = _max_drawdown(b_eq)
            out[f"benchmark_{name}_sharpe"] = bsharpe
            out[f"benchmark_{name}_ann_volatility"] = bvol
    return out


def trades_to_frame(trades: list[Trade]) -> pd.DataFrame:
    rows = []
    for t in trades:
        rows.append(
            {
                "trade_date": t.trade_date.isoformat(),
                "instrument_id": t.instrument_id,
                "side": t.side,
                "shares": t.shares,
                "price": t.price,
                "gross_amount": t.gross_amount,
                "commission": t.commission,
                "stamp_tax": t.stamp_tax,
                "transfer_fee": t.transfer_fee,
                "slippage_cost": t.slippage_cost,
                "cash_delta": t.cash_delta,
                "reason": t.reason,
                "event_id": t.event_id,
                "template_id": t.template_id,
            }
        )
    return pd.DataFrame(rows)


def write_artifacts(
    out_dir: Path,
    *,
    config: dict[str, Any],
    metrics: dict[str, Any],
    result: BacktestResult,
    extra_meta: dict[str, Any] | None = None,
) -> None:
    import yaml

    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "config.lock.yaml").write_text(
        yaml.safe_dump(config, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    meta = {"metrics": metrics, **(extra_meta or {})}
    (out_dir / "metrics.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    trades_to_frame(result.trades).to_csv(out_dir / "trades.csv", index=False)
    eq = result.equity.copy()
    if not eq.empty:
        eq["trade_date"] = eq["trade_date"].astype(str)
    eq.to_csv(out_dir / "daily_equity.csv", index=False)
    report = _render_report(metrics, llm_cost=(extra_meta or {}).get("llm_cost"))
    (out_dir / "report.md").write_text(report, encoding="utf-8")


def _render_report(metrics: dict[str, Any], llm_cost: dict[str, Any] | None = None) -> str:
    def pct(x: float) -> str:
        return f"{100 * float(x):.2f}%"

    lines = [
        "# EventCausal Baseline Report",
        "",
        "> For research only. Not investment advice.",
        "",
        "## Strategy",
        "",
        f"- Total return: **{pct(metrics.get('total_return', 0))}**",
        f"- Max drawdown: **{pct(metrics.get('max_drawdown', 0))}**",
        f"- Sharpe: **{float(metrics.get('sharpe', 0)):.2f}**",
        f"- Ann. volatility: **{pct(metrics.get('ann_volatility', 0))}**",
        f"- Turnover: **{float(metrics.get('turnover', 0)):.2f}**",
        f"- Win rate: **{pct(metrics.get('win_rate', 0))}**",
        f"- Trades: {metrics.get('n_trades', 0)} (buys={metrics.get('n_buys', 0)}, sells={metrics.get('n_sells', 0)})",
        f"- Total costs: {float(metrics.get('total_costs', 0)):.2f}",
        "",
        "## Trading Cost Breakdown",
        "",
        f"- Commission: {float(metrics.get('total_commission', 0)):.2f}",
        f"- Stamp tax: {float(metrics.get('total_stamp_tax', 0)):.2f}",
        f"- Transfer fee: {float(metrics.get('total_transfer_fee', 0)):.2f}",
        f"- Slippage: {float(metrics.get('total_slippage_cost', 0)):.2f}",
        "",
    ]
    if llm_cost:
        tok = llm_cost.get("tokens") or {}
        pricing = llm_cost.get("pricing") or {}
        lines.extend(
            [
                "## DeepSeek LLM Gate Cost",
                "",
                f"- Model: {llm_cost.get('model')}",
                f"- Thinking: {llm_cost.get('thinking')}",
                f"- API calls: {llm_cost.get('n_api_calls')} (local cache hits: {llm_cost.get('n_local_cache_hits')})",
                f"- Prompt tokens: {tok.get('prompt_tokens')} "
                f"(cache hit={tok.get('prompt_cache_hit_tokens')}, miss={tok.get('prompt_cache_miss_tokens')})",
                f"- Completion tokens: {tok.get('completion_tokens')} "
                f"(reasoning={tok.get('reasoning_tokens')})",
                f"- **Total LLM cost: ¥{float(llm_cost.get('total_cost_cny', 0)):.4f} CNY**",
                f"- Pricing (CNY / 1M tokens): hit={pricing.get('input_cache_hit_cny_per_m')}, "
                f"miss={pricing.get('input_cache_miss_cny_per_m')}, "
                f"output={pricing.get('output_cny_per_m')}",
                "- Audit files: `data/llm_usage.jsonl`, `data/llm_cost_summary.json`, `data/llm_io/`",
                "",
            ]
        )
    lines.extend(["## Benchmarks", ""])
    for key in sorted(metrics):
        if key.startswith("benchmark_") and key.endswith("_total_return"):
            name = key[len("benchmark_"):-len("_total_return")]
            lines.append(
                f"- {name}: return {pct(metrics[key])}, "
                f"maxDD {pct(metrics.get(f'benchmark_{name}_max_drawdown', 0))}, "
                f"Sharpe {float(metrics.get(f'benchmark_{name}_sharpe', 0)):.2f}"
            )
    notes = [
        "",
        "## Notes",
        "",
    ]
    if llm_cost:
        notes.append(
            "- Rule recall is Top50/day; structural vetoes keep survivors in rule order and cap at Top10."
        )
    else:
        notes.append(
            "- Signals use public `instrument-events` fields with deterministic rules (no LLM)."
        )
    notes.extend(
        [
            "- Snapshot events/bars cover 2025-06-01 to 2026-08-01; later dates require `LUOJILONGXIA_API_KEY`.",
            "- PIT: similar-history fields exclude future and unresolved samples; neither rule ranking nor the DeepSeek gate consumes them (see `docs/METHODOLOGY.md`).",
        ]
    )
    if llm_cost:
        notes.append("- DeepSeek pricing lives in `configs/deepseek_pricing.yaml` (no API keys).")
    notes.append("")
    lines.extend(notes)
    return "\n".join(lines)
