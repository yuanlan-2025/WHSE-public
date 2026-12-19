"""Auditable linkage between BLS RSS release items and ALFRED monthly vintages.

This is a period/vintage association only. ALFRED vintage dates are date-granular
and do not establish intraday publication or endpoint availability.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date, datetime
from pathlib import Path


def _inside(root: Path, relative: str) -> Path:
    candidate = root / relative
    try:
        unresolved = candidate.absolute().relative_to(root)
    except ValueError as exc:
        raise ValueError(f"path escapes data root: {relative}") from exc
    cursor = root
    for part in unresolved.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError(f"symlink path is not permitted: {relative}")
    path = candidate.resolve(strict=True)
    if not path.is_relative_to(root):
        raise ValueError(f"path escapes data root: {relative}")
    return path


def _read_json(path: Path, label: str) -> tuple[dict, bytes]:
    body = path.read_bytes()
    try:
        value = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"{label} is not valid UTF-8 JSON: {path}") from exc
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object: {path}")
    return value, body


def _sha256(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def _month(value: str | None) -> str | None:
    if not value:
        return None
    try:
        return datetime.strptime(value, "%B %Y").strftime("%Y-%m")
    except ValueError:
        return None


def load_alfred_vintages(fred_root: str | Path) -> tuple[dict, list[dict]]:
    """Load all archived output_type 2/3 snapshots after SHA-256 verification."""
    root = Path(fred_root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("fred_root must be a directory")
    repo_root = root.parents[2]
    vintages: dict[tuple[str, str], dict[str, float]] = {}
    snapshots = []
    indexes = sorted(root.glob("*/*/index.json"))
    if not indexes:
        raise ValueError("no archived FRED/ALFRED index.json files found")
    for index_path in indexes:
        index, index_body = _read_json(index_path, "ALFRED index")
        index_version = str(index.get("index_version") or "1.0")
        if index_version not in {"1.0", "1.1"}:
            raise ValueError(f"unsupported ALFRED index version {index_version!r}: {index_path}")
        output_type = index.get("output_type", 2)
        if output_type not in (2, 3):
            continue
        retrieved = index.get("retrieved_at_utc")
        entries = index.get("series")
        if not isinstance(entries, list):
            raise ValueError(f"ALFRED index series list is invalid: {index_path}")
        if index_version == "1.1" and index.get("series_count") != len(entries):
            raise ValueError(f"ALFRED index series count mismatch: {index_path}")
        for entry in entries:
            if not isinstance(entry, dict):
                raise ValueError(f"invalid ALFRED series entry: {index_path}")
            sid = entry.get("series_id")
            if not sid:
                raise ValueError(f"series entry missing series_id: {index_path}")
            manifest_path = _inside(repo_root, entry.get("manifest", ""))
            manifest, manifest_body = _read_json(manifest_path, "ALFRED series manifest")
            if index_version == "1.1":
                expected_manifest_digest = str(entry.get("manifest_sha256") or "").lower()
                if len(expected_manifest_digest) != 64 or _sha256(manifest_body) != expected_manifest_digest:
                    raise ValueError(f"ALFRED manifest SHA-256 mismatch: {manifest_path}")
            raw_path = _inside(repo_root, manifest.get("snapshot_path", ""))
            body = raw_path.read_bytes()
            digest = _sha256(body)
            if digest != entry.get("sha256") or digest != manifest.get("snapshot_sha256"):
                raise ValueError(f"FRED snapshot SHA-256 mismatch: {raw_path}")
            if manifest.get("series_id") != sid:
                raise ValueError(f"series ID mismatch in manifest: {manifest_path}")
            if index_version == "1.1":
                if (entry.get("snapshot") != manifest.get("snapshot_path")
                        or manifest.get("output_type") != output_type
                        or manifest.get("realtime_start") != index.get("realtime_start")
                        or manifest.get("realtime_end") != index.get("realtime_end")
                        or manifest.get("retrieved_at_utc") != retrieved):
                    raise ValueError(f"ALFRED index and manifest metadata mismatch: {manifest_path}")
                if len(body) != int(manifest.get("snapshot_bytes", -1)):
                    raise ValueError(f"ALFRED snapshot byte count mismatch: {raw_path}")
            snapshot, _ = _read_json(raw_path, "ALFRED snapshot")
            rows = snapshot.get("rows")
            if not isinstance(rows, list):
                raise ValueError(f"FRED snapshot rows missing or invalid: {raw_path}")
            if index_version == "1.1":
                if (snapshot.get("source") != "FRED_ALFRED"
                        or snapshot.get("series_id") != sid
                        or snapshot.get("output_type") != output_type
                        or snapshot.get("realtime_start") != manifest.get("realtime_start")
                        or snapshot.get("realtime_end") != manifest.get("realtime_end")
                        or snapshot.get("retrieved_at_utc") != retrieved
                        or len(rows) != int(entry.get("rows", -1))):
                    raise ValueError(f"ALFRED snapshot metadata or row count mismatch: {raw_path}")
            for row in rows:
                if not isinstance(row, dict) or row.get("series_id") != sid:
                    raise ValueError(f"row series ID mismatch in {raw_path}")
                period = row.get("period")
                vintage_date = row.get("availability_date")
                if not period or not vintage_date:
                    raise ValueError(f"row missing period or availability_date in {raw_path}")
                date.fromisoformat(vintage_date)
                if len(period) != 7 or period[4] != "-":
                    raise ValueError(f"invalid monthly period {period!r} in {raw_path}")
                date.fromisoformat(period + "-01")
                key = (sid, period)
                by_date = vintages.setdefault(key, {})
                value = float(row["value"])
                previous = by_date.get(vintage_date)
                if previous is not None and previous != value:
                    raise ValueError(f"conflicting ALFRED values for {sid} {period} {vintage_date}")
                by_date[vintage_date] = value
            snapshots.append({
                "index_path": index_path.relative_to(repo_root).as_posix(),
                "index_version": index_version,
                "index_sha256": _sha256(index_body),
                "manifest_path": manifest_path.relative_to(repo_root).as_posix(),
                "manifest_sha256": _sha256(manifest_body),
                "snapshot_path": raw_path.relative_to(repo_root).as_posix(),
                "retrieved_at_utc": retrieved,
                "output_type": output_type,
                "series_id": sid,
                "snapshot_sha256": digest,
                "rows": len(rows),
            })
    return vintages, snapshots


def link_bls_events(events: list[dict], vintages: dict) -> list[dict]:
    """Join explicit BLS reference months to same-period ALFRED observations."""
    linked = []
    for event in events:
        if event.get("source_id") not in {"bls_cpi_rss", "bls_employment_rss"}:
            continue
        period = _month(event.get("reference_period"))
        for sid in event.get("series_ids", []):
            history = vintages.get((sid, period), {}) if period else {}
            dates = sorted(history)
            feed_time = event.get("feed_published_at")
            feed_date = feed_time[:10] if feed_time else None
            match = "not_comparable"
            first_match = None
            if feed_date and dates:
                match = "same_calendar_date" if feed_date in history else "different_calendar_date"
                first_match = feed_date == dates[0]
            linked.append({
                "event_id": event.get("event_id"),
                "source_id": event.get("source_id"),
                "event_title": event.get("event_title"),
                "reference_period": event.get("reference_period"),
                "observation_period": period,
                "series_id": sid,
                "feed_published_at": feed_time,
                "first_observed_by_whse_at": event.get("first_observed_by_whse_at"),
                "alfred_vintage_count": len(dates),
                "alfred_first_vintage_date": dates[0] if dates else None,
                "alfred_first_vintage_value": history[dates[0]] if dates else None,
                "alfred_latest_vintage_date": dates[-1] if dates else None,
                "alfred_latest_vintage_value": history[dates[-1]] if dates else None,
                "feed_date_vs_alfred_vintage_date": match,
                "feed_date_matches_first_alfred_vintage": first_match,
                "availability_evidence": "ALFRED date-only vintage boundary; not intraday publication or actual endpoint-access evidence",
                "published_at": None,
                "actual_available_at": None,
                "strict_pit_eligible": False,
                "strict_pit_exclusion_reason": "BLS feed timestamp is feed metadata and ALFRED vintage availability is date-granular; neither establishes exact first data availability",
            })
    return sorted(linked, key=lambda x: (x["reference_period"] or "", x["source_id"], x["event_id"] or "", x["series_id"]))


def build_linkage_report(feed_events_path: str | Path, fred_root: str | Path) -> dict:
    events = []
    with Path(feed_events_path).open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if line.strip():
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError(f"feed event line {line_number} is not an object")
                events.append(row)
    vintages, snapshots = load_alfred_vintages(fred_root)
    linked = link_bls_events(events, vintages)
    return {
        "report_schema": "whse.bls_alfred_release_linkage.v1",
        "association_method": "explicit BLS feed reference month to same-month ALFRED observation period",
        "feed_events_input": str(feed_events_path),
        "fred_root": str(fred_root),
        "fred_snapshots_verified": len(snapshots),
        "fred_snapshot_evidence": snapshots,
        "unique_bls_feed_items": len({x.get("event_id") for x in linked if x.get("event_id")}),
        "linked_series_events": len(linked),
        "feed_date_matches_first_vintage_count": sum(x["feed_date_matches_first_alfred_vintage"] is True for x in linked),
        "same_calendar_date_matches": sum(x["feed_date_vs_alfred_vintage_date"] == "same_calendar_date" for x in linked),
        "different_calendar_date_matches": sum(x["feed_date_vs_alfred_vintage_date"] == "different_calendar_date" for x in linked),
        "unmatched_periods": sum(x["alfred_vintage_count"] == 0 for x in linked),
        "strict_pit_eligible": False,
        "strict_pit_policy": "No row is promoted to strict PIT by this linkage. RSS timestamps and ALFRED date-only vintage boundaries do not prove actual data endpoint availability.",
        "events": linked,
    }
