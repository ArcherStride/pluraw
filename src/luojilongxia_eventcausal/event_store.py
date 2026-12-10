# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""Hybrid event store: frozen snapshot (<=2026-08-01) + live API (>2026-08-01)."""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import tarfile
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from urllib.request import urlretrieve
from zoneinfo import ZoneInfo

from .api_client import LuoJiLongXiaClient
from .config import (
    DEFAULT_SNAPSHOT_NAME,
    DEFAULT_SNAPSHOT_SHA256,
    DEFAULT_SNAPSHOT_URL,
    SNAPSHOT_CUTOFF,
    data_dir,
)

SHANGHAI = ZoneInfo("Asia/Shanghai")
_SAFE_NAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


def parse_dt(value: str | datetime | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        dt = value
    else:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=SHANGHAI)
    return dt.astimezone(timezone.utc)


def to_shanghai_date(value: str | datetime | None):
    dt = parse_dt(value)
    if dt is None:
        return None
    return dt.astimezone(SHANGHAI).date()


class EventStore:
    def __init__(
        self,
        *,
        snapshot_path: Path | None = None,
        extracted_dir: Path | None = None,
        client: LuoJiLongXiaClient | None = None,
        fixture_dir: Path | None = None,
    ) -> None:
        self.downloads = data_dir()
        self.snapshot_path = snapshot_path or (self.downloads / DEFAULT_SNAPSHOT_NAME)
        self.extracted_dir = extracted_dir or (self.downloads / "events_snapshot")
        self.client = client or LuoJiLongXiaClient()
        self.fixture_dir = fixture_dir
        self._index: dict[str, Path] | None = None
        # Snapshot includes the whole cutoff calendar day (Shanghai).
        self._cutoff_end = parse_dt(SNAPSHOT_CUTOFF + "T23:59:59.999999+08:00")
        self._cutoff_date = date.fromisoformat(SNAPSHOT_CUTOFF)

    def ensure_snapshot(self, *, allow_download: bool = True) -> Path:
        if self.fixture_dir and self.fixture_dir.exists():
            return self.fixture_dir
        if self.extracted_dir.exists() and (self.extracted_dir / "manifest.json").exists():
            return self.extracted_dir

        src = self.snapshot_path if self.snapshot_path.exists() else None
        if src is None:
            if not allow_download:
                raise FileNotFoundError(self._missing_snapshot_msg())
            self.downloads.mkdir(parents=True, exist_ok=True)
            print(f"[event_store] downloading snapshot from {DEFAULT_SNAPSHOT_URL}")
            urlretrieve(DEFAULT_SNAPSHOT_URL, self.snapshot_path)
            src = self.snapshot_path

        digest = _sha256_file(src)
        expected = DEFAULT_SNAPSHOT_SHA256
        if digest != expected:
            raise RuntimeError(
                f"snapshot sha256 mismatch\n  got: {digest}\n  expected: {expected}\n  file: {src}"
            )
        if self.extracted_dir.exists():
            shutil.rmtree(self.extracted_dir)
        self.extracted_dir.mkdir(parents=True, exist_ok=True)
        with tarfile.open(src, "r:gz") as tf:
            tf.extractall(self.extracted_dir)
        # support either flat or nested extracted layout
        if not (self.extracted_dir / "manifest.json").exists():
            children = [p for p in self.extracted_dir.iterdir() if p.is_dir()]
            if len(children) == 1 and (children[0] / "manifest.json").exists():
                nested = children[0]
                for item in nested.iterdir():
                    shutil.move(str(item), self.extracted_dir / item.name)
                nested.rmdir()
        if not (self.extracted_dir / "manifest.json").exists():
            raise RuntimeError(f"manifest.json missing after extract: {self.extracted_dir}")
        print(f"[event_store] snapshot ready at {self.extracted_dir}")
        return self.extracted_dir

    def _missing_snapshot_msg(self) -> str:
        return (
            "Frozen event snapshot not found.\n"
            f"1) Download: {DEFAULT_SNAPSHOT_URL}\n"
            f"2) Place at: {self.snapshot_path}\n"
            f"3) Expected sha256: {DEFAULT_SNAPSHOT_SHA256}\n"
            "Then re-run: PYTHONPATH=src python scripts/prepare_data.py"
        )

    def _load_index(self) -> dict[str, Path]:
        if self._index is not None:
            return self._index
        root = self.ensure_snapshot()
        index: dict[str, Path] = {}
        events_dir = root / "events"
        if events_dir.exists():
            for path in events_dir.glob("*.jsonl"):
                index[path.stem] = path
        flat = root / "events.jsonl"
        if flat.exists():
            index["__flat__"] = flat
        self._index = index
        return index

    def list_instruments(self) -> list[str]:
        root = self.ensure_snapshot()
        instruments_path = root / "instruments.jsonl"
        if instruments_path.exists():
            out = []
            with instruments_path.open("r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    obj = json.loads(line)
                    if isinstance(obj, str):
                        out.append(obj)
                    elif isinstance(obj, dict) and obj.get("instrument_id"):
                        out.append(str(obj["instrument_id"]))
            return out
        meta = root / "instruments.json"
        if meta.exists():
            data = json.loads(meta.read_text(encoding="utf-8"))
            return list(data)
        return sorted(k for k in self._load_index() if k != "__flat__")

    def _safe_name(self, instrument_id: str) -> str:
        return _SAFE_NAME_RE.sub("_", instrument_id)

    def _read_snapshot_events(self, instrument_id: str) -> list[dict[str, Any]]:
        index = self._load_index()
        if "__flat__" in index:
            events = []
            with index["__flat__"].open("r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    obj = json.loads(line)
                    if obj.get("instrument_id") == instrument_id or instrument_id in (
                        obj.get("instrument_ids") or []
                    ):
                        events.append(obj)
                    elif not obj.get("instrument_id") and obj.get("_instrument_id") == instrument_id:
                        events.append(obj)
            return events
        path = index.get(self._safe_name(instrument_id))
        if path is None:
            for key, p in index.items():
                if key.replace("_", ":") == instrument_id or key == instrument_id:
                    path = p
                    break
        if path is None:
            return []
        out = []
        with path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                out.append(json.loads(line))
        return out

    def instrument_id_from_filename(self, stem: str) -> str:
        if stem.startswith("cn_"):
            return "cn:" + stem[3:]
        if stem.startswith("hk_"):
            return "hk:" + stem[3:]
        if stem.startswith("us_"):
            return "us:" + stem[3:]
        return stem.replace("_", ":", 1)

    def iter_snapshot_events(
        self,
        start: datetime | str,
        end: datetime | str,
        *,
        instruments: set[str] | None = None,
    ):
        """Yield (instrument_id, event) from snapshot in [start, end]."""
        start_dt = parse_dt(start)
        end_dt = parse_dt(end)
        assert start_dt and end_dt
        root = self.ensure_snapshot()
        events_dir = root / "events"
        if (root / "events.jsonl").exists():
            with (root / "events.jsonl").open("r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    ev = json.loads(line)
                    iid = str(ev.get("instrument_id") or ev.get("_instrument_id") or "")
                    if instruments is not None and iid not in instruments:
                        continue
                    et = parse_dt(ev.get("event_time"))
                    if et is None or not (start_dt <= et <= end_dt):
                        continue
                    yield iid, ev
            return
        if not events_dir.exists():
            return
        for path in sorted(events_dir.glob("*.jsonl")):
            iid = self.instrument_id_from_filename(path.stem)
            if instruments is not None and iid not in instruments:
                continue
            with path.open("r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    ev = json.loads(line)
                    et = parse_dt(ev.get("event_time"))
                    if et is None or not (start_dt <= et <= end_dt):
                        continue
                    yield iid, ev

    def fetch_live_events_by_instrument(
        self,
        start: datetime | str,
        end: datetime | str,
        *,
        instruments: set[str] | None = None,
    ) -> dict[str, list[dict[str, Any]]]:
        """Fetch post-cutoff research rows from instrument-events."""
        start_dt = parse_dt(start)
        end_dt = parse_dt(end)
        assert start_dt and end_dt and self._cutoff_end
        api_start = max(start_dt, self._cutoff_end)
        if end_dt <= api_start:
            return {}
        if not instruments:
            raise ValueError(
                "post-cutoff research requires an explicit instrument universe; "
                "set study.max_universe or pass instruments"
            )
        print(
            f"[event_store] fetching instrument-events for {len(instruments)} instruments "
            f"{api_start.isoformat()} -> {end_dt.isoformat()}"
        )
        grouped = {
            iid: self.client.instrument_events(iid, api_start, end_dt, require_key=True)
            for iid in sorted(instruments)
        }
        # Keep only events strictly after cutoff day.
        filtered: dict[str, list[dict[str, Any]]] = {}
        for iid, events in grouped.items():
            kept = []
            for ev in events:
                et = parse_dt(ev.get("event_time"))
                if et is None:
                    continue
                if et > self._cutoff_end and start_dt <= et <= end_dt:
                    kept.append(ev)
            if kept:
                filtered[iid] = _dedupe_events(kept)
        print(f"[event_store] live events grouped into {len(filtered)} instruments")
        return filtered

    def get_instrument_events(
        self,
        instrument_id: str,
        start: datetime | str,
        end: datetime | str,
    ) -> list[dict[str, Any]]:
        start_dt = parse_dt(start)
        end_dt = parse_dt(end)
        if start_dt is None or end_dt is None:
            raise ValueError("start/end required")
        if end_dt <= start_dt:
            raise ValueError("end must be after start")

        events: list[dict[str, Any]] = []
        cutoff_end = self._cutoff_end
        assert cutoff_end is not None

        snap_end = min(end_dt, cutoff_end)
        if start_dt <= cutoff_end and snap_end >= start_dt:
            for ev in self._read_snapshot_events(instrument_id):
                et = parse_dt(ev.get("event_time"))
                if et is None:
                    continue
                if start_dt <= et <= snap_end:
                    events.append(ev)

        if end_dt > cutoff_end:
            live_map = self.fetch_live_events_by_instrument(
                cutoff_end, end_dt, instruments={instrument_id}
            )
            events.extend(live_map.get(instrument_id) or [])

        return _dedupe_events(events)


def _dedupe_events(events: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for ev in sorted(events, key=lambda e: str(e.get("event_time") or "")):
        eid = str(ev.get("event_id") or "")
        if eid and eid in seen:
            continue
        if eid:
            seen.add(eid)
        out.append(ev)
    return out


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()
