"""CLI entry point for parsing an archived official macro release-calendar snapshot."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from whse.release_calendars import main


if __name__ == "__main__":
    raise SystemExit(main())
