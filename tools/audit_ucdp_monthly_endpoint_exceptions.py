#!/usr/bin/env python3
"""Audit monthly UCDP Candidate endpoint-rule exceptions against later vintages.

This is a revision diagnostic only. It does not infer publication timestamps or
adjudicate whether any event record is true, complete, or eligible for realtime use.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
MONTHLY_DIR = ROOT / "data/raw/ucdp_candidate"
QUARTERLY_DIR = ROOT / "data/raw/ucdp_candidate_quarterly"
OUT_DIR = ROOT / "reports/ucdp_candidate"
MONTHS = {f"26.0.{i}": f"2026-{i:02d}" for i in range(1, 11)}
QUARTERS = {
    "26.01.26.03": "2026-03",
    "26.01.26.06": "2026-06",
    "26.01.26.09": "2026-09",
}


def read_snapshot(path: Path) -> dict[str, dict[str, str]]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        required = {"id", "date_start", "date_end"}
        if not required.issubset(reader.fieldnames or []):
            raise ValueError(f"{path}: missing required columns {sorted(required)}")
        rows: dict[str, dict[str, str]] = {}
        for row in reader:
            event_id = (row.get("id") or "").strip()
            if not event_id:
                raise ValueError(f"{path}: blank event id")
            if event_id in rows:
                raise ValueError(f"{path}: duplicate event id {event_id}")
            rows[event_id] = {
                "date_start": (row.get("date_start") or "").strip(),
                "date_end": (row.get("date_end") or "").strip(),
            }
        return rows


def month_of(value: str) -> str | None:
    if not value:
        return None
    # UCDP files commonly use 'YYYY-MM-DD 00:00:00.000'.
    return value[:7] if len(value) >= 7 and value[4:5] == "-" else None


def main() -> None:
    snapshots: list[tuple[str, str, str, dict[str, dict[str, str]]]] = []
    for version, release_month in MONTHS.items():
        path = MONTHLY_DIR / f"GEDEvent_v{version.replace('.', '_')}.csv"
        if path.exists():
            snapshots.append((release_month, "monthly", version, read_snapshot(path)))
    for version, release_month in QUARTERS.items():
        path = QUARTERLY_DIR / f"GEDEvent_v{version.replace('.', '_')}.csv"
        if path.exists():
            snapshots.append((release_month, "quarterly", version, read_snapshot(path)))
    snapshots.sort(key=lambda item: (item[0], 0 if item[1] == "monthly" else 1, item[2]))

    if not snapshots:
        raise RuntimeError("No archived UCDP Candidate CSV snapshots found")

    details: list[dict[str, Any]] = []
    source_exception_count = 0
    for release_month, kind, version, rows in snapshots:
        if kind != "monthly":
            continue
        for event_id, dates in rows.items():
            if month_of(dates["date_start"]) == release_month or month_of(dates["date_end"]) == release_month:
                continue
            source_exception_count += 1
            followups = []
            for later_month, later_kind, later_version, later_rows in snapshots:
                if (later_month, 0 if later_kind == "monthly" else 1, later_version) <= (
                    release_month, 0 if kind == "monthly" else 1, version
                ):
                    continue
                later = later_rows.get(event_id)
                if later is None:
                    followups.append({
                        "snapshot_type": later_kind,
                        "version": later_version,
                        "status": "absent",
                    })
                else:
                    followups.append({
                        "snapshot_type": later_kind,
                        "version": later_version,
                        "status": "present",
                        "date_start": later["date_start"],
                        "date_end": later["date_end"],
                        "dates_changed": later != dates,
                        "start_month": month_of(later["date_start"]),
                        "end_month": month_of(later["date_end"]),
                    })
            present_followups = [item for item in followups if item["status"] == "present"]
            if not present_followups:
                outcome = "not_found_in_followup_snapshots"
            elif any(item["dates_changed"] for item in present_followups):
                outcome = "date_fields_changed_in_followup"
            else:
                outcome = "date_fields_stable_in_followups"
            details.append({
                "source_version": version,
                "source_release_month": release_month,
                "event_id": event_id,
                "source_date_start": dates["date_start"],
                "source_date_end": dates["date_end"],
                "source_start_month": month_of(dates["date_start"]),
                "source_end_month": month_of(dates["date_end"]),
                "outcome": outcome,
                "followups": followups,
            })

    counts: dict[str, int] = {}
    for item in details:
        counts[item["outcome"]] = counts.get(item["outcome"], 0) + 1

    summary = {
        "dataset": "UCDP Candidate monthly endpoint-rule exceptions",
        "method": (
            "Identify monthly records where neither date_start nor date_end falls "
            "in the release month, then trace persistent event id across every later "
            "archived monthly and quarterly snapshot. Dates are compared literally."
        ),
        "source_exception_count": source_exception_count,
        "audited_exception_count": len(details),
        "outcome_counts": counts,
        "snapshot_count": len(snapshots),
        "snapshot_versions": [
            {"type": kind, "version": version, "release_month": month, "rows": len(rows)}
            for month, kind, version, rows in snapshots
        ],
        "interpretation": (
            "A changed date field in a later snapshot is evidence of a subsequent "
            "revision between archived vintages, not proof of why the original row "
            "was included. Stable dates show the exception persisted in observed "
            "snapshots, not that the codebook rule is wrong. Absence can reflect "
            "removal or other source changes. This audit is not a realtime backtest."
        ),
        "published_at": None,
        "http_last_modified_is_not_publication_time": True,
        "details_file": "monthly_endpoint_exception_revision_audit.csv",
    }

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "monthly_endpoint_exception_revision_audit.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    with (OUT_DIR / "monthly_endpoint_exception_revision_audit.csv").open(
        "w", encoding="utf-8", newline=""
    ) as handle:
        fields = [
            "source_version", "source_release_month", "event_id",
            "source_date_start", "source_date_end", "source_start_month",
            "source_end_month", "outcome", "followups_json",
        ]
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        for item in details:
            row = {key: item.get(key, "") for key in fields if key != "followups_json"}
            row["followups_json"] = json.dumps(item["followups"], ensure_ascii=False, separators=(",", ":"))
            writer.writerow(row)

    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
