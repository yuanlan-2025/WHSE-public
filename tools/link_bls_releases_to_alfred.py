"""Build a SHA-verified BLS RSS to ALFRED period/vintage linkage report."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from whse.release_linkage import build_linkage_report


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--feed-events", required=True)
    parser.add_argument("--fred-root", default="data/raw/fred_alfred")
    parser.add_argument("--out-root", default="reports/official_release_calendars")
    args = parser.parse_args()
    report = build_linkage_report(args.feed_events, args.fred_root)
    out = Path(args.out_root)
    out.mkdir(parents=True, exist_ok=True)
    stamp = Path(args.feed_events).stem.removeprefix("scheduled_release_events_")
    path = out / f"bls_alfred_linkage_{stamp}.json"
    with path.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, sort_keys=True, indent=2)
        stream.write("\n")
    print(json.dumps({
        "status": "success",
        "report": path.as_posix(),
        "fred_snapshots_verified": report["fred_snapshots_verified"],
        "unique_bls_feed_items": report["unique_bls_feed_items"],
        "linked_series_events": report["linked_series_events"],
        "feed_date_matches_first_vintage_count": report["feed_date_matches_first_vintage_count"],
        "same_calendar_date_matches": report["same_calendar_date_matches"],
        "different_calendar_date_matches": report["different_calendar_date_matches"],
        "unmatched_periods": report["unmatched_periods"],
        "strict_pit_eligible": False,
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
