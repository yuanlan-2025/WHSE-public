"""Version-to-version audit for immutable UCDP Candidate event snapshots."""
from __future__ import annotations
from collections import Counter


def _index_records(records: list[dict], version: str) -> dict[str, dict]:
    indexed = {}
    for row_number, row in enumerate(records, 1):
        event_id = row.get("id")
        if event_id in (None, ""):
            raise ValueError(f"{version}: missing persistent event id at row {row_number}")
        key = str(event_id).strip()
        if key in indexed:
            raise ValueError(f"{version}: duplicate persistent event id {key!r}")
        indexed[key] = {str(k): "" if v is None else str(v) for k, v in row.items()}
    return indexed


def compare_candidate_versions(older_records: list[dict], newer_records: list[dict],
                               older_version: str, newer_version: str) -> dict:
    """Compare immutable Candidate snapshots using UCDP's persistent numeric id.

    The result is a data-change audit, not a judgement that additions/removals
    are true/false events. Values are compared as raw CSV cell strings.

    IMPORTANT: only compare snapshots with the same temporal/geographic scope.
    UCDP monthly Candidate releases are month-specific slices: comparing adjacent
    release months as if they were successive vintages of one cumulative panel
    will mostly measure the scope change, not revisions. The output includes
    this warning so callers do not misinterpret the counts.
    """
    if not older_version or not newer_version or older_version == newer_version:
        raise ValueError("two distinct non-empty version labels are required")
    old = _index_records(older_records, older_version)
    new = _index_records(newer_records, newer_version)
    old_ids, new_ids = set(old), set(new)
    added = sorted(new_ids - old_ids)
    removed = sorted(old_ids - new_ids)
    common = sorted(old_ids & new_ids)
    changed = []
    field_changes = Counter()
    changed_fields_by_event = {}
    for event_id in common:
        fields = sorted(
            field for field in (set(old[event_id]) | set(new[event_id]))
            if old[event_id].get(field, "") != new[event_id].get(field, "")
        )
        if fields:
            changed.append(event_id)
            changed_fields_by_event[event_id] = fields
            field_changes.update(fields)
    unchanged = len(common) - len(changed)
    return {
        "older_version": older_version,
        "newer_version": newer_version,
        "identity_field": "id",
        "scope_warning": "Compare only snapshots with identical temporal and geographic coverage. Adjacent monthly Candidate releases are month-specific slices, not cumulative revisions of the same panel.",
        "older_record_count": len(old),
        "newer_record_count": len(new),
        "common_event_count": len(common),
        "unchanged_event_count": unchanged,
        "changed_event_count": len(changed),
        "added_event_count": len(added),
        "removed_event_count": len(removed),
        "added_event_ids": added,
        "removed_event_ids": removed,
        "changed_event_ids": changed,
        "changed_fields": dict(sorted(field_changes.items())),
        "changed_fields_by_event": changed_fields_by_event,
        "interpretation": "Snapshot differences only. They do not establish why an event changed or whether any event report is independently verified.",
    }
