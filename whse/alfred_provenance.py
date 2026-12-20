"""Verify a monthly ALFRED row against its immutable acquisition index and snapshot chain."""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath


def _reject_symlink_components(root: Path, candidate: Path, label: str) -> None:
    """Check containment across Windows path aliases without permitting symlinks.

    Filesystem identity locates the evidence-root ancestor; components are then
    checked from the canonical root so a symlink cannot hide behind an alias.
    """
    root_real = root.resolve(strict=True)
    cursor = Path(os.path.abspath(candidate))
    relative_parts = []
    while True:
        if cursor.is_symlink():
            raise ValueError(f"{label} symlinks are not permitted")
        try:
            if cursor.exists() and os.path.samefile(cursor, root_real):
                break
        except OSError:
            pass
        parent = cursor.parent
        if parent == cursor:
            raise ValueError(f"{label} must be inside evidence root")
        relative_parts.append(cursor.name)
        cursor = parent

    cursor = root_real
    for part in reversed(relative_parts):
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError(f"{label} symlinks are not permitted")


def _read_verified(root: Path, relative_value: str, expected_sha256: str, label: str) -> tuple[Path, bytes]:
    relative = PurePosixPath(str(relative_value or ""))
    if not relative.parts or relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"unsafe {label} path")
    candidate = root.joinpath(*relative.parts)
    _reject_symlink_components(root, candidate, label)
    path = candidate.resolve(strict=True)
    if not path.is_file() or not path.is_relative_to(root):
        raise ValueError(f"{label} must be a file inside evidence root")
    body = path.read_bytes()
    digest = hashlib.sha256(body).hexdigest()
    if digest != str(expected_sha256 or "").lower():
        raise ValueError(f"{label} SHA-256 mismatch")
    return path, body


def _number(value, field: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not result.is_finite():
        raise ValueError(f"{field} must be finite")
    return result


def verify_alfred_row_provenance(row: dict, *, root: str | Path, index_path: str | Path,
                                 expected_index_sha256: str | None = None) -> dict:
    """Verify index -> series manifest -> raw snapshot -> exact observation row.

    The index must contain manifest_sha256 for each series. Older indexes without
    that link are intentionally not accepted for strict provenance attachment.
    """
    evidence_root = Path(root).resolve(strict=True)
    index_file = Path(index_path)
    if not index_file.is_absolute():
        index_file = evidence_root / index_file
    _reject_symlink_components(evidence_root, index_file, "ALFRED index")
    index_file = index_file.resolve(strict=True)
    if not index_file.is_file() or not index_file.is_relative_to(evidence_root):
        raise ValueError("ALFRED index must be a file inside evidence root")
    index_body = index_file.read_bytes()
    index_digest = hashlib.sha256(index_body).hexdigest()
    if expected_index_sha256 and index_digest != expected_index_sha256.lower():
        raise ValueError("ALFRED index SHA-256 mismatch")
    try:
        index = json.loads(index_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("ALFRED index is not valid UTF-8 JSON") from exc
    if (not isinstance(index, dict)
            or index.get("source") != "FRED/ALFRED"
            or index.get("index_version") != "1.1"):
        raise ValueError("ALFRED index source or provenance schema version is invalid")
    series_id = str(row.get("series_id") or "")
    index_series = index.get("series")
    if not isinstance(index_series, list):
        raise ValueError("ALFRED index series list is invalid")
    if index.get("series_count") != len(index_series):
        raise ValueError("ALFRED index series count does not match entries")
    if any(not isinstance(item, dict) for item in index_series):
        raise ValueError("ALFRED index contains an invalid series entry")
    entries = [item for item in index_series if item.get("series_id") == series_id]
    if len(entries) != 1:
        raise ValueError("ALFRED index must contain exactly one entry for the row series")
    entry = entries[0]
    manifest_path = str(entry.get("manifest") or "")
    manifest_digest = str(entry.get("manifest_sha256") or "").lower()
    if not entry.get("snapshot"):
        raise ValueError("ALFRED index is missing the series snapshot path")
    if len(manifest_digest) != 64:
        raise ValueError("ALFRED index is missing a valid series manifest SHA-256")
    _, manifest_body = _read_verified(evidence_root, manifest_path, manifest_digest, "ALFRED series manifest")
    try:
        manifest = json.loads(manifest_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("ALFRED series manifest is not valid UTF-8 JSON") from exc
    if not isinstance(manifest, dict):
        raise ValueError("ALFRED series manifest is not an object")
    if manifest.get("source") != "FRED/ALFRED":
        raise ValueError("ALFRED series manifest source is invalid")
    snapshot_path = str(manifest.get("snapshot_path") or "")
    snapshot_digest = str(manifest.get("snapshot_sha256") or "").lower()
    if (manifest.get("series_id") != series_id
            or entry.get("sha256") != snapshot_digest
            or entry.get("snapshot") != snapshot_path
            or manifest.get("output_type") != index.get("output_type")
            or manifest.get("realtime_start") != index.get("realtime_start")
            or manifest.get("realtime_end") != index.get("realtime_end")
            or manifest.get("retrieved_at_utc") != index.get("retrieved_at_utc")
            or manifest.get("acquisition_mode") != index.get("acquisition_mode")
            or manifest.get("reindexed_at_utc") != index.get("reindexed_at_utc")):
        raise ValueError("ALFRED index and series manifest identity mismatch")
    if manifest.get("snapshot_bytes") is None or not snapshot_path:
        raise ValueError("ALFRED series manifest lacks snapshot identity")
    _, snapshot_body = _read_verified(evidence_root, snapshot_path, snapshot_digest, "ALFRED snapshot")
    try:
        snapshot = json.loads(snapshot_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("ALFRED snapshot is not valid UTF-8 JSON") from exc
    if (not isinstance(snapshot, dict)
            or snapshot.get("source") != "FRED_ALFRED"
            or snapshot.get("series_id") != series_id
            or snapshot.get("output_type") != manifest.get("output_type")
            or snapshot.get("realtime_start") != manifest.get("realtime_start")
            or snapshot.get("realtime_end") != manifest.get("realtime_end")
            or snapshot.get("retrieved_at_utc") != manifest.get("retrieved_at_utc")):
        raise ValueError("ALFRED snapshot series identity mismatch")
    snapshot_rows = snapshot.get("rows")
    if not isinstance(snapshot_rows, list):
        raise ValueError("ALFRED snapshot rows are invalid")
    if any(not isinstance(candidate, dict) for candidate in snapshot_rows):
        raise ValueError("ALFRED snapshot contains an invalid observation row")
    try:
        expected_rows = int(entry.get("rows", -1))
        expected_bytes = int(manifest["snapshot_bytes"])
    except (TypeError, ValueError, KeyError) as exc:
        raise ValueError("ALFRED index or manifest count metadata is invalid") from exc
    if len(snapshot_rows) != expected_rows:
        raise ValueError("ALFRED index row count does not match snapshot")
    if len(snapshot_body) != expected_bytes:
        raise ValueError("ALFRED snapshot byte count does not match manifest")
    if index.get("acquisition_mode") == "reindexed_existing_immutable_snapshot":
        if (entry.get("source_archive_manifest_path") != manifest.get("source_archive_manifest_path")
                or entry.get("source_archive_manifest_sha256") != manifest.get("source_archive_manifest_sha256")):
            raise ValueError("reindexed ALFRED origin manifest identity mismatch")
        _verify_reindexed_origin(
            evidence_root, index, manifest,
            series_id=series_id, snapshot_path=snapshot_path,
            snapshot_digest=snapshot_digest, rows=expected_rows,
        )

    period = str(row.get("period") or "")
    value = _number(row.get("value"), "monthly row value")
    availability_date = str(row.get("availability_date") or "")
    matches = []
    for candidate in snapshot_rows:
        candidate_period = str(candidate.get("period") or str(candidate.get("observation_date") or "")[:7])
        candidate_date = str(candidate.get("availability_date") or candidate.get("vintage_start") or "")
        if (candidate_period == period
                and _number(candidate.get("value"), "snapshot row value") == value
                and candidate_date == availability_date):
            matches.append(candidate)
    if len(matches) != 1:
        raise ValueError("monthly CSV row does not uniquely match the verified ALFRED snapshot")
    if matches[0].get("series_id") not in (None, series_id):
        raise ValueError("ALFRED snapshot observation series identity mismatch")
    return {
        "alfred_snapshot_index_path": index_file.relative_to(evidence_root).as_posix(),
        "alfred_snapshot_index_sha256": index_digest,
        "alfred_series_manifest_path": manifest_path,
        "alfred_series_manifest_sha256": manifest_digest,
        "alfred_snapshot_path": snapshot_path,
        "alfred_snapshot_sha256": snapshot_digest,
        "alfred_snapshot_run_id": str(index.get("run_id") or ""),
        "alfred_snapshot_output_type": index.get("output_type"),
    }



def _verify_reindexed_origin(root: Path, index: dict, manifest: dict, *,
                             series_id: str, snapshot_path: str,
                             snapshot_digest: str, rows: int) -> None:
    """Recheck the original schema-1.0 acquisition that a provenance reindex wraps."""
    origin_index_path = str(index.get("source_archive_index_path") or "")
    origin_index_digest = str(index.get("source_archive_index_sha256") or "").lower()
    if (manifest.get("source_archive_index_path") != origin_index_path
            or manifest.get("source_archive_index_sha256") != origin_index_digest):
        raise ValueError("reindexed ALFRED origin index identity mismatch")
    _, origin_index_body = _read_verified(
        root, origin_index_path, origin_index_digest, "origin ALFRED index"
    )
    try:
        origin_index = json.loads(origin_index_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("origin ALFRED index is not valid UTF-8 JSON") from exc
    if (not isinstance(origin_index, dict)
            or origin_index.get("source") != "FRED/ALFRED"
            or str(origin_index.get("index_version") or "1.0") != "1.0"):
        raise ValueError("reindexed origin must be a legacy ALFRED index schema 1.0")
    origin_entries = origin_index.get("series")
    if not isinstance(origin_entries, list):
        raise ValueError("origin ALFRED index series list is invalid")
    if origin_index.get("series_count") != len(origin_entries):
        raise ValueError("origin ALFRED index series count mismatch")
    matches = [item for item in origin_entries
               if isinstance(item, dict) and item.get("series_id") == series_id]
    if len(matches) != 1:
        raise ValueError("origin ALFRED index must contain exactly one series entry")
    origin_entry = matches[0]
    origin_manifest_path = str(manifest.get("source_archive_manifest_path") or "")
    origin_manifest_digest = str(manifest.get("source_archive_manifest_sha256") or "").lower()
    if (origin_entry.get("manifest") != origin_manifest_path
            or origin_entry.get("sha256") != snapshot_digest
            or int(origin_entry.get("rows", -1)) != rows):
        raise ValueError("origin ALFRED index entry does not match reindexed snapshot")
    _, origin_manifest_body = _read_verified(
        root, origin_manifest_path, origin_manifest_digest, "origin ALFRED manifest"
    )
    try:
        origin_manifest = json.loads(origin_manifest_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("origin ALFRED manifest is not valid UTF-8 JSON") from exc
    if (not isinstance(origin_manifest, dict)
            or origin_manifest.get("source") != "FRED/ALFRED"
            or origin_manifest.get("series_id") != series_id
            or origin_manifest.get("snapshot_path") != snapshot_path
            or origin_manifest.get("snapshot_sha256") != snapshot_digest
            or origin_manifest.get("output_type") != index.get("output_type")
            or origin_manifest.get("realtime_start") != manifest.get("realtime_start")
            or origin_manifest.get("realtime_end") != manifest.get("realtime_end")
            or origin_manifest.get("retrieved_at_utc") != index.get("retrieved_at_utc")
            or origin_manifest.get("snapshot_bytes") != manifest.get("snapshot_bytes")):
        raise ValueError("origin ALFRED manifest does not match reindexed snapshot identity")
    if origin_index.get("retrieved_at_utc") != index.get("retrieved_at_utc"):
        raise ValueError("origin ALFRED index retrieval timestamp mismatch")


def reindex_legacy_alfred_archive(source_index_path: str | Path, *,
                                  root: str | Path,
                                  output_root: str | Path,
                                  run_id: str,
                                  reindexed_at_utc: str | None = None) -> dict:
    """Create a schema-1.1 provenance index over verified immutable schema-1.0 bytes.

    Raw snapshots are never copied or modified. New manifests bind their exact
    hashes and retain the original index/manifest paths and hashes so strict
    replay can verify both the new wrapper and the legacy source archive.
    """
    import re

    evidence_root = Path(root).resolve(strict=True)
    if not re.fullmatch(r"[A-Za-z0-9._-]{1,100}", str(run_id)):
        raise ValueError("run_id contains unsafe path characters")
    source_path = Path(source_index_path)
    if not source_path.is_absolute():
        source_path = evidence_root / source_path
    _reject_symlink_components(evidence_root, source_path, "source ALFRED index")
    source_path = source_path.resolve(strict=True)
    if not source_path.is_file() or not source_path.is_relative_to(evidence_root):
        raise ValueError("source ALFRED index must be inside evidence root")
    source_index_body = source_path.read_bytes()
    source_index_digest = hashlib.sha256(source_index_body).hexdigest()
    try:
        source_index = json.loads(source_index_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("source ALFRED index is not valid UTF-8 JSON") from exc
    if (not isinstance(source_index, dict)
            or source_index.get("source") != "FRED/ALFRED"
            or str(source_index.get("index_version") or "1.0") != "1.0"):
        raise ValueError("reindexing accepts only a legacy FRED/ALFRED index schema 1.0")
    source_entries = source_index.get("series")
    if not isinstance(source_entries, list) or not source_entries:
        raise ValueError("source ALFRED index has no series entries")
    if source_index.get("series_count") != len(source_entries):
        raise ValueError("source ALFRED index series count does not match entries")
    retrieved_at = source_index.get("retrieved_at_utc")
    if not retrieved_at:
        raise ValueError("source ALFRED index lacks its original retrieval timestamp")
    reindexed_at = reindexed_at_utc or datetime.now(timezone.utc).isoformat()
    try:
        reindexed_dt = datetime.fromisoformat(str(reindexed_at).replace("Z", "+00:00"))
        if reindexed_dt.tzinfo is None or reindexed_dt.utcoffset() is None:
            raise ValueError("timestamp must include a timezone")
    except ValueError as exc:
        raise ValueError("reindexed_at_utc must be a timezone-aware ISO-8601 timestamp") from exc

    output_base = Path(output_root)
    if not output_base.is_absolute():
        output_base = evidence_root / output_base
    _reject_symlink_components(evidence_root, output_base, "reindex output root")
    output_base = output_base.resolve()
    if not output_base.is_relative_to(evidence_root):
        raise ValueError("reindex output root must be inside evidence root")
    target = output_base / reindexed_dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ") / str(run_id)
    if target.exists():
        raise FileExistsError(target)

    prepared = []
    seen_series = set()
    output_types = set()
    realtime_starts = set()
    realtime_ends = set()
    for source_entry in source_entries:
        if not isinstance(source_entry, dict):
            raise ValueError("source ALFRED index contains an invalid series entry")
        series_id = str(source_entry.get("series_id") or "")
        if not series_id or series_id in seen_series:
            raise ValueError("source ALFRED index contains a missing or duplicate series ID")
        seen_series.add(series_id)
        origin_manifest_path = str(source_entry.get("manifest") or "")
        # Schema 1.0 did not pin manifest bytes in its index; preserve the
        # measured digest in the new wrapper after checking it against the
        # original index's snapshot identity and the immutable snapshot bytes.
        origin_manifest_file = evidence_root / origin_manifest_path
        _reject_symlink_components(evidence_root, origin_manifest_file, "origin ALFRED manifest")
        origin_manifest_file = origin_manifest_file.resolve(strict=True)
        if not origin_manifest_file.is_file() or not origin_manifest_file.is_relative_to(evidence_root):
            raise ValueError("origin ALFRED manifest must be inside evidence root")
        origin_manifest_body = origin_manifest_file.read_bytes()
        origin_manifest_digest = hashlib.sha256(origin_manifest_body).hexdigest()
        try:
            origin_manifest = json.loads(origin_manifest_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("origin ALFRED manifest is not valid UTF-8 JSON") from exc
        if (not isinstance(origin_manifest, dict)
                or origin_manifest.get("source") != "FRED/ALFRED"
                or origin_manifest.get("series_id") != series_id):
            raise ValueError("origin ALFRED manifest identity mismatch")
        snapshot_path = str(origin_manifest.get("snapshot_path") or "")
        snapshot_digest = str(origin_manifest.get("snapshot_sha256") or "").lower()
        if source_entry.get("sha256") != snapshot_digest:
            raise ValueError("origin ALFRED index and manifest snapshot digest mismatch")
        _, snapshot_body = _read_verified(
            evidence_root, snapshot_path, snapshot_digest, "origin ALFRED snapshot"
        )
        try:
            snapshot = json.loads(snapshot_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("origin ALFRED snapshot is not valid UTF-8 JSON") from exc
        rows = snapshot.get("rows") if isinstance(snapshot, dict) else None
        if (not isinstance(snapshot, dict)
                or snapshot.get("source") != "FRED_ALFRED"
                or snapshot.get("series_id") != series_id
                or not isinstance(rows, list)
                or any(not isinstance(item, dict) or item.get("series_id") != series_id for item in rows)
                or len(rows) != int(source_entry.get("rows", -1))
                or len(snapshot_body) != int(origin_manifest.get("snapshot_bytes", -1))
                or snapshot.get("output_type") != origin_manifest.get("output_type")
                or snapshot.get("retrieved_at_utc") != retrieved_at
                or origin_manifest.get("retrieved_at_utc") != retrieved_at):
            raise ValueError("origin ALFRED snapshot metadata or row count mismatch")
        output_type = int(origin_manifest.get("output_type"))
        realtime_starts.add(snapshot.get("realtime_start"))
        realtime_ends.add(snapshot.get("realtime_end"))
        if output_type != 2:
            raise ValueError("only full-history ALFRED output_type=2 archives can be reindexed")
        output_types.add(output_type)
        manifest = {
            "manifest_version": "1.1",
            "source": "FRED/ALFRED",
            "series_id": series_id,
            "retrieved_at_utc": retrieved_at,
            "published_at": None,
            "output_type": output_type,
            "realtime_start": snapshot.get("realtime_start"),
            "realtime_end": snapshot.get("realtime_end"),
            "snapshot_path": snapshot_path,
            "snapshot_sha256": snapshot_digest,
            "snapshot_bytes": len(snapshot_body),
            "acquisition_mode": "reindexed_existing_immutable_snapshot",
            "reindexed_at_utc": reindexed_at,
            "source_archive_index_path": source_path.relative_to(evidence_root).as_posix(),
            "source_archive_index_sha256": source_index_digest,
            "source_archive_manifest_path": origin_manifest_file.relative_to(evidence_root).as_posix(),
            "source_archive_manifest_sha256": origin_manifest_digest,
            "time_precision": origin_manifest.get("time_precision"),
            "vintage_semantics": origin_manifest.get("vintage_semantics"),
        }
        manifest_body = (json.dumps(manifest, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
        prepared.append({
            "series_id": series_id,
            "rows": len(rows),
            "snapshot": snapshot_path,
            "sha256": snapshot_digest,
            "manifest": manifest,
            "manifest_body": manifest_body,
            "source_archive_manifest_path": origin_manifest_file.relative_to(evidence_root).as_posix(),
            "source_archive_manifest_sha256": origin_manifest_digest,
        })
    if len(output_types) != 1:
        raise ValueError("source ALFRED index mixes output types and cannot be reindexed as one acquisition")
    if len(realtime_starts) != 1 or len(realtime_ends) != 1:
        raise ValueError("source ALFRED snapshots do not share one realtime window")
    output_type = next(iter(output_types))
    realtime_start = next(iter(realtime_starts))
    realtime_end = next(iter(realtime_ends))
    target.mkdir(parents=True, exist_ok=False)
    summary = []
    for item in prepared:
        manifest_path = target / f"{item['series_id']}.manifest.json"
        with manifest_path.open("xb") as stream:
            stream.write(item["manifest_body"])
            stream.flush()
            os.fsync(stream.fileno())
        summary.append({
            "series_id": item["series_id"],
            "rows": item["rows"],
            "snapshot": item["snapshot"],
            "sha256": item["sha256"],
            "manifest": manifest_path.resolve().relative_to(evidence_root).as_posix(),
            "manifest_sha256": hashlib.sha256(item["manifest_body"]).hexdigest(),
            "source_archive_manifest_path": item["source_archive_manifest_path"],
            "source_archive_manifest_sha256": item["source_archive_manifest_sha256"],
        })
    index = {
        "index_version": "1.1",
        "source": "FRED/ALFRED",
        "run_id": f"reindex-{run_id}",
        "retrieved_at_utc": retrieved_at,
        "reindexed_at_utc": reindexed_at,
        "published_at": None,
        "output_type": output_type,
        "realtime_start": realtime_start,
        "realtime_end": realtime_end,
        "acquisition_mode": "reindexed_existing_immutable_snapshot",
        "source_archive_index_path": source_path.relative_to(evidence_root).as_posix(),
        "source_archive_index_sha256": source_index_digest,
        "series_count": len(summary),
        "series": summary,
        "interpretation": "Provenance-only reindex of existing immutable ALFRED snapshot bytes; no source data were re-fetched or modified. Original acquisition timestamps and raw snapshot hashes are preserved.",
    }
    index_path = target / "index.json"
    index_body = (json.dumps(index, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
    with index_path.open("xb") as stream:
        stream.write(index_body)
        stream.flush()
        os.fsync(stream.fileno())
    return {
        "status": "success",
        "index_path": index_path.resolve().relative_to(evidence_root).as_posix(),
        "index_sha256": hashlib.sha256(index_body).hexdigest(),
        "source_archive_index_path": source_path.relative_to(evidence_root).as_posix(),
        "source_archive_index_sha256": source_index_digest,
        "reindexed_at_utc": reindexed_at,
        "series_count": len(summary),
        "total_rows": sum(item["rows"] for item in summary),
        "snapshot_bytes_reused": True,
        "raw_snapshots_modified": False,
    }


def verify_row_snapshot_identity(row: dict, *, root: str | Path) -> None:
    """Re-verify all persisted ALFRED identity fields on an enriched row."""
    required = (
        "alfred_snapshot_index_path", "alfred_snapshot_index_sha256",
        "alfred_series_manifest_path", "alfred_series_manifest_sha256",
        "alfred_snapshot_path", "alfred_snapshot_sha256",
    )
    if any(not row.get(field) for field in required):
        raise ValueError("ALFRED snapshot provenance identity is incomplete")
    verified = verify_alfred_row_provenance(
        row,
        root=root,
        index_path=row["alfred_snapshot_index_path"],
        expected_index_sha256=row["alfred_snapshot_index_sha256"],
    )
    compared = required + ("alfred_snapshot_run_id", "alfred_snapshot_output_type")
    if any(verified.get(field) != row.get(field) for field in compared):
        raise ValueError("row ALFRED snapshot provenance does not match archived index chain")
