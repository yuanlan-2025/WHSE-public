"""Verify direct BLS evidence without overstating timestamp trust.

Hash verification establishes byte integrity, not the authenticity of
self-reported capture timestamps. Until a trusted timestamp attestation is
verified, this module can validate an evidence bundle but cannot grant strict
PIT eligibility.
"""
from __future__ import annotations

from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from zoneinfo import ZoneInfo
from pathlib import Path, PurePosixPath
from urllib.parse import urlsplit
import hashlib
import json
import re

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


def _plain_text(body: bytes) -> str:
    import html
    decoded = body.decode("utf-8", errors="replace")
    plain = html.unescape(re.sub(r"<[^>]*>", " ", decoded))
    return re.sub(r"\s+", " ", plain)


def _parse_bls_embargo(body: bytes, scheduled_at: str) -> dict:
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
        raise ValueError("BLS release notice has no explicit embargo timestamp")
    hour, minute, ampm, weekday, month, day, year = match.groups()
    ampm = "AM" if ampm.casefold() == "a" else "PM"
    local_naive = datetime.strptime(
        f"{hour}:{minute} {ampm} {month} {day} {year}", "%I:%M %p %B %d %Y"
    )
    local = local_naive.replace(tzinfo=ZoneInfo("America/New_York"))
    if local.strftime("%A").casefold() != weekday.casefold():
        raise ValueError("BLS embargo notice weekday does not match its date")
    scheduled = _aware(scheduled_at, "scheduled_at").astimezone(ZoneInfo("America/New_York"))
    if local.date() != scheduled.date():
        raise ValueError("BLS embargo notice date does not match the scheduled release date")
    return {"published_at": local.astimezone(timezone.utc), "excerpt": match.group(0)}


def _expected_release_content_matches(body: bytes, source_id: str, period_label: str) -> bool:
    keywords = {"bls_cpi": "consumer price index", "bls_employment": "employment situation"}
    plain = _plain_text(body).casefold()
    return source_id in keywords and period_label.casefold() in plain and keywords[source_id] in plain


BLS_SERIES = {
    "bls_cpi": {"CUSR0000SA0", "CUSR0000SA0L1E"},
    "bls_employment": {"LNS14000000", "CES0000000001"},
}
BLS_API_V1_ENDPOINT = ("api.bls.gov", "/publicAPI/v1/timeseries/data")


def _verified_file(root: Path, relative_value: str, digest_value: str, label: str) -> bytes:
    raw_relative = str(relative_value or "")
    # Evidence bundle paths use POSIX separators on every platform. Reject
    # Windows separators explicitly so a backslash cannot hide intermediate
    # path components from the component-by-component symlink check.
    if "\\" in raw_relative:
        raise ValueError(f"unsafe {label} path")
    relative = PurePosixPath(raw_relative)
    if not relative.parts or relative.is_absolute() or ".." in relative.parts:
        raise ValueError(f"unsafe {label} path")
    candidate = root.joinpath(*relative.parts)
    cursor = root
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError(f"{label} symlinks are not permitted")
    path = candidate.resolve(strict=True)
    if not path.is_file() or not path.is_relative_to(root):
        raise ValueError(f"{label} must be a file inside evidence root")
    body = path.read_bytes()
    digest = str(digest_value or "").lower()
    if not re.fullmatch(r"[0-9a-f]{64}", digest):
        raise ValueError(f"{label} SHA-256 is missing or invalid")
    if hashlib.sha256(body).hexdigest() != digest:
        raise ValueError(f"{label} SHA-256 mismatch")
    return body


def _period_parts(period: str) -> tuple[str, str]:
    if not re.fullmatch(r"\d{4}-\d{2}", str(period or "")):
        raise ValueError("row period must use YYYY-MM")
    year, month = period.split("-")
    if not 1 <= int(month) <= 12:
        raise ValueError("row period month is invalid")
    return year, f"M{month}"


def _extract_bls_value(payload: dict, series_id: str, period: str) -> Decimal:
    if not isinstance(payload, dict) or payload.get("status") != "REQUEST_SUCCEEDED":
        raise ValueError("BLS API response status is not REQUEST_SUCCEEDED")
    results = payload.get("Results")
    if isinstance(results, dict):
        series = results.get("series")
    elif isinstance(results, list):
        series = [
            item
            for group in results if isinstance(group, dict)
            for item in (group.get("series") or [])
        ]
    else:
        series = None
    if not isinstance(series, list):
        raise ValueError("BLS API response Results.series is invalid")
    matching_series = [item for item in series if isinstance(item, dict) and item.get("seriesID") == series_id]
    if len(matching_series) != 1:
        raise ValueError("BLS API response must contain exactly one matching series")
    year, period_code = _period_parts(period)
    data = matching_series[0].get("data")
    if not isinstance(data, list):
        raise ValueError("BLS API series data is invalid")
    matching_rows = [
        item for item in data
        if isinstance(item, dict) and str(item.get("year")) == year and item.get("period") == period_code
    ]
    if len(matching_rows) != 1:
        raise ValueError("BLS API response must contain exactly one matching observation period")
    try:
        value = Decimal(str(matching_rows[0].get("value")))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError("BLS API observation value is not numeric") from exc
    if not value.is_finite():
        raise ValueError("BLS API observation value must be finite")
    return value


def assess_bls_direct_source_pit(row: dict, bundle: dict, cutoff_at: str, *, evidence_root: str | Path) -> dict:
    """Verify one BLS observation against direct, hash-verified source evidence."""
    try:
        cutoff = _aware(cutoff_at, "cutoff_at")
        if not isinstance(row, dict) or not isinstance(bundle, dict):
            raise ValueError("row and bundle must be objects")
        series_id = str(row.get("series_id") or "")
        period = str(row.get("period") or "")
        source_id = str(bundle.get("source_id") or "")
        if series_id not in BLS_SERIES.get(source_id, set()):
            raise ValueError("BLS source family does not authorize this series")
        if not period or bundle.get("reference_period") != period:
            raise ValueError("BLS release reference period does not match row period")
        _period_parts(period)

        published_raw = bundle.get("published_at")
        if bundle.get("published_at_source") != "official_bls_release_embargo_notice":
            raise ValueError("publication timestamp is not from an official BLS embargo notice")
        if bundle.get("published_at_validation") != "explicit_official_embargo_notice":
            raise ValueError("BLS embargo notice has not passed explicit validation")
        published = _aware(published_raw, "published_at")
        if published > cutoff:
            raise ValueError("official publication is after cutoff")

        notice_url = urlsplit(str(bundle.get("publication_notice_url") or ""))
        release_slug = {"bls_cpi": "cpi", "bls_employment": "empsit"}[source_id]
        notice_path = notice_url.path.casefold()
        valid_notice_path = (
            notice_path == f"/news.release/{release_slug}.htm"
            or re.fullmatch(
                rf"/news\.release/archives/{release_slug}_\d{{8}}\.htm",
                notice_path,
            ) is not None
        )
        if (
            notice_url.scheme != "https"
            or notice_url.netloc.casefold() not in {"www.bls.gov", "bls.gov"}
            or not valid_notice_path
            or notice_url.query
            or notice_url.fragment
        ):
            raise ValueError("publication notice URL is not the official BLS release archive")

        root = Path(evidence_root).resolve(strict=True)
        notice_body = _verified_file(
            root, bundle.get("publication_notice_body_path"),
            bundle.get("publication_notice_body_sha256"), "BLS publication notice",
        )
        release_period_label = datetime.strptime(period, "%Y-%m").strftime("%B %Y")
        if not _expected_release_content_matches(notice_body, source_id, release_period_label):
            raise ValueError("BLS release notice does not match source family and reference period")
        scheduled = _aware(bundle.get("scheduled_at"), "scheduled_at")
        parsed = _parse_bls_embargo(notice_body, bundle.get("scheduled_at"))
        if parsed["published_at"] != published:
            raise ValueError("BLS notice bytes do not verify published_at")
        if published != scheduled:
            raise ValueError("BLS embargo timestamp does not match the official scheduled release time")

        if bundle.get("endpoint_source_id") != "bls_public_api_v1":
            raise ValueError("endpoint source is not the official BLS API v1")
        endpoint = urlsplit(str(bundle.get("endpoint_url") or ""))
        if (
            endpoint.scheme != "https"
            or endpoint.netloc.casefold() != BLS_API_V1_ENDPOINT[0]
            or endpoint.path not in {
                BLS_API_V1_ENDPOINT[1],
                BLS_API_V1_ENDPOINT[1] + "/",
            }
            or endpoint.query
            or endpoint.fragment
        ):
            raise ValueError("endpoint URL is not the official BLS API v1 endpoint")

        if bundle.get("endpoint_method") != "POST":
            raise ValueError("BLS API v1 request method must be POST")
        request_started = _aware(bundle.get("endpoint_request_started_at"), "endpoint request start")
        observed = _aware(bundle.get("endpoint_observed_at"), "endpoint response observation")
        if request_started < published:
            raise ValueError("BLS API request began before official publication")
        if observed < request_started:
            raise ValueError("BLS API response observation precedes request start")
        if observed > cutoff:
            raise ValueError("BLS API observation was not captured by cutoff")

        request_body = _verified_file(
            root, bundle.get("endpoint_request_body_path"),
            bundle.get("endpoint_request_body_sha256"), "BLS API request",
        )
        try:
            request_payload = json.loads(request_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("BLS API request body is not valid UTF-8 JSON") from exc
        year, _ = _period_parts(period)
        if (
            not isinstance(request_payload, dict)
            or request_payload.get("seriesid") != [series_id]
            or str(request_payload.get("startyear")) != year
            or str(request_payload.get("endyear")) != year
        ):
            raise ValueError("BLS API request body does not identify the exact series and observation year")

        response_body = _verified_file(
            root, bundle.get("endpoint_response_body_path"),
            bundle.get("endpoint_response_body_sha256"), "BLS API response",
        )
        try:
            payload = json.loads(response_body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("BLS API response is not valid UTF-8 JSON") from exc
        observed_value = _extract_bls_value(payload, series_id, period)
        row_value = _decimal(row.get("value"), "row value")
        if observed_value != row_value:
            raise ValueError("BLS API response value does not match row value")

        return {
            "eligible": False,
            "evidence_valid": True,
            "reason": (
                "capture timestamps are self-asserted bundle metadata; "
                "an independently verifiable trusted timestamp attestation is required"
            ),
            "series_id": series_id,
            "period": period,
            "published_at": published.isoformat(),
            "claimed_endpoint_observed_at": observed.isoformat(),
            "availability_basis": "untrusted_self_reported_capture_timestamp",
            "endpoint_request_sha256": hashlib.sha256(request_body).hexdigest(),
            "endpoint_response_sha256": hashlib.sha256(response_body).hexdigest(),
        }
    except (OSError, ValueError, TypeError, KeyError) as exc:
        return {"eligible": False, "reason": str(exc)}
