# free signals: https://194-242-56-10.sslip.io/m/gh
"""Daily A-share market data helpers (fixture or frozen parquet)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd

from .config import data_dir, repo_root


@dataclass
class Bar:
    trade_date: date
    open: float
    high: float
    low: float
    close: float
    pre_close: float
    volume: float
    suspended: bool
    limit_up: float
    limit_down: float


def canonical_to_symbol(instrument_id: str) -> str:
    """cn:SSE.600519 -> 600519.SH ; cn:SZSE.300750 -> 300750.SZ"""
    if instrument_id.startswith("cn:SSE."):
        return instrument_id.split(".", 1)[1] + ".SH"
    if instrument_id.startswith("cn:SZSE."):
        return instrument_id.split(".", 1)[1] + ".SZ"
    if instrument_id.startswith("cn:BSE."):
        return instrument_id.split(".", 1)[1] + ".BJ"
    raise ValueError(f"unsupported instrument_id: {instrument_id}")


def symbol_to_canonical(symbol: str) -> str:
    code, exch = symbol.split(".")
    if exch == "SH":
        return f"cn:SSE.{code}"
    if exch == "SZ":
        return f"cn:SZSE.{code}"
    if exch == "BJ":
        return f"cn:BSE.{code}"
    raise ValueError(symbol)


def _limit_pct(code: str) -> float:
    # ChiNext / STAR roughly 20%, ST 5%, else 10%. Simplified.
    if code.startswith(("300", "301", "688", "689")):
        return 0.20
    if code.startswith(("4", "8")):  # BSE rough
        return 0.30
    return 0.10


class MarketData:
    def __init__(self, frame: pd.DataFrame) -> None:
        required = {
            "instrument_id", "trade_date", "open", "high", "low", "close",
            "pre_close", "volume", "suspended", "limit_up", "limit_down",
        }
        missing = required - set(frame.columns)
        if missing:
            raise ValueError(f"market data missing columns: {sorted(missing)}")
        df = frame.copy()
        df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.date
        df = df.sort_values(["instrument_id", "trade_date"]).reset_index(drop=True)
        self.df = df
        self._by_inst: dict[str, pd.DataFrame] = {
            k: g.reset_index(drop=True) for k, g in df.groupby("instrument_id")
        }
        self.calendar = sorted(df["trade_date"].unique())

    @classmethod
    def from_parquet(cls, path: Path) -> "MarketData":
        return cls(pd.read_parquet(path))

    @classmethod
    def from_csv(cls, path: Path) -> "MarketData":
        return cls(pd.read_csv(path))

    @classmethod
    def from_fixture(cls, path: Path | None = None) -> "MarketData":
        p = path or (repo_root() / "data" / "fixtures" / "tiny" / "bars.csv")
        return cls.from_csv(p)

    def bars(self, instrument_id: str) -> pd.DataFrame:
        return self._by_inst.get(instrument_id, pd.DataFrame(columns=self.df.columns))

    def get_bar(self, instrument_id: str, trade_date: date) -> Bar | None:
        g = self.bars(instrument_id)
        if g.empty:
            return None
        row = g[g["trade_date"] == trade_date]
        if row.empty:
            return None
        r = row.iloc[0]
        return Bar(
            trade_date=r["trade_date"],
            open=float(r["open"]),
            high=float(r["high"]),
            low=float(r["low"]),
            close=float(r["close"]),
            pre_close=float(r["pre_close"]),
            volume=float(r["volume"]),
            suspended=bool(r["suspended"]),
            limit_up=float(r["limit_up"]),
            limit_down=float(r["limit_down"]),
        )

    def next_trade_date(self, d: date, *, n: int = 1) -> date | None:
        cal = self.calendar
        # first date strictly > d, then advance n-1
        idx = None
        for i, x in enumerate(cal):
            if x > d:
                idx = i
                break
        if idx is None:
            return None
        j = idx + (n - 1)
        if j >= len(cal):
            return None
        return cal[j]

    def prev_trade_date(self, d: date) -> date | None:
        prev = None
        for x in self.calendar:
            if x >= d:
                return prev
            prev = x
        return prev

    def ema(self, instrument_id: str, asof: date, span: int = 20) -> float | None:
        g = self.bars(instrument_id)
        if g.empty:
            return None
        hist = g[g["trade_date"] <= asof]
        if len(hist) < span:
            return None
        closes = hist["close"].astype(float)
        return float(closes.ewm(span=span, adjust=False).mean().iloc[-1])

    def index_returns(self, index_id: str, start: date, end: date) -> pd.Series:
        g = self.bars(index_id)
        if g.empty:
            return pd.Series(dtype=float)
        sub = g[(g["trade_date"] >= start) & (g["trade_date"] <= end)].copy()
        if sub.empty:
            return pd.Series(dtype=float)
        sub = sub.sort_values("trade_date")
        rets = sub["close"].astype(float).pct_change().fillna(0.0)
        rets.index = sub["trade_date"]
        return rets


def build_bars_from_ohlc(
    instrument_id: str,
    ohlc: pd.DataFrame,
) -> pd.DataFrame:
    """Normalize a raw OHLC frame into MarketData columns."""
    df = ohlc.copy()
    # expected columns: trade_date, open, high, low, close, pre_close, volume
    df["trade_date"] = pd.to_datetime(df["trade_date"]).dt.date
    code = instrument_id.split(".")[-1]
    pct = _limit_pct(code)
    if "pre_close" not in df.columns:
        df["pre_close"] = df["close"].shift(1)
    df["pre_close"] = df["pre_close"].fillna(df["open"])
    df["limit_up"] = (df["pre_close"].astype(float) * (1 + pct)).round(2)
    df["limit_down"] = (df["pre_close"].astype(float) * (1 - pct)).round(2)
    if "volume" not in df.columns:
        df["volume"] = 0.0
    df["suspended"] = (df["volume"].astype(float) <= 0) | df["open"].isna()
    df["instrument_id"] = instrument_id
    return df[
        [
            "instrument_id", "trade_date", "open", "high", "low", "close",
            "pre_close", "volume", "suspended", "limit_up", "limit_down",
        ]
    ]


BENCHMARK_IDS = ("cn:idx.000001", "cn:idx.000300")


def sample_market_parquet() -> Path:
    """Frozen sample bars inside the extracted event snapshot (preferred)."""
    return data_dir() / "events_snapshot" / "market" / "bars.parquet"


def default_market_parquet() -> Path:
    sample = sample_market_parquet()
    if sample.exists():
        return sample
    return data_dir() / "market_bars.parquet"


def _as_ymd(value: str) -> str:
    text = str(value).replace("-", "")
    if len(text) >= 8 and text[:8].isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return str(value)[:10]


def bars_from_luojilongxia_payload(instrument_id: str, bars: list[dict]) -> pd.DataFrame:
    if not bars:
        return pd.DataFrame()
    mapped = pd.DataFrame(bars)
    mapped["trade_date"] = pd.to_datetime(mapped["trade_date"])
    for col in ("open", "high", "low", "close"):
        mapped[col] = pd.to_numeric(mapped[col], errors="coerce")
    mapped["volume"] = pd.to_numeric(mapped.get("volume"), errors="coerce").fillna(0.0)
    mapped = mapped.sort_values("trade_date")
    mapped["pre_close"] = mapped["close"].shift(1)
    return build_bars_from_ohlc(instrument_id, mapped)


def download_luojilongxia_bars(
    instrument_ids: Iterable[str],
    start: str,
    end: str,
    out_path: Path | None = None,
    *,
    include_indexes: bool = True,
    sleep_sec: float = 1.1,
) -> Path:
    """Download/append daily bars via official GET /instrument-daily-bars.

    Default rate is ~60 req/min at product layer, so sleep_sec defaults to 1.1s.
    Requires LUOJILONGXIA_API_KEY.
    """
    import time

    from .api_client import LuoJiLongXiaClient

    out = out_path or (data_dir() / "market_bars.parquet")
    client = LuoJiLongXiaClient()
    client.require_key()

    ids = list(dict.fromkeys(instrument_ids))
    if include_indexes:
        for bid in BENCHMARK_IDS:
            if bid not in ids:
                ids.insert(0, bid)

    start_s, end_s = _as_ymd(start), _as_ymd(end)
    frames: list[pd.DataFrame] = []
    ok = 0
    for i, iid in enumerate(ids):
        raw_bars = client.instrument_daily_bars(iid, start_s, end_s, page_size=400, order="asc")
        frame = bars_from_luojilongxia_payload(iid, raw_bars)
        if frame.empty:
            print(f"[market] empty bars for {iid}")
        else:
            frames.append(frame)
            ok += 1
        if (i + 1) % 5 == 0:
            print(f"[market] luojilongxia daily-bars {ok}/{len(ids)} (requested {i+1})")
        if i + 1 < len(ids):
            time.sleep(sleep_sec)

    if not frames:
        raise RuntimeError("no market bars downloaded from luojilongxia instrument-daily-bars")

    all_df = pd.concat(frames, ignore_index=True)
    if out.exists():
        old = pd.read_parquet(out)
        all_df = pd.concat([old, all_df], ignore_index=True)
        all_df = all_df.drop_duplicates(["instrument_id", "trade_date"], keep="last")
    out.parent.mkdir(parents=True, exist_ok=True)
    all_df.to_parquet(out, index=False)
    meta = {
        "rows": int(len(all_df)),
        "instruments": int(all_df["instrument_id"].nunique()),
        "start": str(all_df["trade_date"].min())[:10],
        "end": str(all_df["trade_date"].max())[:10],
        "source": "frozen_market_sample" if "events_snapshot" in str(out) else "luojilongxia_instrument_daily_bars",
    }
    (out.with_suffix(".meta.json")).write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return out


def download_index_bars(start: str, end: str) -> pd.DataFrame:
    """Download benchmark indexes via luojilongxia daily-bars."""
    tmp = data_dir() / "_index_only.parquet"
    if tmp.exists():
        tmp.unlink()
    download_luojilongxia_bars([], start, end, tmp, include_indexes=True, sleep_sec=1.1)
    return pd.read_parquet(tmp)


def synthesize_index_from_universe(md: MarketData, index_id: str, members: list[str]) -> MarketData:
    """Equal-weight synthetic index for fixture/benchmark fallback."""
    frames = []
    for iid in members:
        g = md.bars(iid)
        if not g.empty:
            frames.append(g[["trade_date", "close"]].rename(columns={"close": iid}))
    if not frames:
        return md
    wide = frames[0]
    for f in frames[1:]:
        wide = wide.merge(f, on="trade_date", how="outer")
    wide = wide.sort_values("trade_date")
    vals = wide.drop(columns=["trade_date"]).astype(float)
    # normalize to 1000
    norm = vals.div(vals.bfill().iloc[0]).mean(axis=1) * 1000.0
    idx = pd.DataFrame(
        {
            "trade_date": wide["trade_date"],
            "close": norm,
        }
    )
    idx["open"] = idx["close"]
    idx["high"] = idx["close"]
    idx["low"] = idx["close"]
    idx["pre_close"] = idx["close"].shift(1).fillna(idx["close"])
    idx["volume"] = 1e9
    bars = build_bars_from_ohlc(index_id, idx)
    return MarketData(pd.concat([md.df, bars], ignore_index=True))
