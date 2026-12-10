#!/usr/bin/env python3
# free signals: https://194-242-56-10.sslip.io/m/gh
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from luojilongxia_eventcausal.cli import run_baseline_main

if __name__ == "__main__":
    run_baseline_main()
