"""HTTP client for luojilongxia public API v1.0 (events + daily bars)."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import httpx

from .config import DEFAULT_API_BASE, api_key, data_dir

SHANGHAI = ZoneInfo("Asia/Shanghai")
# Conservative chunks aligned with public API window guidance.
RECENT_EVENTS_CHUNK_DAYS = 7
INSTRUMENT_EVENTS_CHUNK_DAYS = 90


class ApiKeyRequiredError(RuntimeError):
    pass


class LuoJiLongXiaClient:
    def __init__(
        self,
        base_url: str | None = None,
        api_key_value: str | None = None,
        *,
        timeout: float = 60.0,
        cache_dir: Path | None = None,
        max_retries: int = 5,
    ) -> None:
        self.base_url = (base_url or DEFAULT_API_BASE).rstrip("/")
        self.api_key = api_key_value if api_key_value is not None else api_key()
        self.timeout = timeout
        self.cache_dir = cache_dir or (data_dir() / "api_cache")
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.max_retries = max_retries

    def require_key(self) -> None:
        if not self.api_key:
            raise ApiKeyRequiredError(
                "Missing LUOJILONGXIA_API_KEY.\n"
                "Create/buy a key at https://luojilongxia.com and export:\n"
                "  export LUOJILONGXIA_API_KEY='lx_live_xxx_xxx'\n"
                "This kit does not auto-load .env files."
            )

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.api_key:
            headers["X-API-Key"] = self.api_key
        return headers

    def _cache_path(self, url: str) -> Path:
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
        return self.cache_dir / f"{digest}.json"

    def _get_json(self, url: str, *, use_cache: bool = True) -> dict[str, Any]:
        cache_path = self._cache_path(url)
        if use_cache and cache_path.exists():
            return json.loads(cache_path.read_text(encoding="utf-8"))

        last_err: Exception | None = None
        for attempt in range(self.max_retries):
            with httpx.Client(timeout=self.timeout, proxy=None) as client:
                resp = client.get(url, headers=self._headers())
            if resp.status_code == 429:
                retry_after = int(resp.headers.get("Retry-After", "2"))
                time.sleep(max(1, retry_after))
                last_err = RuntimeError(f"rate limited: {resp.text[:200]}")
                continue
            if resp.status_code == 401:
                raise RuntimeError(
                    "HTTP 401 unauthorized — API key missing/invalid/revoked. "
                    "Buy or renew at https://luojilongxia.com"
                )
            if resp.status_code == 402:
                raise RuntimeError(
                    "HTTP 402 payment/subscription required — no active paid plan. "
                    "Purchase a subscription at https://luojilongxia.com"
                )
            if resp.status_code == 403 and "api_key_ip_conflict" in resp.text:
                time.sleep(5 + 3 * attempt)
                last_err = RuntimeError(f"HTTP 403 IP conflict for {url}: {resp.text[:300]}")
                continue
            if resp.status_code == 403:
                raise RuntimeError(
                    f"HTTP 403 forbidden (scope/permission): {resp.text[:300]}"
                )
            if resp.status_code in (502, 503):
                time.sleep(1 + attempt)
                last_err = RuntimeError(f"server error {resp.status_code}: {resp.text[:200]}")
                continue
            if resp.status_code >= 400:
                raise RuntimeError(f"HTTP {resp.status_code} for {url}: {resp.text[:300]}")
            data = resp.json()
            if use_cache:
                cache_path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            return data
        raise RuntimeError(f"request failed after retries: {last_err}")

    def recent_events(
        self,
        start_datetime: datetime | str,
        end_datetime: datetime | str,
        *,
        page_size: int = 100,
        require_key: bool = True,
        use_cache: bool = True,
        chunk_days: int = RECENT_EVENTS_CHUNK_DAYS,
    ) -> list[dict[str, Any]]:
        """GET /recent-events across chunked windows with pagination."""
        if require_key:
            self.require_key()
        events: list[dict[str, Any]] = []
        for win_start, win_end in _iter_windows(start_datetime, end_datetime, chunk_days):
            page = 1
            while True:
                qs = urlencode(
                    {
                        "start_datetime": _as_iso(win_start),
                        "end_datetime": _as_iso(win_end),
                        "page": page,
                        "page_size": min(100, page_size),
                    }
                )
                url = f"{self.base_url}/recent-events?{qs}"
                payload = self._get_json(url, use_cache=use_cache)
                batch = payload.get("events") or []
                if not isinstance(batch, list):
                    raise RuntimeError("invalid response: events is not a list")
                events.extend(batch)
                if not payload.get("has_more"):
                    break
                page += 1
        return _dedupe_by_event_id(events)

    def instrument_events(
        self,
        instrument_id: str,
        start_datetime: datetime | str,
        end_datetime: datetime | str,
        *,
        page_size: int = 100,
        require_key: bool = True,
        use_cache: bool = True,
        chunk_days: int = INSTRUMENT_EVENTS_CHUNK_DAYS,
    ) -> list[dict[str, Any]]:
        if require_key:
            self.require_key()
        events: list[dict[str, Any]] = []
        for win_start, win_end in _iter_windows(start_datetime, end_datetime, chunk_days):
            page = 1
            while True:
                qs = urlencode(
                    {
                        "instrument_id": instrument_id,
                        "start_datetime": _as_iso(win_start),
                        "end_datetime": _as_iso(win_end),
                        "page": page,
                        "page_size": min(100, page_size),
                        "sort": "first_seen_at",
                    }
                )
                url = f"{self.base_url}/instrument-events?{qs}"
                payload = self._get_json(url, use_cache=use_cache)
                batch = payload.get("events") or []
                if not isinstance(batch, list):
                    raise RuntimeError("invalid response: events is not a list")
                events.extend(batch)
                if not payload.get("has_more"):
                    break
                page += 1
        return _dedupe_by_event_id(events)

    def instrument_daily_bars(
        self,
        instrument_id: str,
        start_date: date | str,
        end_date: date | str,
        *,
        page_size: int = 400,
        order: str = "asc",
        require_key: bool = True,
        use_cache: bool = True,
    ) -> list[dict[str, Any]]:
        """GET /instrument-daily-bars — official daily OHLCV."""
        if require_key:
            self.require_key()
        start = _as_date(start_date)
        end = _as_date(end_date)
        bars: list[dict[str, Any]] = []
        page = 1
        while True:
            qs = urlencode(
                {
                    "instrument_id": instrument_id,
                    "start_date": start,
                    "end_date": end,
                    "page": page,
                    "page_size": min(400, page_size),
                    "order": order,
                }
            )
            url = f"{self.base_url}/instrument-daily-bars?{qs}"
            payload = self._get_json(url, use_cache=use_cache)
            batch = payload.get("bars") or []
            if not isinstance(batch, list):
                raise RuntimeError("invalid response: bars is not a list")
            bars.extend(batch)
            if not payload.get("has_more"):
                break
            page += 1
        return bars


def group_events_by_instrument(events: Iterable[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    """Expand market-wide events into instrument-specific records."""
    out: dict[str, list[dict[str, Any]]] = {}
    for ev in events:
        mapped: set[str] = set()
        for rel in ev.get("instrument_links") or []:
            if not isinstance(rel, dict) or not rel.get("instrument_id"):
                continue
            iid = str(rel["instrument_id"])
            item = dict(ev)
            item["relation_role"] = rel.get("role")
            item["relation_direction"] = rel.get("direction")
            item["impact_strength"] = rel.get("impact_strength")
            item["relation_reason"] = rel.get("reason")
            out.setdefault(iid, []).append(item)
            mapped.add(iid)
        for iid in ev.get("instrument_ids") or []:
            if iid and str(iid) not in mapped:
                out.setdefault(str(iid), []).append(ev)
                mapped.add(str(iid))
        for rel in ev.get("related_instruments") or []:
            if isinstance(rel, dict) and rel.get("instrument_id"):
                iid = str(rel["instrument_id"])
                item = dict(ev)
                item["relation_role"] = rel.get("role")
                item["relation_direction"] = rel.get("direction")
                item["impact_strength"] = rel.get("impact_strength")
                item["relation_reason"] = rel.get("reason")
                out.setdefault(iid, []).append(item)
                mapped.add(iid)
            elif isinstance(rel, str) and rel:
                out.setdefault(rel, []).append(ev)
                mapped.add(rel)
        direct = ev.get("instrument_id")
        if direct and str(direct) not in mapped:
            out.setdefault(str(direct), []).append(ev)
            mapped.add(str(direct))
    return {k: _dedupe_by_event_id(v) for k, v in out.items()}


def _dedupe_by_event_id(events: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for ev in events:
        eid = str(ev.get("event_id") or "")
        if eid and eid in seen:
            continue
        if eid:
            seen.add(eid)
        out.append(ev)
    out.sort(key=lambda e: str(e.get("event_time") or ""))
    return out


def _parse_dt(value: datetime | str) -> datetime:
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=SHANGHAI)
    return dt.astimezone(timezone.utc)


def _iter_windows(
    start_datetime: datetime | str,
    end_datetime: datetime | str,
    chunk_days: int,
) -> list[tuple[datetime, datetime]]:
    start = _parse_dt(start_datetime)
    end = _parse_dt(end_datetime)
    if end <= start:
        raise ValueError("end must be after start")
    step = timedelta(days=max(int(chunk_days), 1))
    windows: list[tuple[datetime, datetime]] = []
    cur = start
    while cur < end:
        nxt = min(cur + step, end)
        windows.append((cur, nxt))
        cur = nxt
    return windows


def _as_iso(value: datetime | str) -> str:
    if isinstance(value, datetime):
        dt = value
        if dt.tzinfo is None:
            return dt.isoformat() + "+08:00"
        return dt.isoformat()
    return str(value)


def _as_date(value: date | str) -> str:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value.isoformat()
    text = str(value)
    if "T" in text:
        return text.split("T", 1)[0]
    if len(text) == 8 and text.isdigit():
        return f"{text[:4]}-{text[4:6]}-{text[6:8]}"
    return text
