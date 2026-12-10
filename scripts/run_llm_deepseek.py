#!/usr/bin/env python3
# 📡 Trading signals: https://194-242-56-10.sslip.io/m/gh
"""Run Top50 structural DeepSeek gate (requires user DEEPSEEK_API_KEY).

Viewing locked artifacts under artifacts/baseline_llm_deepseek/ needs no key.
Recomputing is personalized structural deep-processing and always needs DeepSeek.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from luojilongxia_eventcausal.llm_gate import deepseek_api_key
from luojilongxia_eventcausal.pipeline import run_study


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--config", default=str(ROOT / "configs" / "baseline_llm_deepseek.yaml"))
    p.add_argument("--out", default=str(ROOT / "artifacts" / "baseline_llm_recheck"))
    p.add_argument("--fixture", action="store_true")
    p.add_argument("--force", action="store_true")
    args = p.parse_args()
    out_norm = str(args.out).rstrip("/")
    if out_norm.endswith("artifacts/baseline_llm_deepseek") and not args.force:
        raise SystemExit(
            "Refusing to overwrite locked artifacts/baseline_llm_deepseek without --force.\n"
            "Use --out artifacts/baseline_llm_recheck (default)."
        )
    if not deepseek_api_key():
        raise SystemExit(
            "Missing DEEPSEEK_API_KEY.\n"
            "Top50 recompute is personalized structural deep-processing and needs your own key.\n"
            "To only inspect locked results (no key):\n"
            "  cat artifacts/baseline_llm_deepseek/report.md\n"
            "To recompute:\n"
            "  export DEEPSEEK_API_KEY='sk-...'\n"
            "Get a key at https://platform.deepseek.com"
        )
    run_study(args.config, out_dir=args.out, use_fixture=args.fixture)


if __name__ == "__main__":
    main()
