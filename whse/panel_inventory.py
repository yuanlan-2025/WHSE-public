"""Read-only descriptive inventory for archived FRED/ALFRED macro vintages."""
from __future__ import annotations
from datetime import date
from typing import Any

def _period_index(period: str) -> int:
    if len(period) != 7 or period[4] != "-":
        raise ValueError(f"invalid observation period: {period!r}")
    parsed = date.fromisoformat(period + "-01")
    return parsed.year * 12 + parsed.month - 1

def _period_label(index: int) -> str:
    year, month0 = divmod(index, 12)
    return f"{year:04d}-{month0 + 1:02d}"

def _expected_periods(start: str, end: str, frequency: str) -> list[str]:
    first, last = _period_index(start), _period_index(end)
    if last < first:
        raise ValueError("period range is reversed")
    if frequency == "monthly":
        step, initial = 1, first
    elif frequency == "quarterly":
        step, initial = 3, first + ((-first) % 3)
    else:
        raise ValueError(f"unsupported panel frequency: {frequency}")
    return [_period_label(i) for i in range(initial, last + 1, step)]

def build_macro_panel_inventory(catalog: dict[str, Any],
    vintages: dict[tuple[str, str], dict[str, float]],
    snapshots: list[dict[str, Any]], *, generated_at_utc: str) -> dict[str, Any]:
    """Summarize catalogued series from SHA-verified ALFRED vintage mappings."""
    series_catalog = catalog.get("series")
    if not isinstance(series_catalog, list) or not series_catalog:
        raise ValueError("macro series catalog is empty or malformed")
    seen_ids: set[str] = set()
    by_series: dict[str, list[tuple[str, dict[str, float]]]] = {}
    for (series_id, period), history in vintages.items():
        _period_index(period)
        by_series.setdefault(series_id, []).append((period, history))
    summaries = []
    for item in series_catalog:
        series_id, frequency = item.get("series_id"), item.get("frequency")
        if not isinstance(series_id, str) or not series_id:
            raise ValueError("catalog contains an invalid series_id")
        if series_id in seen_ids:
            raise ValueError(f"duplicate series_id in catalog: {series_id}")
        seen_ids.add(series_id)
        matching = sorted(by_series.get(series_id, []), key=lambda pair: pair[0])
        series_snapshots = [s for s in snapshots if s.get("series_id") == series_id]
        full_count = sum(s.get("output_type") == 2 for s in series_snapshots)
        incremental_count = sum(s.get("output_type") == 3 for s in series_snapshots)
        if frequency not in {"monthly", "quarterly"}:
            summaries.append({"series_id": series_id, "name": item.get("name"),
                "frequency": frequency, "inventory_status": "excluded_from_monthly_panel",
                "reason": "non-monthly/non-quarterly frequency; not assessed as a monthly target",
                "full_history_snapshot_count": full_count,
                "incremental_snapshot_count": incremental_count})
            continue
        periods = [period for period, _ in matching]
        if not periods:
            summaries.append({"series_id": series_id, "name": item.get("name"),
                "frequency": frequency, "inventory_status": "no_archived_observations",
                "observation_period_count": 0, "full_history_snapshot_count": full_count,
                "incremental_snapshot_count": incremental_count, "strict_pit_eligible": False})
            continue
        expected = _expected_periods(periods[0], periods[-1], frequency)
        missing = [p for p in expected if p not in set(periods)]
        violations = ([p for p in periods if int(p[5:7]) not in {1, 4, 7, 10}]
                      if frequency == "quarterly" else [])
        snapshot_counts = [len(history) for _, history in matching]
        value_revision_counts = [
            sum(values[i] != values[i - 1] for i in range(1, len(values)))
            for _, history in matching
            for values in [[history[d] for d in sorted(history)]]
        ]
        vintage_dates = sorted({d for _, history in matching for d in history})
        vintage_rows = sum(snapshot_counts)
        summaries.append({
            "series_id": series_id, "name": item.get("name"), "frequency": frequency,
            "inventory_status": "inventory_only_not_pit_qualified",
            "observation_period_start": periods[0], "observation_period_end": periods[-1],
            "observation_period_count": len(periods),
            "expected_period_count_between_bounds": len(expected),
            "missing_period_count_between_bounds": len(missing),
            "missing_period_examples": missing[:24],
            "frequency_violation_count": len(violations),
            "frequency_violation_examples": violations[:24],
            "vintage_row_count_after_deduplication": vintage_rows,
            "vintage_date_start": vintage_dates[0] if vintage_dates else None,
            "vintage_date_end": vintage_dates[-1] if vintage_dates else None,
            "unique_vintage_date_count": len(vintage_dates),
            "observations_with_multiple_vintage_snapshots": sum(c > 1 for c in snapshot_counts),
            "value_revised_observation_count": sum(c > 0 for c in value_revision_counts),
            "revision_event_count": sum(value_revision_counts),
            "mean_vintage_snapshots_per_observation": round(vintage_rows / len(periods), 4),
            "max_vintage_snapshots_per_observation": max(snapshot_counts),
            "max_value_revisions_per_observation": max(value_revision_counts, default=0),
            "full_history_snapshot_count": full_count,
            "incremental_snapshot_count": incremental_count,
            "strict_pit_eligible": False,
            "strict_pit_note": "Inventory does not establish authoritative intraday publication or matching direct-endpoint availability."
        })
    monthly = [x["series_id"] for x in summaries if x["frequency"] == "monthly"]
    quarterly = [x["series_id"] for x in summaries if x["frequency"] == "quarterly"]
    excluded = [x["series_id"] for x in summaries if x["frequency"] not in {"monthly", "quarterly"}]
    return {"report_schema": "whse.macro_panel_inventory.v1",
        "generated_at_utc": generated_at_utc, "catalog_version": catalog.get("catalog_version"),
        "inventory_status": "descriptive_only_not_frozen",
        "pit_policy": "No series is granted strict PIT eligibility by this inventory.",
        "source": "FRED/ALFRED", "snapshot_manifest_entries_verified": len(snapshots),
        "monthly_candidate_series": monthly, "quarterly_separate_track": quarterly,
        "non_monthly_excluded_series": excluded, "series": summaries,
        "interpretation": "Vintage coverage, revisions, and missing periods are descriptive archive properties. Date-only ALFRED vintage boundaries are not exact publication times or direct endpoint availability evidence."}
