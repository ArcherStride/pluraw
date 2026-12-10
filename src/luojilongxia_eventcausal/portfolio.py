# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""Realistic A-share portfolio simulation with costs and trading constraints."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any

import pandas as pd

from .market_data import MarketData
from .signals import Candidate


@dataclass
class Position:
    instrument_id: str
    shares: int
    entry_date: date
    entry_price: float
    template_id: str
    event_id: str
    hold_days: int = 0
    cost_basis: float = 0.0


@dataclass
class Trade:
    trade_date: date
    instrument_id: str
    side: str
    shares: int
    price: float
    gross_amount: float
    commission: float
    stamp_tax: float
    transfer_fee: float
    slippage_cost: float
    cash_delta: float
    reason: str
    event_id: str = ""
    template_id: str = ""


@dataclass
class BacktestResult:
    trades: list[Trade]
    equity: pd.DataFrame
    final_positions: list[Position]
    stats: dict[str, Any] = field(default_factory=dict)


def _round_lot(shares: float, lot: int = 100) -> int:
    if shares < lot:
        return 0
    return int(shares // lot) * lot


def _cost_buy(amount: float, cfg: dict[str, Any]) -> tuple[float, float, float]:
    commission_rate = float(cfg.get("commission_rate", 0.0003))
    min_commission = float(cfg.get("min_commission", 5.0))
    transfer_rate = float(cfg.get("transfer_fee_rate", 0.00001))
    commission = max(min_commission, amount * commission_rate)
    transfer = amount * transfer_rate
    return commission, 0.0, transfer


def _cost_sell(amount: float, cfg: dict[str, Any]) -> tuple[float, float, float]:
    commission_rate = float(cfg.get("commission_rate", 0.0003))
    min_commission = float(cfg.get("min_commission", 5.0))
    stamp_rate = float(cfg.get("stamp_tax_rate", 0.0005))
    transfer_rate = float(cfg.get("transfer_fee_rate", 0.00001))
    commission = max(min_commission, amount * commission_rate)
    stamp = amount * stamp_rate
    transfer = amount * transfer_rate
    return commission, stamp, transfer


def run_backtest(
    candidates: list[Candidate],
    market: MarketData,
    cfg: dict[str, Any],
) -> BacktestResult:
    init_cash = float(cfg.get("initial_cash", 1_000_000))
    max_positions = int(cfg.get("max_positions", 20))
    target_weight = float(cfg.get("target_weight", 0.05))
    max_hold_days = int(cfg.get("max_hold_trading_days", 20))
    ema_span = int(cfg.get("ema_span", 20))
    slippage_bps = float(cfg.get("slippage_bps", 5)) / 10000.0
    lot = int(cfg.get("lot_size", 100))

    cash = init_cash
    positions: dict[str, Position] = {}
    trades: list[Trade] = []
    equity_rows: list[dict[str, Any]] = []

    # signal date -> candidates (signal on premarket of trade_date; fill next open)
    by_signal_day: dict[date, list[Candidate]] = {}
    for c in candidates:
        by_signal_day.setdefault(c.trade_date, []).append(c)

    calendar = [d for d in market.calendar if d >= min(by_signal_day)] if by_signal_day else list(market.calendar)
    if not calendar:
        calendar = list(market.calendar)

    pending_buys: list[Candidate] = []
    pending_sells: list[tuple[str, str]] = []  # instrument, reason

    for i, td in enumerate(calendar):
        # 1) execute pending sells at open
        for iid, reason in list(pending_sells):
            pos = positions.get(iid)
            if pos is None:
                continue
            bar = market.get_bar(iid, td)
            if bar is None or bar.suspended:
                continue  # defer
            # cannot sell limit-down
            if bar.open <= bar.limit_down + 1e-9:
                continue
            px = bar.open * (1 - slippage_bps)
            amount = px * pos.shares
            commission, stamp, transfer = _cost_sell(amount, cfg)
            fee = commission + stamp + transfer
            cash += amount - fee
            trades.append(
                Trade(
                    trade_date=td,
                    instrument_id=iid,
                    side="sell",
                    shares=pos.shares,
                    price=px,
                    gross_amount=amount,
                    commission=commission,
                    stamp_tax=stamp,
                    transfer_fee=transfer,
                    slippage_cost=bar.open * slippage_bps * pos.shares,
                    cash_delta=amount - fee,
                    reason=reason,
                    event_id=pos.event_id,
                    template_id=pos.template_id,
                )
            )
            del positions[iid]
        pending_sells = [(iid, r) for iid, r in pending_sells if iid in positions]

        # 2) execute pending buys at open (T+1 from signal day: signal on day D premarket -> buy D open)
        # In our model, candidate.trade_date is the morning of D, so we buy on D open.
        still_pending: list[Candidate] = []
        for c in pending_buys:
            if c.instrument_id in positions:
                continue
            if len(positions) >= max_positions:
                continue
            bar = market.get_bar(c.instrument_id, td)
            if bar is None or bar.suspended:
                still_pending.append(c)
                continue
            # cannot buy limit-up
            if bar.open >= bar.limit_up - 1e-9:
                still_pending.append(c)
                continue
            equity = cash + _mark_to_market(positions, market, td)
            target_value = equity * target_weight
            px = bar.open * (1 + slippage_bps)
            if px <= 0:
                continue
            shares = _round_lot(target_value / px, lot)
            if shares <= 0:
                continue
            amount = px * shares
            commission, stamp, transfer = _cost_buy(amount, cfg)
            fee = commission + stamp + transfer
            if amount + fee > cash:
                shares = _round_lot((cash - float(cfg.get("min_commission", 5.0))) / (px * (1 + float(cfg.get("commission_rate", 0.0003)))), lot)
                if shares <= 0:
                    continue
                amount = px * shares
                commission, stamp, transfer = _cost_buy(amount, cfg)
                fee = commission + stamp + transfer
                if amount + fee > cash:
                    continue
            cash -= amount + fee
            positions[c.instrument_id] = Position(
                instrument_id=c.instrument_id,
                shares=shares,
                entry_date=td,
                entry_price=px,
                template_id=c.template_id,
                event_id=c.event_id,
                hold_days=0,
                cost_basis=amount + fee,
            )
            trades.append(
                Trade(
                    trade_date=td,
                    instrument_id=c.instrument_id,
                    side="buy",
                    shares=shares,
                    price=px,
                    gross_amount=amount,
                    commission=commission,
                    stamp_tax=stamp,
                    transfer_fee=transfer,
                    slippage_cost=bar.open * slippage_bps * shares,
                    cash_delta=-(amount + fee),
                    reason="signal_entry",
                    event_id=c.event_id,
                    template_id=c.template_id,
                )
            )
        pending_buys = still_pending

        # 3) end-of-day: update hold days, queue exits for next open
        for iid, pos in list(positions.items()):
            pos.hold_days += 1
            bar = market.get_bar(iid, td)
            if bar is None:
                continue
            prev_td = market.prev_trade_date(td)
            # EMA exit uses previous close vs EMA computed with closes <= previous day? Spec: 前一交易日收盘价跌破 EMA20
            # Check on day td using pre_close (which is previous close) vs EMA asof previous trade date.
            ref_date = prev_td or td
            ema = market.ema(iid, ref_date, span=ema_span)
            if ema is not None and bar.pre_close < ema:
                if not any(x[0] == iid for x in pending_sells):
                    pending_sells.append((iid, "ema20_exit"))
                    continue
            if pos.hold_days >= max_hold_days:
                if not any(x[0] == iid for x in pending_sells):
                    pending_sells.append((iid, "max_hold_exit"))

        # 4) queue new signals generated for this trade_date (premarket) -> buy today open already missed
        # Correct timing: signals for trade_date D are known before open of D, so they should be in pending_buys before step 2.
        # We therefore process signals at the beginning conceptually; implement by staging previous loop.
        # Fix: collect today's signals into pending for *this* day's open by handling at top.
        # Re-order: move signal queue before executions via looking at by_signal_day[td] at start.

        mtm = _mark_to_market(positions, market, td)
        equity_rows.append(
            {
                "trade_date": td,
                "cash": cash,
                "market_value": mtm,
                "equity": cash + mtm,
                "n_positions": len(positions),
            }
        )

        # stage next-day? Actually for day D signals, buy D open: need to inject before buy step.
        # We'll do a second pass approach: rebuild with proper order below.

    # The loop above stages signals too late. Re-run with corrected order.
    return _run_backtest_ordered(candidates, market, cfg)


def _mark_to_market(positions: dict[str, Position], market: MarketData, td: date) -> float:
    total = 0.0
    for iid, pos in positions.items():
        bar = market.get_bar(iid, td)
        px = bar.close if bar is not None else pos.entry_price
        total += px * pos.shares
    return total


def _mark_to_market_open(positions: dict[str, Position], market: MarketData, td: date) -> float:
    total = 0.0
    for iid, pos in positions.items():
        bar = market.get_bar(iid, td)
        px = bar.open if bar is not None else pos.entry_price
        total += px * pos.shares
    return total


def _run_backtest_ordered(
    candidates: list[Candidate],
    market: MarketData,
    cfg: dict[str, Any],
) -> BacktestResult:
    init_cash = float(cfg.get("initial_cash", 1_000_000))
    max_positions = int(cfg.get("max_positions", 20))
    target_weight = float(cfg.get("target_weight", 0.05))
    max_hold_days = int(cfg.get("max_hold_trading_days", 20))
    ema_span = int(cfg.get("ema_span", 20))
    slippage_bps = float(cfg.get("slippage_bps", 5)) / 10000.0
    lot = int(cfg.get("lot_size", 100))

    cash = init_cash
    positions: dict[str, Position] = {}
    trades: list[Trade] = []
    equity_rows: list[dict[str, Any]] = []

    by_signal_day: dict[date, list[Candidate]] = {}
    for c in candidates:
        by_signal_day.setdefault(c.trade_date, []).append(c)

    if by_signal_day:
        start = min(by_signal_day)
        calendar = [d for d in market.calendar if d >= start]
    else:
        calendar = list(market.calendar)

    pending_buys: list[Candidate] = []
    pending_sells: dict[str, str] = {}

    for td in calendar:
        # queue today's premarket signals for today's open
        for c in by_signal_day.get(td, []):
            if c.instrument_id in positions or c.instrument_id in pending_sells:
                continue
            if any(x.instrument_id == c.instrument_id for x in pending_buys):
                continue
            pending_buys.append(c)

        # sells first
        for iid, reason in list(pending_sells.items()):
            pos = positions.get(iid)
            if pos is None:
                pending_sells.pop(iid, None)
                continue
            # T+1: cannot sell same day as entry
            if pos.entry_date >= td:
                continue
            bar = market.get_bar(iid, td)
            if bar is None or bar.suspended:
                continue
            if bar.open <= bar.limit_down + 1e-9:
                continue
            px = bar.open * (1 - slippage_bps)
            amount = px * pos.shares
            commission, stamp, transfer = _cost_sell(amount, cfg)
            fee = commission + stamp + transfer
            cash += amount - fee
            trades.append(
                Trade(
                    trade_date=td, instrument_id=iid, side="sell", shares=pos.shares, price=px,
                    gross_amount=amount, commission=commission, stamp_tax=stamp, transfer_fee=transfer,
                    slippage_cost=bar.open * slippage_bps * pos.shares, cash_delta=amount - fee,
                    reason=reason, event_id=pos.event_id, template_id=pos.template_id,
                )
            )
            del positions[iid]
            pending_sells.pop(iid, None)

        # buys
        next_pending: list[Candidate] = []
        for c in pending_buys:
            if c.instrument_id in positions:
                continue
            if len(positions) >= max_positions:
                continue
            bar = market.get_bar(c.instrument_id, td)
            if bar is None or bar.suspended or bar.open >= bar.limit_up - 1e-9:
                # keep trying a few days
                if c.trade_date == td or (td - c.trade_date).days <= 5:
                    next_pending.append(c)
                continue
            equity = cash + _mark_to_market_open(positions, market, td)
            target_value = equity * target_weight
            px = bar.open * (1 + slippage_bps)
            shares = _round_lot(target_value / px, lot) if px > 0 else 0
            if shares <= 0:
                continue
            amount = px * shares
            commission, stamp, transfer = _cost_buy(amount, cfg)
            fee = commission + stamp + transfer
            if amount + fee > cash:
                affordable = cash / (px * (1 + float(cfg.get("commission_rate", 0.0003))) + 1e-9)
                shares = _round_lot(affordable, lot)
                if shares <= 0:
                    continue
                amount = px * shares
                commission, stamp, transfer = _cost_buy(amount, cfg)
                fee = commission + stamp + transfer
                if amount + fee > cash:
                    continue
            cash -= amount + fee
            positions[c.instrument_id] = Position(
                instrument_id=c.instrument_id, shares=shares, entry_date=td, entry_price=px,
                template_id=c.template_id, event_id=c.event_id, hold_days=0, cost_basis=amount + fee,
            )
            trades.append(
                Trade(
                    trade_date=td, instrument_id=c.instrument_id, side="buy", shares=shares, price=px,
                    gross_amount=amount, commission=commission, stamp_tax=stamp, transfer_fee=transfer,
                    slippage_cost=bar.open * slippage_bps * shares, cash_delta=-(amount + fee),
                    reason="signal_entry", event_id=c.event_id, template_id=c.template_id,
                )
            )
        pending_buys = next_pending

        # EOD exits -> next open
        for iid, pos in positions.items():
            if pos.entry_date == td:
                continue  # start counting after entry day close
            pos.hold_days += 1
            bar = market.get_bar(iid, td)
            if bar is None:
                continue
            prev_td = market.prev_trade_date(td)
            ref = prev_td or td
            ema = market.ema(iid, ref, span=ema_span)
            if ema is not None and bar.pre_close < ema:
                pending_sells.setdefault(iid, "ema20_exit")
            elif pos.hold_days >= max_hold_days:
                pending_sells.setdefault(iid, "max_hold_exit")

        equity_rows.append(
            {
                "trade_date": td,
                "cash": cash,
                "market_value": _mark_to_market(positions, market, td),
                "equity": cash + _mark_to_market(positions, market, td),
                "n_positions": len(positions),
            }
        )

    equity = pd.DataFrame(equity_rows)
    stats = {
        "initial_cash": init_cash,
        "final_equity": float(equity["equity"].iloc[-1]) if not equity.empty else init_cash,
        "n_trades": len(trades),
        "n_buys": sum(1 for t in trades if t.side == "buy"),
        "n_sells": sum(1 for t in trades if t.side == "sell"),
        "total_commission": sum(t.commission for t in trades),
        "total_stamp_tax": sum(t.stamp_tax for t in trades),
        "total_transfer_fee": sum(t.transfer_fee for t in trades),
        "total_slippage_cost": sum(t.slippage_cost for t in trades),
    }
    stats["total_costs"] = (
        stats["total_commission"] + stats["total_stamp_tax"]
        + stats["total_transfer_fee"] + stats["total_slippage_cost"]
    )
    return BacktestResult(trades=trades, equity=equity, final_positions=list(positions.values()), stats=stats)
