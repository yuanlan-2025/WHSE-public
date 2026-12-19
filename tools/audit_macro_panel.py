"""Create a read-only coverage/revision inventory from archived ALFRED snapshots."""
from __future__ import annotations
import argparse, json, sys
from datetime import datetime, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from whse.panel_inventory import build_macro_panel_inventory
from whse.release_linkage import load_alfred_vintages

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", default="configs/macro_series_catalog.json")
    parser.add_argument("--fred-root", default="data/raw/fred_alfred")
    parser.add_argument("--output", help="optional create-only JSON report path")
    args = parser.parse_args()
    catalog = json.loads(Path(args.catalog).read_text(encoding="utf-8"))
    vintages, snapshots = load_alfred_vintages(args.fred_root)
    report = build_macro_panel_inventory(catalog, vintages, snapshots,
        generated_at_utc=datetime.now(timezone.utc).isoformat())
    payload = json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n"
    if args.output:
        output = Path(args.output)
        output.parent.mkdir(parents=True, exist_ok=True)
        with output.open("x", encoding="utf-8") as handle:
            handle.write(payload)
    print(payload, end="")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
