"""Optional DeepSeek structural veto for public research use.

Users must supply their own DeepSeek API key via DEEPSEEK_API_KEY.
This repository never ships or reads any API secret key.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Callable

import httpx
import yaml

from .config import data_dir, repo_root
from .signals import Candidate

@dataclass
class GateJudgment:
    template_supported: str
    link_supported: str
    event_kind: str
    has_new_fact_vs_recent: str
    stale_or_repeated: str
    pre_event_already_moved: str
    action: str
    mismatch_fields: list[str]
    short_reason: str = ""

    def should_veto(self) -> bool:
        field_bad = self.template_supported == "no" or self.link_supported == "no"
        stale_priced = (
            self.stale_or_repeated == "yes"
            and self.has_new_fact_vs_recent == "no"
            and self.pre_event_already_moved == "yes"
        )
        return field_bad or stale_priced

    def passes(self, cfg: dict[str, Any]) -> bool:
        del cfg  # structural veto only; no score thresholds
        return not self.should_veto()

    def to_dict(self) -> dict[str, Any]:
        return {
            "template_supported": self.template_supported,
            "link_supported": self.link_supported,
            "event_kind": self.event_kind,
            "has_new_fact_vs_recent": self.has_new_fact_vs_recent,
            "stale_or_repeated": self.stale_or_repeated,
            "pre_event_already_moved": self.pre_event_already_moved,
            "action": self.action,
            "mismatch_fields": self.mismatch_fields,
            "short_reason": self.short_reason,
        }


def judgment_from_dict(obj: dict[str, Any]) -> GateJudgment:
    return GateJudgment(
        template_supported=str(obj.get("template_supported") or "unclear").lower(),
        link_supported=str(obj.get("link_supported") or "unclear").lower(),
        event_kind=str(obj.get("event_kind") or "unclear").lower(),
        has_new_fact_vs_recent=str(obj.get("has_new_fact_vs_recent") or "unclear").lower(),
        stale_or_repeated=str(obj.get("stale_or_repeated") or "unclear").lower(),
        pre_event_already_moved=str(obj.get("pre_event_already_moved") or "unknown").lower(),
        action=str(obj.get("action") or "keep").lower(),
        mismatch_fields=[str(x) for x in (obj.get("mismatch_fields") or [])][:4],
        short_reason=str(obj.get("short_reason") or ""),
    )


def _clip_text(value: Any, limit: int = 500) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    return text if len(text) <= limit else text[: limit - 1] + "…"


def load_gate_prompt() -> str:
    path = repo_root() / "prompts" / "llm_gate_prompt.md"
    return path.read_text(encoding="utf-8")


def load_deepseek_pricing(path: Path | None = None) -> dict[str, Any]:
    p = path or (repo_root() / "configs" / "deepseek_pricing.yaml")
    return yaml.safe_load(p.read_text(encoding="utf-8"))


def compute_cost_cny(usage: dict[str, Any], pricing: dict[str, Any] | None = None) -> float:
    cfg = pricing or load_deepseek_pricing()
    rates = cfg.get("pricing") or {}
    hit = float(usage.get("prompt_cache_hit_tokens") or 0)
    miss = float(usage.get("prompt_cache_miss_tokens") or 0)
    out = float(usage.get("completion_tokens") or 0)
    return (
        hit / 1e6 * float(rates.get("input_cache_hit_cny_per_m", 0.02))
        + miss / 1e6 * float(rates.get("input_cache_miss_cny_per_m", 1.0))
        + out / 1e6 * float(rates.get("output_cny_per_m", 2.0))
    )


def estimate_gate_cost_cny(n_calls: int, pricing: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = pricing or load_deepseek_pricing()
    est = cfg.get("estimate_defaults") or {}
    prompt = float(est.get("prompt_tokens_per_call", 820))
    cached_share = float(est.get("cached_prompt_share", 0.82))
    completion = float(est.get("completion_tokens_per_call", 180))
    n = max(int(n_calls), 0)
    if n == 0:
        return {"n_calls": 0, "total_cost_cny": 0.0}
    hit_per = prompt * cached_share
    miss_first = prompt
    miss_rest = prompt * (1.0 - cached_share)
    hit_tokens = hit_per * max(n - 1, 0)
    miss_tokens = miss_first + miss_rest * max(n - 1, 0)
    out_tokens = completion * n
    usage = {
        "prompt_cache_hit_tokens": hit_tokens,
        "prompt_cache_miss_tokens": miss_tokens,
        "completion_tokens": out_tokens,
        "prompt_tokens": hit_tokens + miss_tokens,
    }
    return {
        "n_calls": n,
        "assumptions": {
            "prompt_tokens_per_call": prompt,
            "cached_prompt_share": cached_share,
            "completion_tokens_per_call": completion,
            "thinking": "disabled",
        },
        "tokens": usage,
        "total_cost_cny": round(compute_cost_cny(usage, cfg), 6),
        "pricing": cfg.get("pricing"),
        "currency": cfg.get("currency", "CNY"),
    }


def _parse_usage(data: dict[str, Any]) -> dict[str, Any]:
    u = data.get("usage") or {}
    details = u.get("prompt_tokens_details") or {}
    cdetails = u.get("completion_tokens_details") or {}
    prompt = int(u.get("prompt_tokens") or 0)
    completion = int(u.get("completion_tokens") or 0)
    hit = int(u.get("prompt_cache_hit_tokens") or details.get("cached_tokens") or 0)
    miss = int(u.get("prompt_cache_miss_tokens") or max(prompt - hit, 0))
    return {
        "prompt_tokens": prompt,
        "completion_tokens": completion,
        "total_tokens": int(u.get("total_tokens") or (prompt + completion)),
        "prompt_cache_hit_tokens": hit,
        "prompt_cache_miss_tokens": miss,
        "reasoning_tokens": int(cdetails.get("reasoning_tokens") or 0),
    }


class UsageLedger:
    """Thread-safe append of per-call usage + optional I/O audit files."""

    def __init__(self, usage_dir: Path, *, save_io: bool = True) -> None:
        self.usage_dir = usage_dir
        self.save_io = save_io
        self.usage_dir.mkdir(parents=True, exist_ok=True)
        self.io_dir = self.usage_dir / "llm_io"
        if self.save_io:
            self.io_dir.mkdir(parents=True, exist_ok=True)
        self.jsonl_path = self.usage_dir / "llm_usage.jsonl"
        self._lock = threading.Lock()
        self.rows: list[dict[str, Any]] = []

    def record(self, row: dict[str, Any], *, prompt: str | None = None, response: str | None = None) -> None:
        with self._lock:
            self.rows.append(row)
            with self.jsonl_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            if self.save_io and (prompt is not None or response is not None):
                key = f"{row.get('trade_date')}_{row.get('instrument_id')}_{row.get('event_id')}"
                digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
                path = self.io_dir / f"{row.get('trade_date')}_{digest}.json"
                path.write_text(
                    json.dumps(
                        {
                            "meta": {k: row.get(k) for k in (
                                "trade_date", "instrument_id", "event_id", "model", "source", "cost_cny"
                            )},
                            "prompt": prompt,
                            "response": response,
                            "usage": {k: row.get(k) for k in (
                                "prompt_tokens", "completion_tokens", "prompt_cache_hit_tokens",
                                "prompt_cache_miss_tokens", "reasoning_tokens", "cost_cny",
                            )},
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )

    def summary(self, pricing: dict[str, Any] | None = None) -> dict[str, Any]:
        cfg = pricing or load_deepseek_pricing()
        api_rows = [r for r in self.rows if r.get("source") == "api"]
        local_rows = [r for r in self.rows if r.get("source") == "local_cache"]
        def _sum(key: str, rows: list[dict[str, Any]]) -> int:
            return int(sum(float(r.get(key) or 0) for r in rows))
        usage = {
            "prompt_tokens": _sum("prompt_tokens", api_rows),
            "completion_tokens": _sum("completion_tokens", api_rows),
            "prompt_cache_hit_tokens": _sum("prompt_cache_hit_tokens", api_rows),
            "prompt_cache_miss_tokens": _sum("prompt_cache_miss_tokens", api_rows),
            "reasoning_tokens": _sum("reasoning_tokens", api_rows),
        }
        total_cost = sum(float(r.get("cost_cny") or 0) for r in api_rows)
        return {
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "n_calls_total": len(self.rows),
            "n_api_calls": len(api_rows),
            "n_local_cache_hits": len(local_rows),
            "tokens": usage,
            "total_cost_cny": round(total_cost, 6),
            "currency": cfg.get("currency", "CNY"),
            "pricing": cfg.get("pricing"),
            "model": (self.rows[0].get("model") if self.rows else None),
            "thinking": "disabled",
            "files": {
                "usage_jsonl": str(self.jsonl_path),
                "io_dir": str(self.io_dir) if self.save_io else None,
            },
        }

    def write_summary(self, pricing: dict[str, Any] | None = None) -> dict[str, Any]:
        s = self.summary(pricing)
        (self.usage_dir / "llm_cost_summary.json").write_text(
            json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return s


def candidate_prompt_payload(c: Candidate) -> dict[str, Any]:
    ev = c.evidence or {}
    market = ev.get("market_context") or {"available": False}
    return {
        "trade_date": c.trade_date.isoformat(),
        "instrument_id": c.instrument_id,
        "event_time": c.event_time,
        "title": ev.get("title"),
        "summary": _clip_text(ev.get("summary"), 500),
        "mechanism_text": _clip_text(ev.get("mechanism_text"), 300),
        "relation_reason": _clip_text(ev.get("relation_reason"), 240),
        "relation_role": ev.get("relation_role"),
        "relation_direction": ev.get("relation_direction"),
        "event_family": ev.get("event_family"),
        "impact_label": ev.get("impact_label"),
        "template_id": c.template_id,
        "matched_terms": list(ev.get("matched_terms") or []),
        "related_instruments": list(ev.get("related_instruments") or [])[:5],
        "novelty_context": ev.get("novelty_context") or {},
        "market_before_event": {
            "available": bool(market.get("available")),
            "significant_pre_event_rise": bool(market.get("significant_pre_event_rise")),
            "trend_regime": market.get("trend_regime"),
            "return_5d_pct": market.get("return_5d_pct"),
            "slope_change_pct_per_day": market.get("slope_change_pct_per_day"),
            "as_of_date": market.get("as_of_date"),
        },
    }


def _extract_json_object(text: str) -> dict[str, Any]:
    raw = text.strip()
    fence = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, flags=re.S)
    if fence:
        raw = fence.group(1)
    else:
        start = raw.find("{")
        end = raw.rfind("}")
        if start < 0 or end <= start:
            raise ValueError(f"LLM response has no JSON object: {text[:300]}")
        raw = raw[start : end + 1]
    obj = json.loads(raw)
    if not isinstance(obj, dict):
        raise ValueError("LLM JSON must be an object")
    return obj


def deepseek_api_key() -> str | None:
    for name in ("DEEPSEEK_API_KEY", "DEEPSEEK_KEY"):
        val = os.environ.get(name, "").strip()
        if val:
            return val
    return None


class DeepSeekGateClient:
    """OpenAI-compatible DeepSeek chat client. Key must come from the user environment."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        base_url: str | None = None,
        model: str | None = None,
        timeout: float = 90.0,
        cache_dir: Path | None = None,
        pricing: dict[str, Any] | None = None,
        ledger: UsageLedger | None = None,
        thinking_disabled: bool = True,
    ) -> None:
        self.api_key = api_key if api_key is not None else deepseek_api_key()
        self.base_url = (
            base_url
            or os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
        ).rstrip("/")
        self.model = model or os.environ.get("DEEPSEEK_MODEL", "deepseek-v4-flash")
        self.timeout = timeout
        self.cache_dir = cache_dir or (data_dir() / "llm_gate_cache")
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.pricing = pricing or load_deepseek_pricing()
        self.ledger = ledger
        self.thinking_disabled = thinking_disabled
        self.prompt_fp = ""

    def require_key(self) -> None:
        if not self.api_key:
            raise RuntimeError(
                "Missing DEEPSEEK_API_KEY.\n"
                "This public research kit never embeds a vendor key.\n"
                "Create your own key at https://platform.deepseek.com and export:\n"
                "  export DEEPSEEK_API_KEY='sk-...'\n"
                "Optional: DEEPSEEK_MODEL / DEEPSEEK_BASE_URL"
            )

    def _cache_path(self, payload: dict[str, Any]) -> Path:
        blob = json.dumps(payload, ensure_ascii=False, sort_keys=True)
        digest = hashlib.sha256(
            f"{self.model}|{self.prompt_fp}|{blob}".encode("utf-8")
        ).hexdigest()
        return self.cache_dir / f"{digest}.json"

    def judge(self, c: Candidate, *, system_prompt: str, use_cache: bool = True) -> GateJudgment:
        self.require_key()
        if not self.prompt_fp:
            self.prompt_fp = hashlib.sha256(system_prompt.encode("utf-8")).hexdigest()[:16]
        user_payload = candidate_prompt_payload(c)
        cache_path = self._cache_path(user_payload)
        user_content = (
            "Judge this event-instrument candidate for this trading session. "
            "Return ONE JSON object only.\n"
            + json.dumps(user_payload, ensure_ascii=False, indent=2)
        )
        if use_cache and cache_path.exists():
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
            if "judgment" in cached:
                judgment_obj = cached["judgment"]
                usage = cached.get("usage") or {}
            else:
                judgment_obj = cached
                usage = {}
            j = judgment_from_dict(judgment_obj)
            if self.ledger is not None:
                row = {
                    "trade_date": c.trade_date.isoformat(),
                    "instrument_id": c.instrument_id,
                    "event_id": c.event_id,
                    "model": self.model,
                    "source": "local_cache",
                    "prompt_tokens": int(usage.get("prompt_tokens") or 0),
                    "completion_tokens": int(usage.get("completion_tokens") or 0),
                    "prompt_cache_hit_tokens": int(usage.get("prompt_cache_hit_tokens") or 0),
                    "prompt_cache_miss_tokens": int(usage.get("prompt_cache_miss_tokens") or 0),
                    "reasoning_tokens": int(usage.get("reasoning_tokens") or 0),
                    "cost_cny": 0.0,
                }
                self.ledger.record(row, prompt=None, response=None)
            return j

        url = f"{self.base_url}/chat/completions"
        body: dict[str, Any] = {
            "model": self.model,
            "temperature": 0.1,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_content},
            ],
        }
        if self.thinking_disabled:
            # V4 Flash defaults to thinking=on; disable to keep output tokens cheap/stable.
            body["thinking"] = {"type": "disabled"}
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        last_err: Exception | None = None
        for attempt in range(6):
            with httpx.Client(timeout=self.timeout, proxy=None) as client:
                resp = client.post(url, headers=headers, json=body)
            if resp.status_code == 429:
                wait = min(30, 1 + attempt * 2)
                time.sleep(wait)
                last_err = RuntimeError(f"DeepSeek rate limited: {resp.text[:200]}")
                continue
            if resp.status_code in (502, 503):
                time.sleep(1 + attempt)
                last_err = RuntimeError(f"DeepSeek server {resp.status_code}: {resp.text[:200]}")
                continue
            if resp.status_code >= 400:
                raise RuntimeError(f"DeepSeek HTTP {resp.status_code}: {resp.text[:400]}")
            data = resp.json()
            content = data["choices"][0]["message"]["content"]
            obj = _extract_json_object(content)
            usage = _parse_usage(data)
            cost = compute_cost_cny(usage, self.pricing)
            cache_path.write_text(
                json.dumps({"judgment": obj, "usage": usage}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            if self.ledger is not None:
                row = {
                    "trade_date": c.trade_date.isoformat(),
                    "instrument_id": c.instrument_id,
                    "event_id": c.event_id,
                    "model": self.model,
                    "source": "api",
                    **usage,
                    "cost_cny": round(cost, 8),
                }
                self.ledger.record(
                    row,
                    prompt=system_prompt + "\n\n---\n\n" + user_content,
                    response=content,
                )
            return judgment_from_dict(obj)
        raise RuntimeError(f"DeepSeek request failed after retries: {last_err}")


def _attach_judgment(c: Candidate, j: GateJudgment) -> Candidate:
    return Candidate(
        trade_date=c.trade_date,
        instrument_id=c.instrument_id,
        event_id=c.event_id,
        event_time=c.event_time,
        template_id=c.template_id,
        mechanism_score=c.mechanism_score,
        impact_strength=c.impact_strength,
        evidence={
            **(c.evidence or {}),
            "gate": j.to_dict(),
        },
        rank_score=c.rank_score,
    )


def apply_gate(
    candidates: list[Candidate],
    gate_cfg: dict[str, Any],
    judge_fn: Callable[[Candidate], GateJudgment],
) -> list[Candidate]:
    """Preserve rule order and only veto high-confidence stale/price-in events."""
    min_mech = float(gate_cfg.get("min_mechanism_for_trade", 0.45))
    max_after = int(gate_cfg.get("max_entries_after", 10))
    workers = int(gate_cfg.get("workers", 1))

    pending = [c for c in candidates if c.mechanism_score >= min_mech]
    judgments: dict[tuple[str, str, str], GateJudgment] = {}

    def _key(c: Candidate) -> tuple[str, str, str]:
        return (c.trade_date.isoformat(), c.instrument_id, c.event_id)

    if workers <= 1 or len(pending) <= 1:
        for i, c in enumerate(pending, 1):
            judgments[_key(c)] = judge_fn(c)
            if i % 50 == 0 or i == len(pending):
                print(f"[gate] judged {i}/{len(pending)}", flush=True)
    else:
        print(f"[gate] parallel judge workers={workers} n={len(pending)}", flush=True)
        done = 0
        with ThreadPoolExecutor(max_workers=workers) as pool:
            futs = {pool.submit(judge_fn, c): c for c in pending}
            for fut in as_completed(futs):
                c = futs[fut]
                judgments[_key(c)] = fut.result()
                done += 1
                if done % 100 == 0 or done == len(pending):
                    print(f"[gate] judged {done}/{len(pending)}", flush=True)

    by_day: dict[date, list[Candidate]] = {}
    for c in pending:
        by_day.setdefault(c.trade_date, []).append(c)

    out: list[Candidate] = []
    for td in sorted(by_day):
        picked = 0
        seen: set[str] = set()
        for c in by_day[td]:
            j = judgments[_key(c)]
            if not j.passes(gate_cfg):
                continue
            if c.instrument_id in seen:
                continue
            out.append(_attach_judgment(c, j))
            seen.add(c.instrument_id)
            picked += 1
            if picked >= max_after:
                break
    return out


def run_deepseek_gate(
    candidates: list[Candidate],
    gate_cfg: dict[str, Any],
    *,
    usage_dir: Path | None = None,
) -> list[Candidate]:
    pricing = load_deepseek_pricing()
    ledger = None
    if usage_dir is not None:
        usage_dir = Path(usage_dir)
        usage_dir.mkdir(parents=True, exist_ok=True)
        # fresh ledger file for this run
        jsonl = usage_dir / "llm_usage.jsonl"
        if jsonl.exists():
            jsonl.unlink()
        ledger = UsageLedger(usage_dir, save_io=bool(gate_cfg.get("save_io", True)))
        pending_n = sum(1 for c in candidates if c.mechanism_score >= float(gate_cfg.get("min_mechanism_for_trade", 0.45)))
        est = estimate_gate_cost_cny(pending_n, pricing)
        (usage_dir / "llm_cost_estimate.json").write_text(
            json.dumps(est, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(
            f"[gate] cost estimate (thinking off): n≈{pending_n}, "
            f"~¥{est['total_cost_cny']:.4f} CNY",
            flush=True,
        )

    client = DeepSeekGateClient(
        model=gate_cfg.get("model"),
        base_url=gate_cfg.get("base_url"),
        pricing=pricing,
        ledger=ledger,
        thinking_disabled=bool(gate_cfg.get("thinking_disabled", True)),
    )
    prompt = load_gate_prompt()
    use_cache = bool(gate_cfg.get("use_cache", True))
    if "workers" not in gate_cfg:
        gate_cfg = {**gate_cfg, "workers": int(os.environ.get("DEEPSEEK_GATE_WORKERS", "80"))}

    def _judge(c: Candidate) -> GateJudgment:
        return client.judge(c, system_prompt=prompt, use_cache=use_cache)

    out = apply_gate(candidates, gate_cfg, _judge)
    if ledger is not None:
        summary = ledger.write_summary(pricing)
        print(
            f"[gate] actual API cost: ¥{summary['total_cost_cny']:.4f} CNY "
            f"(api={summary['n_api_calls']}, local_cache={summary['n_local_cache_hits']})",
            flush=True,
        )
    return out
