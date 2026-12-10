# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import httpx

from luojilongxia_eventcausal.api_client import (
    ApiKeyRequiredError,
    LuoJiLongXiaClient,
    group_events_by_instrument,
    _iter_windows,
)
from luojilongxia_eventcausal.event_store import EventStore


def test_iter_windows_chunks_long_range():
    start = datetime(2026, 8, 1, tzinfo=timezone.utc)
    end = start + timedelta(days=20)
    windows = _iter_windows(start, end, 7)
    assert len(windows) == 3
    assert windows[0][0] == start
    assert windows[-1][1] == end


def test_group_events_by_instrument():
    events = [
        {
            "event_id": "e1",
            "instrument_ids": ["cn:SSE.600519"],
            "related_instruments": [{"instrument_id": "cn:SZSE.000858"}],
            "event_time": "2026-08-02T10:00:00+08:00",
        },
        {
            "event_id": "e1",
            "instrument_ids": ["cn:SSE.600519"],
            "event_time": "2026-08-02T10:00:00+08:00",
        },
    ]
    grouped = group_events_by_instrument(events)
    assert set(grouped) == {"cn:SSE.600519", "cn:SZSE.000858"}
    assert len(grouped["cn:SSE.600519"]) == 1


def test_group_recent_event_expands_instrument_link_fields():
    grouped = group_events_by_instrument([
        {
            "event_id": "e1",
            "event_time": "2026-08-02T10:00:00+08:00",
            "instrument_ids": ["cn:SSE.600519"],
            "instrument_links": [{
                "instrument_id": "cn:SSE.600519",
                "role": "direct",
                "direction": "positive",
                "impact_strength": 0.45,
                "reason": "利润增长",
            }],
        }
    ])
    event = grouped["cn:SSE.600519"][0]
    assert event["relation_role"] == "direct"
    assert event["relation_direction"] == "positive"
    assert event["impact_strength"] == 0.45
    assert event["relation_reason"] == "利润增长"


def test_recent_events_pagination_and_chunking(tmp_path, monkeypatch):
    calls = {"n": 0}

    def fake_get(url: str, *, use_cache: bool = True):
        calls["n"] += 1
        # page query is present in url
        page = 1
        if "page=2" in url:
            page = 2
        if page == 1:
            return {
                "page": 1,
                "has_more": True,
                "events": [{"event_id": f"a{calls['n']}", "instrument_ids": ["cn:SSE.600000"]}],
            }
        return {
            "page": 2,
            "has_more": False,
            "events": [{"event_id": f"b{calls['n']}", "instrument_ids": ["cn:SSE.600000"]}],
        }

    client = LuoJiLongXiaClient(api_key_value="lx_live_test", cache_dir=tmp_path)
    monkeypatch.setattr(client, "_get_json", fake_get)
    events = client.recent_events(
        "2026-08-02T00:00:00+08:00",
        "2026-08-16T00:00:00+08:00",
        page_size=100,
        use_cache=False,
    )
    assert len(events) >= 2
    assert calls["n"] >= 4


def test_post_cutoff_research_uses_instrument_events(tmp_path):
    calls: list[str] = []

    class Client:
        def instrument_events(self, instrument_id, start, end, require_key=True):
            calls.append(instrument_id)
            return [{
                "event_id": f"event-{instrument_id}",
                "event_time": "2026-08-02T10:00:00+08:00",
            }]

        def recent_events(self, *args, **kwargs):
            raise AssertionError("research path must not call recent-events")

    store = EventStore(
        client=Client(),
        snapshot_path=tmp_path / "snapshot.tar.gz",
        extracted_dir=tmp_path / "snapshot",
    )
    grouped = store.fetch_live_events_by_instrument(
        "2026-08-02T00:00:00+08:00",
        "2026-08-03T00:00:00+08:00",
        instruments={"cn:SSE.600519"},
    )
    assert calls == ["cn:SSE.600519"]
    assert list(grouped) == ["cn:SSE.600519"]


def test_require_key_message():
    client = LuoJiLongXiaClient(api_key_value="")
    try:
        client.require_key()
        raised = False
    except ApiKeyRequiredError as exc:
        raised = True
        assert "LUOJILONGXIA_API_KEY" in str(exc)
        assert "does not auto-load" in str(exc)
    assert raised


def test_get_json_retries_on_429(tmp_path):
    responses = [
        httpx.Response(429, headers={"Retry-After": "0"}, text="rate"),
        httpx.Response(200, json={"ok": True, "events": [], "has_more": False}),
    ]

    class Transport(httpx.BaseTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            return responses.pop(0)

    client = LuoJiLongXiaClient(api_key_value="lx_live_test", cache_dir=tmp_path, max_retries=3)
    original_client = httpx.Client

    class PatchedClient(original_client):
        def __init__(self, *args, **kwargs):
            kwargs = dict(kwargs)
            kwargs["transport"] = Transport()
            kwargs.pop("proxy", None)
            super().__init__(*args, **kwargs)

    httpx.Client = PatchedClient  # type: ignore[misc]
    try:
        data = client._get_json("https://example.invalid/test", use_cache=False)
    finally:
        httpx.Client = original_client  # type: ignore[misc]
    assert data["ok"] is True
