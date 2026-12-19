"""Fail-closed point-in-time eligibility and endpoint-evidence attachment."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path, PurePosixPath
from .alfred_provenance import verify_alfred_row_provenance, verify_row_snapshot_identity
import hashlib
import html
import json
import re
from zoneinfo import ZoneInfo

AUTHORITATIVE_PUBLICATION_SOURCES = {
    "official_bls_release_embargo_notice",
    "official_source_release_notice",
    "official_data_release_timestamp",
}
DIRECT_ENDPOINT_EVIDENCE_TYPES = {
    "direct_fred_series_observation_endpoint_probe",
    "direct_official_data_endpoint_probe",
}
STRICT_VINTAGE_QUALITIES = {"real_time", "estimated", "availability_date_only"}
BLS_FRED_SERIES = {"bls_cpi": {"CPIAUCSL", "CPILFESL"}, "bls_employment": {"UNRATE", "PAYEMS"}}
PSEUDO_VINTAGE_QUALITIES = {"real_time", "estimated", "final_only"}


def _aware(value: str, field: str) -> datetime:
    if not value:
        raise ValueError(f"{field} is required")
    parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError(f"{field} must be timezone-aware")
    return parsed.astimezone(timezone.utc)


def _decimal(value, field: str) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not result.is_finite():
        raise ValueError(f"{field} must be finite")
    return result


def assess_pit_eligibility(row: dict, cutoff_at: str, *, evidence_root: str | Path | None = None) -> dict:
    """Conservatively decide whether this exact row was known by a cutoff.

    A date-only ALFRED vintage is insufficient by itself. It can qualify only
    when a matching, SHA-verified direct endpoint response brackets its value.
    """
    cutoff = _aware(cutoff_at, "cutoff_at")
    try:
        if _period_start(row) > cutoff.date().replace(day=1):
            return {"eligible": False, "reason": "observation_period_after_cutoff"}
    except ValueError as exc:
        return {"eligible": False, "reason": str(exc)}
    quality = row.get("vintage_quality", "unknown")
    if quality not in STRICT_VINTAGE_QUALITIES:
        return {"eligible": False, "reason": f"vintage_quality_not_strict:{quality}"}

    published_raw = row.get("published_at")
    if not published_raw:
        return {"eligible": False, "reason": "missing_authoritative_published_at"}
    try:
        published = _aware(published_raw, "published_at")
    except ValueError as exc:
        return {"eligible": False, "reason": str(exc)}
    if row.get("published_at_source") not in AUTHORITATIVE_PUBLICATION_SOURCES:
        return {"eligible": False, "reason": "publication_timestamp_source_not_authoritative"}
    if published > cutoff:
        return {"eligible": False, "reason": "official_publication_after_cutoff"}

    evidence_type = row.get("availability_evidence_type")
    if evidence_type not in DIRECT_ENDPOINT_EVIDENCE_TYPES:
        return {"eligible": False, "reason": "missing_direct_endpoint_availability_evidence"}
    if row.get("availability_evidence_verified") not in (True, "true", "True", 1):
        return {"eligible": False, "reason": "endpoint_evidence_not_hash_verified"}
    if row.get("availability_evidence_series_id") != row.get("series_id"):
        return {"eligible": False, "reason": "endpoint_evidence_series_mismatch"}
    if row.get("availability_evidence_period") != row.get("period"):
        return {"eligible": False, "reason": "endpoint_evidence_period_mismatch"}
    if (
        not row.get("availability_date")
        or not row.get("availability_evidence_realtime_start")
        or row.get("availability_evidence_realtime_start") != row.get("availability_date")
    ):
        return {"eligible": False, "reason": "alfred_vintage_date_mismatch"}
    try:
        if _decimal(row.get("availability_evidence_value"), "availability_evidence_value") != _decimal(row.get("value"), "value"):
            return {"eligible": False, "reason": "endpoint_evidence_value_mismatch"}
    except ValueError as exc:
        return {"eligible": False, "reason": str(exc)}
    if not row.get("availability_evidence_body_path"):
        return {"eligible": False, "reason": "endpoint_evidence_body_path_missing"}
    digest = str(row.get("availability_evidence_response_sha256") or "")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
        return {"eligible": False, "reason": "endpoint_evidence_sha256_missing_or_invalid"}
    exact = row.get("actual_available_at")
    interval_upper = row.get("actual_available_interval_upper_bound_inclusive")
    if exact:
        try:
            available_by = _aware(exact, "actual_available_at")
        except ValueError as exc:
            return {"eligible": False, "reason": str(exc)}
        availability_basis = "exact_direct_endpoint_timestamp"
    elif interval_upper:
        try:
            available_by = _aware(interval_upper, "actual_available_interval_upper_bound_inclusive")
            lower = row.get("actual_available_interval_lower_bound_exclusive")
            if lower:
                lower_bound = _aware(lower, "actual_available_interval_lower_bound_exclusive")
                if lower_bound > available_by:
                    return {"eligible": False, "reason": "availability_interval_bounds_invalid"}
                if lower_bound < published:
                    return {"eligible": False, "reason": "availability_interval_precedes_official_publication"}
        except ValueError as exc:
            return {"eligible": False, "reason": str(exc)}
        availability_basis = "direct_endpoint_observed_by_interval_upper_bound"
    else:
        return {"eligible": False, "reason": "missing_direct_endpoint_availability_bound"}

    if available_by < published:
        return {"eligible": False, "reason": "endpoint_observation_precedes_official_publication"}
    if available_by > cutoff:
        return {
            "eligible": False,
            "reason": "endpoint_observation_not_verified_by_cutoff",
            "published_at": published.isoformat(),
            "availability_upper_bound": available_by.isoformat(),
        }
    # Strict PIT eligibility always requires byte-level replay of both the
    # ALFRED snapshot chain and the archived release-probe bundle. Metadata-only
    # legacy rows are descriptive/pseudo-realtime inputs, never strict evidence.
    if evidence_root is None:
        return {"eligible": False, "reason": "evidence_root_required_for_strict_pit"}
    if (not row.get("availability_evidence_bundle_path")
            or not row.get("availability_evidence_bundle_sha256")):
        return {"eligible": False, "reason": "archived_probe_bundle_identity_required_for_strict_pit"}
    if evidence_root is not None:
        try:
            root = Path(evidence_root).resolve(strict=True)
            verify_row_snapshot_identity(row, root=root)
            bundle_digest = str(row.get("availability_evidence_bundle_sha256") or "")
            if not re.fullmatch(r"[0-9a-fA-F]{64}", bundle_digest):
                return {"eligible": False, "reason": "probe_bundle_sha256_missing_or_invalid"}
            _, bundle_body = _verified_body(
                root,
                row.get("availability_evidence_bundle_path"),
                bundle_digest,
                "probe bundle",
            )
            bundle = json.loads(bundle_body.decode("utf-8"))
            if not isinstance(bundle, dict):
                return {"eligible": False, "reason": "probe_bundle_body_is_not_an_object"}
            reconstructed = attach_probe_evidence(row, bundle, root=root)
            evidence_fields = (
                "published_at",
                "published_at_source",
                "availability_date",
                "availability_evidence_realtime_start",
                "availability_evidence_type",
                "availability_evidence_series_id",
                "availability_evidence_period",
                "availability_evidence_value",
                "availability_evidence_response_sha256",
                "availability_evidence_body_path",
                "actual_available_at",
                "actual_available_interval_lower_bound_exclusive",
                "actual_available_interval_upper_bound_inclusive",
            )
            if any(reconstructed.get(field) != row.get(field) for field in evidence_fields):
                return {"eligible": False, "reason": "row_availability_metadata_does_not_match_archived_probe_bundle"}
        except (OSError, ValueError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            return {"eligible": False, "reason": f"probe_bundle_verification_failed:{exc}"}

    return {
        "eligible": True,
        "reason": "authoritative_publication_and_matching_endpoint_value_verified_by_cutoff",
        "published_at": published.isoformat(),
        "availability_upper_bound": available_by.isoformat(),
        "availability_basis": availability_basis,
    }


def _verified_body(root: Path, relative_value: str, digest: str, label: str) -> tuple[Path, bytes]:
    relative = PurePosixPath(relative_value or "")
    if not relative.parts or relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"unsafe {label} body path")
    candidate = root / Path(*relative.parts)
    if candidate.is_symlink():
        raise ValueError(f"{label} body symlinks are not permitted")
    path = candidate.resolve(strict=True)
    if not path.is_file() or not path.is_relative_to(root):
        raise ValueError(f"{label} body must be a file inside root")
    body = path.read_bytes()
    if hashlib.sha256(body).hexdigest() != digest:
        raise ValueError(f"{label} body SHA-256 mismatch")
    return path, body



# --- Local text-parsing helpers for BLS embargo notices (pure, no network) ---
KEYWORDS = {"bls_cpi": "consumer price index", "bls_employment": "employment situation"}
def _plain_text(body: bytes) -> str:
    decoded = body.decode("utf-8", errors="replace")
    plain = html.unescape(re.sub(r"<[^>]*>", " ", decoded))
    return re.sub(r"\s+", " ", plain)

def _extract_embargo_metadata(body: bytes, event: dict) -> dict:
    plain = _plain_text(body)
    match = re.search(
        r"transmission of material in this (?:news )?release is embargoed until\s+"
        r"(\d{1,2}):(\d{2})\s*([ap])\.m\.\s*\(ET\)\s*"
        r"(Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday)\s*,?\s*"
        r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+"
        r"(\d{1,2}),\s*(20\d{2})",
        plain,
        re.I,
    )
    if not match:
        return {
            "embargo_notice_excerpt": None,
            "parsed_embargo_at": None,
            "published_at": None,
            "published_at_source": None,
            "published_at_validation": "no_explicit_embargo_notice",
            "published_at_schedule_delta_seconds": None,
        }
    hour, minute, ampm, weekday, month, day, year = match.groups()
    ampm = "AM" if ampm.casefold() == "a" else "PM"
    try:
        local_naive = datetime.strptime(
            f"{hour}:{minute} {ampm} {month} {day} {year}",
            "%I:%M %p %B %d %Y",
        )
        local = local_naive.replace(tzinfo=ZoneInfo("America/New_York"))
    except (ValueError, Exception) as exc:
        return {
            "embargo_notice_excerpt": match.group(0),
            "parsed_embargo_at": None,
            "published_at": None,
            "published_at_source": None,
            "published_at_validation": f"parse_error:{type(exc).__name__}",
            "published_at_schedule_delta_seconds": None,
        }
    if local.strftime("%A").casefold() != weekday.casefold():
        validation = "weekday_mismatch"
        published = None
        delta = None
    else:
        scheduled = datetime.fromisoformat(event["scheduled_at"].replace("Z", "+00:00"))
        scheduled_local = scheduled.astimezone(ZoneInfo("America/New_York"))
        delta = (local - scheduled_local).total_seconds()
        if local.date() != scheduled_local.date():
            validation = "date_mismatch_with_calendar"
            published = None
        else:
            validation = "explicit_official_embargo_notice"
            published = local.astimezone(timezone.utc).isoformat()
    return {
        "embargo_notice_excerpt": match.group(0),
        "parsed_embargo_at": local.isoformat(),
        "published_at": published,
        "published_at_source": "official_bls_release_embargo_notice" if published else None,
        "published_at_validation": validation,
        "published_at_schedule_delta_seconds": delta,
    }

def expected_release_content_matches(body: bytes, event: dict) -> bool:
    period = event.get("reference_period")
    source_id = event.get("source_id")
    if not period or source_id not in KEYWORDS:
        return False
    plain = _plain_text(body).casefold()
    return period.casefold() in plain and KEYWORDS[source_id] in plain


def attach_probe_evidence(row: dict, bundle: dict, *, root: str | Path) -> dict:
    """Attach matching BLS publication and post-publication FRED response evidence.

    Both archived response bodies are re-hashed. The BLS notice is re-parsed
    from source bytes; the FRED JSON is checked for the exact series period/value.
    """
    series_id = row.get("series_id")
    period = row.get("period")
    bundle_period = str(bundle.get("reference_period") or "")
    if re.fullmatch(r"\d{4}-\d{2}", bundle_period):
        canonical_bundle_period = bundle_period
        release_period_label = datetime.strptime(bundle_period, "%Y-%m").strftime("%B %Y")
    else:
        try:
            parsed_period = datetime.strptime(bundle_period, "%B %Y")
        except ValueError as exc:
            raise ValueError("probe bundle reference period is invalid") from exc
        canonical_bundle_period = parsed_period.strftime("%Y-%m")
        release_period_label = bundle_period
    if period != canonical_bundle_period:
        raise ValueError("probe bundle reference period does not match row period")
    if series_id not in BLS_FRED_SERIES.get(bundle.get("source_id"), set()):
        raise ValueError("probe bundle source does not authorize this FRED series")
    if bundle.get("published_at_validation") != "explicit_official_embargo_notice":
        raise ValueError("probe bundle has no validated explicit BLS embargo notice")
    published_raw = bundle.get("published_at")
    if not published_raw or bundle.get("published_at_source") not in AUTHORITATIVE_PUBLICATION_SOURCES:
        raise ValueError("probe bundle has no authoritative publication timestamp")
    base = Path(root).resolve(strict=True)

    notice_fields = (
        "publication_notice_body_path",
        "publication_notice_body_sha256",
        "publication_notice_observed_at",
        "publication_notice_request_started_at",
        "publication_notice_attempt",
    )
    notice_present = any(bundle.get(field) is not None for field in notice_fields)
    if notice_present:
        missing_notice_fields = [field for field in notice_fields if bundle.get(field) is None]
        if missing_notice_fields:
            raise ValueError(
                "BLS publication notice evidence is incomplete: "
                + ", ".join(missing_notice_fields)
            )
        notice_observed = _aware(
            bundle["publication_notice_observed_at"], "publication_notice_observed_at"
        )
        notice_started = _aware(
            bundle["publication_notice_request_started_at"],
            "publication_notice_request_started_at",
        )
        if notice_started > notice_observed:
            raise ValueError("BLS publication notice request started after its response observation")
        attempt = bundle["publication_notice_attempt"]
        if isinstance(attempt, bool) or not isinstance(attempt, int) or attempt < 1:
            raise ValueError("BLS publication notice attempt must be a positive integer")
        bls_body_path = bundle["publication_notice_body_path"]
        bls_body_sha256 = bundle["publication_notice_body_sha256"]
    else:
        # Legacy bundles remain readable. New probe bundles should carry the
        # exact notice-body identity and its own observation metadata above.
        bls_body_path = bundle.get("bls_page_body_path")
        bls_body_sha256 = bundle.get("bls_page_body_sha256")
    _, bls_body = _verified_body(
        base, bls_body_path, bls_body_sha256, "BLS release page"
    )
    if not expected_release_content_matches(bls_body, {"source_id": bundle["source_id"], "reference_period": release_period_label}):
        raise ValueError("BLS source body does not match the expected release family and reference period")
    parsed_publication = _extract_embargo_metadata(bls_body, {"scheduled_at": bundle["scheduled_at"]})
    if (
        parsed_publication.get("published_at") != published_raw
        or parsed_publication.get("published_at_source") != bundle.get("published_at_source")
        or parsed_publication.get("published_at_validation") != "explicit_official_embargo_notice"
    ):
        raise ValueError("BLS source body does not verify the bundled publication timestamp")

    published = _aware(published_raw, "published_at")
    evidence = (bundle.get("direct_fred_endpoint_observations") or {}).get(series_id)
    if not evidence:
        raise ValueError(f"probe bundle has no FRED endpoint evidence for {series_id}")
    post_time = evidence.get("first_post_publication_target_observation_observed_at")
    if not post_time:
        raise ValueError(f"no post-publication target observation for {series_id}")
    request_started = evidence.get("first_post_publication_target_observation_request_started_at")
    if not request_started:
        raise ValueError("post-publication positive FRED request was not proven to start after official publication")
    request_started_at = _aware(request_started, "post-publication request start")
    if request_started_at < published:
        raise ValueError("post-publication positive FRED request was not proven to start after official publication")
    post_value = evidence.get("first_post_publication_target_observation_value")
    post_realtime_start = evidence.get("first_post_publication_target_observation_realtime_start")
    if not post_realtime_start:
        raise ValueError("post-publication FRED response has no ALFRED realtime_start")
    if not row.get("availability_date"):
        raise ValueError("ALFRED row has no realtime_start vintage date")
    if row.get("availability_date") != post_realtime_start:
        raise ValueError("ALFRED vintage date does not match post-publication FRED response")
    if _decimal(post_value, "post-publication probe value") != _decimal(row.get("value"), "row value"):
        raise ValueError("post-scheduled probe value does not match the row value")
    digest = str(evidence.get("post_publication_body_sha256") or "")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
        raise ValueError("post-publication probe response SHA-256 missing or invalid")
    _, fred_body = _verified_body(
        base, evidence.get("post_publication_body_path"), digest, "post-publication FRED response"
    )
    try:
        fred_payload = json.loads(fred_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("post-publication FRED response is not valid JSON") from exc
    observations = fred_payload.get("observations")
    if not isinstance(observations, list):
        raise ValueError("post-scheduled FRED response has no observations array")
    target_date = period + "-01"
    found = any(
        isinstance(item, dict)
        and item.get("date") == target_date
        and item.get("realtime_start") == post_realtime_start
        and item.get("value") not in (None, "", ".")
        and _decimal(item.get("value"), "FRED response value") == _decimal(post_value, "post-scheduled probe value")
        for item in observations
    )
    if not found:
        raise ValueError("archived FRED response body does not contain the exact target series period/value")

    upper = _aware(post_time, "first_post_scheduled_target_observation_observed_at")
    if request_started_at > upper:
        raise ValueError("post-publication FRED request start occurs after its response observation")
    negative = evidence.get("first_post_publication_target_observation_lower_bound_exclusive")
    lower = _aware(negative, "post-publication negative observation") if negative else None
    if lower is not None and lower < published:
        raise ValueError("no definitive negative FRED observation after official publication")
    if lower is not None and lower > upper:
        raise ValueError("post-publication availability interval bounds are invalid")
    enriched = dict(row)
    enriched.update({
        "published_at": published.isoformat(),
        "published_at_source": bundle["published_at_source"],
        "availability_date": post_realtime_start,
        "availability_evidence_realtime_start": post_realtime_start,
        "availability_evidence_type": "direct_fred_series_observation_endpoint_probe",
        "availability_evidence_series_id": series_id,
        "availability_evidence_period": period,
        "availability_evidence_value": str(post_value),
        "availability_evidence_response_sha256": digest,
        "availability_evidence_body_path": evidence["post_publication_body_path"],
        "availability_evidence_verified": True,
        "actual_available_at": None,
        "actual_available_interval_lower_bound_exclusive": lower.isoformat() if lower else None,
        "actual_available_interval_upper_bound_inclusive": upper.isoformat(),
    })
    return enriched


def attach_probe_evidence_to_rows(rows: list[dict], bundle: dict, *, root: str | Path, bundle_path: str | Path, alfred_index_path: str | Path) -> tuple[list[dict], dict]:
    """Attach one probe bundle to matching ALFRED monthly rows, preserving all others."""
    bundle_period = str(bundle.get("reference_period") or "")
    if re.fullmatch(r"\d{4}-\d{2}", bundle_period):
        canonical_period = bundle_period
    else:
        try:
            canonical_period = datetime.strptime(bundle_period, "%B %Y").strftime("%Y-%m")
        except ValueError as exc:
            raise ValueError("probe bundle reference period is invalid") from exc
    output = [dict(row) for row in rows]
    base = Path(root).resolve(strict=True)
    bundle_file = Path(bundle_path)
    if not bundle_file.is_absolute():
        bundle_file = base / bundle_file
    bundle_file = bundle_file.resolve(strict=True)
    if not bundle_file.is_file() or not bundle_file.is_relative_to(base):
        raise ValueError("probe bundle must be a file inside evidence root")
    bundle_body = bundle_file.read_bytes()
    try:
        if json.loads(bundle_body.decode("utf-8")) != bundle:
            raise ValueError("probe bundle file content differs from the parsed bundle")
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("probe bundle file is not valid UTF-8 JSON") from exc
    bundle_relative = bundle_file.relative_to(base).as_posix()
    bundle_digest = hashlib.sha256(bundle_body).hexdigest()
    alfred_index_file = Path(alfred_index_path)
    if not alfred_index_file.is_absolute():
        alfred_index_file = base / alfred_index_file
    if alfred_index_file.is_symlink():
        raise ValueError("ALFRED index symlinks are not permitted")
    alfred_index_file = alfred_index_file.resolve(strict=True)
    if not alfred_index_file.is_file() or not alfred_index_file.is_relative_to(base):
        raise ValueError("ALFRED index must be a file inside evidence root")
    alfred_index_relative = alfred_index_file.relative_to(base).as_posix()
    alfred_index_digest = hashlib.sha256(alfred_index_file.read_bytes()).hexdigest()
    attached = []
    skipped = {}
    observations = bundle.get("direct_fred_endpoint_observations") or {}
    for series_id, evidence in observations.items():
        post_value = evidence.get("first_post_publication_target_observation_value")
        realtime_start = evidence.get("first_post_publication_target_observation_realtime_start")
        if post_value in (None, "") or not realtime_start:
            skipped[series_id] = "missing_post_publication_value_or_realtime_start"
            continue
        same_period = [
            (index, row) for index, row in enumerate(output)
            if row.get("series_id") == series_id and row.get("period") == canonical_period
        ]
        if not same_period:
            skipped[series_id] = "no_alfred_row_for_series_and_period"
            continue
        strict_quality = [
            (index, row) for index, row in same_period
            if row.get("vintage_quality") in STRICT_VINTAGE_QUALITIES
        ]
        if not strict_quality:
            skipped[series_id] = "no_strict_eligible_vintage_quality_row"
            continue
        try:
            value_matches = [
                (index, row) for index, row in strict_quality
                if _decimal(row.get("value"), "ALFRED row value") == _decimal(post_value, "post-publication FRED value")
            ]
        except ValueError as exc:
            skipped[series_id] = str(exc)
            continue
        if not value_matches:
            skipped[series_id] = "no_alfred_row_with_matching_post_publication_value"
            continue
        vintage_matches = [
            (index, row) for index, row in value_matches
            if row.get("availability_date") == realtime_start
            and (not row.get("availability_evidence_realtime_start") or row.get("availability_evidence_realtime_start") == realtime_start)
        ]
        if not vintage_matches:
            skipped[series_id] = "no_alfred_row_with_matching_realtime_start"
            continue
        unattached_matches = [(index, row) for index, row in vintage_matches if not row.get("availability_evidence_type")]
        if not unattached_matches:
            skipped[series_id] = "row_already_has_endpoint_evidence"
            continue
        if len(unattached_matches) != 1:
            raise ValueError(f"ambiguous matching ALFRED rows for {series_id} {canonical_period}")
        index, row = unattached_matches[0]
        alfred_identity = verify_alfred_row_provenance(
            row, root=base, index_path=alfred_index_file,
            expected_index_sha256=alfred_index_digest,
        )
        enriched = attach_probe_evidence(row, bundle, root=root)
        enriched.update(alfred_identity)
        enriched["availability_evidence_bundle_path"] = bundle_relative
        enriched["availability_evidence_bundle_sha256"] = bundle_digest
        output[index] = enriched
        attached.append(series_id)
    return output, {
        "source_id": bundle.get("source_id"),
        "reference_period": bundle_period,
        "published_at": bundle.get("published_at"),
        "alfred_snapshot_index_path": alfred_index_relative,
        "alfred_snapshot_index_sha256": alfred_index_digest,
        "attached_series_ids": attached,
        "skipped_series": skipped,
    }


def assess_calendar_event_knowability(event: dict, cutoff_at: str) -> dict:
    """Return whether WHSE had archived this exact calendar event by a PIT cutoff.

    Current calendar contents are not retroactively knowable. Only the earliest
    verified WHSE snapshot observation timestamp can establish historical
    calendar knowledge; feed timestamps, event dates, and scheduled times cannot.
    """
    cutoff = _aware(cutoff_at, "cutoff_at")
    first_seen_raw = event.get("first_observed_by_whse_at")
    if not first_seen_raw:
        return {"eligible": False, "reason": "calendar_event_first_observation_missing"}
    try:
        first_seen = _aware(first_seen_raw, "first_observed_by_whse_at")
    except ValueError as exc:
        return {"eligible": False, "reason": str(exc)}
    digest = str(event.get("source_sha256") or "")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
        return {"eligible": False, "reason": "calendar_source_sha256_missing_or_invalid"}
    if not event.get("source_id") or not event.get("event_title"):
        return {"eligible": False, "reason": "calendar_event_identity_incomplete"}
    snapshot_raw = event.get("snapshot_observed_at")
    if snapshot_raw:
        try:
            snapshot_seen = _aware(snapshot_raw, "snapshot_observed_at")
        except ValueError as exc:
            return {"eligible": False, "reason": str(exc)}
        if first_seen > snapshot_seen:
            return {"eligible": False, "reason": "first_observation_after_containing_snapshot"}
    if first_seen > cutoff:
        return {
            "eligible": False,
            "reason": "calendar_event_first_observed_after_cutoff",
            "first_observed_by_whse_at": first_seen.isoformat(),
        }
    return {
        "eligible": True,
        "reason": "calendar_event_archived_by_cutoff",
        "first_observed_by_whse_at": first_seen.isoformat(),
    }


def visible_calendar_events(events: list[dict], cutoff_at: str) -> tuple[list[dict], dict]:
    """Filter official release-calendar events to those WHSE knew by a PIT cutoff."""
    cutoff = _aware(cutoff_at, "cutoff_at")
    visible = []
    excluded_by_reason: dict[str, int] = {}
    for event in events:
        assessment = assess_calendar_event_knowability(event, cutoff_at)
        if assessment["eligible"]:
            visible.append(dict(event))
        else:
            reason = assessment["reason"]
            excluded_by_reason[reason] = excluded_by_reason.get(reason, 0) + 1
    report = {
        "cutoff_at": cutoff.isoformat(),
        "input_events": len(events),
        "visible_events": len(visible),
        "excluded_events": len(events) - len(visible),
        "excluded_by_reason": dict(sorted(excluded_by_reason.items())),
        "interpretation": "Only events with a verified earliest WHSE archive observation at or before cutoff are visible; event dates, scheduled times, feed timestamps, and later snapshots are not retroactive knowledge.",
    }
    return visible, report


def _period_start(row: dict) -> date:
    period = str(row.get("period") or "")
    if len(period) != 7 or period[4] != "-":
        raise ValueError(f"invalid monthly period: {period}")
    return date.fromisoformat(period + "-01")


def visible_rows(rows: list[dict], cutoff_at: str, strict: bool = True, final_data_pseudo: bool = False, *, evidence_root: str | Path | None = None) -> list[dict]:
    cutoff = _aware(cutoff_at, "cutoff_at")
    eligible = []
    for row in rows:
        if strict:
            if assess_pit_eligibility(row, cutoff_at, evidence_root=evidence_root)["eligible"]:
                eligible.append(row)
            continue
        quality = row.get("vintage_quality", "unknown")
        if quality not in PSEUDO_VINTAGE_QUALITIES or _period_start(row) > cutoff.date().replace(day=1):
            continue
        if quality == "final_only" and final_data_pseudo:
            eligible.append(row)
            continue
        published_raw = row.get("published_at")
        if not published_raw:
            continue
        try:
            if _aware(published_raw, "published_at") <= cutoff:
                eligible.append(row)
        except ValueError:
            continue

    grouped: dict[tuple[str, str], list[dict]] = {}
    for row in eligible:
        grouped.setdefault((row.get("series_id"), row.get("period")), []).append(row)
    resolved = []
    for key, versions in grouped.items():
        if strict:
            versions.sort(key=lambda x: _aware(x["published_at"], "published_at"))
            latest_time = _aware(versions[-1]["published_at"], "published_at")
            latest = [x for x in versions if _aware(x["published_at"], "published_at") == latest_time]
        else:
            final = [x for x in versions if x.get("vintage_quality") == "final_only"]
            candidates = final or versions
            def rank(item):
                stamp = _aware(item["published_at"], "published_at") if item.get("published_at") else datetime.min.replace(tzinfo=timezone.utc)
                return stamp
            latest_time = max(rank(x) for x in candidates)
            latest = [x for x in candidates if rank(x) == latest_time]
        values = {_decimal(x.get("value"), "value") for x in latest}
        if len(values) > 1:
            raise ValueError(f"ambiguous same-time vintage for {key}")
        resolved.append(sorted(latest, key=lambda x: str(x.get("source_id") or ""))[-1])
    return sorted(resolved, key=lambda x: (str(x.get("series_id")), str(x.get("period"))))


def latest_outcome(rows: list[dict]) -> dict:
    """Select the latest supplied outcome vintage; this is not a PIT decision."""
    if not rows:
        raise ValueError("at least one outcome row is required")

    def rank(row):
        if row.get("published_at"):
            return _aware(row["published_at"], "published_at")
        availability = row.get("availability_date") or row.get("vintage_start")
        if availability:
            return datetime.combine(
                date.fromisoformat(availability),
                datetime.max.time(),
                tzinfo=timezone.utc,
            )
        return datetime.min.replace(tzinfo=timezone.utc)

    latest_rank = max(rank(row) for row in rows)
    latest = [row for row in rows if rank(row) == latest_rank]
    if len({_decimal(x.get("value"), "outcome value") for x in latest}) > 1:
        raise ValueError("ambiguous latest supplied outcome vintage")
    return sorted(latest, key=lambda x: str(x.get("source_id") or ""))[-1]
