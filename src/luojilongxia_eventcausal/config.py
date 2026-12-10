# free signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "configs" / "baseline.yaml"
SNAPSHOT_CUTOFF = "2026-08-01"
DEFAULT_SNAPSHOT_NAME = "luojilongxia-events-ashare-20250601-20260801.tar.gz"
DEFAULT_SNAPSHOT_SHA256 = "a4eab73a8a4e5b7c23f4215b35181f8c90563b734a8434d491550cbad388d1a3"
# Prefer GitHub Release asset. Override with LUOJILONGXIA_EVENTS_SNAPSHOT_URL if needed.
DEFAULT_GITHUB_REPO = os.environ.get(
    "LUOJILONGXIA_RESEARCH_GITHUB_REPO",
    "StarSailAI/luojilongxia-eventcausal-research",
)
DEFAULT_SNAPSHOT_URL = os.environ.get(
    "LUOJILONGXIA_EVENTS_SNAPSHOT_URL",
    f"https://github.com/{DEFAULT_GITHUB_REPO}/releases/latest/download/{DEFAULT_SNAPSHOT_NAME}",
)
DEFAULT_API_BASE = os.environ.get(
    "LUOJILONGXIA_API_BASE_URL",
    "https://api.luojilongxia.com/api/v1",
).rstrip("/")


def repo_root() -> Path:
    return ROOT


def data_dir() -> Path:
    raw = os.environ.get("LUOJILONGXIA_DATA_DIR", "").strip()
    path = Path(raw) if raw else ROOT / "data" / "downloads"
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    cfg_path = Path(path) if path else DEFAULT_CONFIG
    with cfg_path.open("r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    if not isinstance(cfg, dict):
        raise ValueError(f"Invalid config: {cfg_path}")
    return cfg


def api_key() -> str | None:
    key = os.environ.get("LUOJILONGXIA_API_KEY", "").strip()
    return key or None
