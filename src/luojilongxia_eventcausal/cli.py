from __future__ import annotations

import argparse
import json
from pathlib import Path

from .pipeline import prepare_data, run_study

LOCKED_ARTIFACT_SUFFIXES = (
    "artifacts/baseline",
    "artifacts/baseline_llm_deepseek",
)


def _guard_locked_out(out: str | None, *, force: bool) -> None:
    if not out:
        return
    out_norm = str(out).rstrip("/")
    if any(out_norm.endswith(p) for p in LOCKED_ARTIFACT_SUFFIXES) and not force:
        raise SystemExit(
            f"Refusing to overwrite locked artifact dir {out} without --force"
        )


def prepare_data_main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Prepare EventCausal research data")
    p.add_argument("--fixture", action="store_true", help="Use tiny fixture only")
    p.add_argument("--download-market", action="store_true", help="Download bootstrap market bars")
    args = p.parse_args(argv)
    info = prepare_data(use_fixture=args.fixture, download_market=args.download_market)
    print(json.dumps(info, ensure_ascii=False, indent=2))


def run_baseline_main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Run EventCausal baseline")
    p.add_argument("--config", default=None)
    p.add_argument("--out", default="artifacts/baseline_recheck")
    p.add_argument("--fixture", action="store_true")
    p.add_argument("--force", action="store_true")
    args = p.parse_args(argv)
    _guard_locked_out(args.out, force=args.force)
    run_study(args.config, out_dir=args.out, use_fixture=args.fixture)


def run_study_main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Run a custom EventCausal study")
    p.add_argument("--config", required=True)
    p.add_argument("--out", required=True, help="Output artifact dir")
    p.add_argument("--fixture", action="store_true")
    p.add_argument("--force", action="store_true")
    args = p.parse_args(argv)
    _guard_locked_out(args.out, force=args.force)
    run_study(args.config, out_dir=args.out, use_fixture=args.fixture)


if __name__ == "__main__":
    run_baseline_main()
