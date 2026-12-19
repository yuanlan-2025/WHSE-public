"""Registry of registered FEDFUNDS release events.

A probe run may only produce evidence for a release date that is registered
here. The workflow used to carry a hard-coded ``RELEASE_DATE``, which made
every weekday run compute a window for a date that was not the release date
at all; the identity was still archived and pushed to ``main``.

The registry therefore holds, for every reference period, the release date,
the source that date came from and the rule that reproduces it. The rule is a
cross-check rather than a substitute: the registered date is the
authoritative record, and a disagreement between the two fails closed.

The rule implemented here is the Federal Reserve H.15 rule for the monthly
averages: the release happens on the first business day after month end, and
a business day that is a federal holiday moves to the next business day.
Federal holidays are not inferred; the registry lists them explicitly.
"""
from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

REGISTRY_SCHEMA = "whse.fedfunds_probe_events.v1"
RELEASE_DATE_RULE_FIRST_BUSINESS_DAY = "first_business_day_after_month_end"

# Evidence levels for a registered release date.
#
# ``rule_derived``  the date was produced by applying the officially published
#                   rule to the reference period and the registered holidays.
#                   The rule citation and the captured copy of it are recorded,
#                   and every other captured source is a cross-check.
# ``official_snapshot`` a captured official source states the release date of
#                   that reference period. The rule is still recorded and still
#                   checked, but the date does not depend on it.
EVIDENCE_LEVEL_RULE_DERIVED = "rule_derived"
EVIDENCE_LEVEL_OFFICIAL_SNAPSHOT = "official_snapshot"
EVIDENCE_LEVELS = frozenset(
    {EVIDENCE_LEVEL_RULE_DERIVED, EVIDENCE_LEVEL_OFFICIAL_SNAPSHOT}
)

# Fields every captured source has to carry.
SNAPSHOT_REQUIRED_FIELDS = ("url", "snapshot_path", "sha256", "captured_at")
SHA256_HEX_LENGTH = 64


class ReleaseEventRegistryError(ValueError):
    """Raised when the release-event registry cannot be trusted."""


def _require_sha256(value: object, *, field: str) -> str:
    if not isinstance(value, str) or len(value) != SHA256_HEX_LENGTH:
        raise ReleaseEventRegistryError(f"{field} is not a sha256 digest: {value!r}")
    try:
        int(value, 16)
    except ValueError as exc:
        raise ReleaseEventRegistryError(
            f"{field} is not a hexadecimal sha256 digest: {value!r}"
        ) from exc
    return value


def _require_capture_marker(block: dict, *, field: str) -> None:
    """A capture timestamp is transport metadata and never a publication time."""
    if block.get("captured_at_is_publication_time") is not False:
        raise ReleaseEventRegistryError(
            f"{field} must state captured_at_is_publication_time=false"
        )


def _require_snapshot_fields(block: object, *, field: str) -> dict:
    if not isinstance(block, dict):
        raise ReleaseEventRegistryError(f"{field} must be an object")
    for name in SNAPSHOT_REQUIRED_FIELDS:
        if not block.get(name):
            raise ReleaseEventRegistryError(f"{field} is missing {name}")
    _require_sha256(block.get("sha256"), field=f"{field}.sha256")
    _require_capture_marker(block, field=field)
    return block


def _parse_date(value: str, *, field: str) -> date:
    try:
        return date.fromisoformat(value)
    except (TypeError, ValueError) as exc:
        raise ReleaseEventRegistryError(f"{field} is not an ISO date: {value!r}") from exc


def _parse_reference_period(value: str) -> tuple[int, int]:
    try:
        year_text, month_text = value.split("-")
        year, month = int(year_text), int(month_text)
    except (TypeError, ValueError) as exc:
        raise ReleaseEventRegistryError(
            f"reference_period is not YYYY-MM: {value!r}"
        ) from exc
    if not 1 <= month <= 12:
        raise ReleaseEventRegistryError(f"reference_period has an invalid month: {value!r}")
    return year, month


def _month_end(year: int, month: int) -> date:
    if month == 12:
        return date(year, 12, 31)
    return date(year, month + 1, 1) - timedelta(days=1)


def first_business_day_after_month_end(
    year: int, month: int, holidays: frozenset[date]
) -> date:
    """Return the first business day strictly after the end of the month.

    Saturdays, Sundays and the explicitly registered federal holidays are not
    business days. The holiday set is taken from the registry; nothing is
    inferred from a holiday calendar that was not recorded.
    """
    candidate = _month_end(year, month) + timedelta(days=1)
    while True:
        if candidate.weekday() >= 5 or candidate in holidays:
            candidate += timedelta(days=1)
            continue
        return candidate


def derive_release_date(reference_period: str, holidays: frozenset[date]) -> date:
    """Reproduce the registered release date of a reference period."""
    year, month = _parse_reference_period(reference_period)
    return first_business_day_after_month_end(year, month, holidays)


def validate_release_date_evidence(event: dict, sources: dict[str, dict]) -> None:
    """Fail closed when the release date of an event lacks trustworthy evidence.

    The check is deliberately strict: a release date that cannot be traced to
    a captured official source and an exactly reproducible rule is not a
    registered date, it is a guess.
    """
    event_id = event.get("event_id")
    evidence = event.get("release_date_evidence")
    if not isinstance(evidence, dict):
        raise ReleaseEventRegistryError(
            f"registry event {event_id!r} has no release_date_evidence"
        )
    level = evidence.get("level")
    if level not in EVIDENCE_LEVELS:
        raise ReleaseEventRegistryError(
            f"registry event {event_id!r} has an unsupported evidence level: {level!r}"
        )
    if not evidence.get("method"):
        raise ReleaseEventRegistryError(
            f"registry event {event_id!r} does not state how the date was obtained"
        )

    rule = _require_snapshot_fields(
        evidence.get("rule"), field=f"{event_id}.release_date_evidence.rule"
    )
    for name in ("publisher", "document", "quote"):
        if not rule.get(name):
            raise ReleaseEventRegistryError(
                f"{event_id}.release_date_evidence.rule is missing {name}"
            )
    source = sources.get(rule.get("source_id"))
    if source is None:
        raise ReleaseEventRegistryError(
            f"{event_id}.release_date_evidence.rule references an unknown source: "
            f"{rule.get('source_id')!r}"
        )
    if rule["sha256"] != source["sha256"]:
        raise ReleaseEventRegistryError(
            f"{event_id}.release_date_evidence.rule does not match the registered "
            f"copy of {source['source_id']!r}"
        )
    holiday_source_id = rule.get("holiday_source_id")
    if not holiday_source_id:
        raise ReleaseEventRegistryError(
            f"{event_id}.release_date_evidence.rule does not name the source of "
            f"the federal holidays it used"
        )
    if holiday_source_id not in sources:
        raise ReleaseEventRegistryError(
            f"{event_id}.release_date_evidence.rule references an unknown holiday "
            f"source: {holiday_source_id!r}"
        )

    official = evidence.get("official_snapshot")
    if level == EVIDENCE_LEVEL_OFFICIAL_SNAPSHOT:
        official = _require_snapshot_fields(
            official, field=f"{event_id}.release_date_evidence.official_snapshot"
        )
        for name in ("publisher", "document", "quote"):
            if not official.get(name):
                raise ReleaseEventRegistryError(
                    f"{event_id}.release_date_evidence.official_snapshot is missing {name}"
                )
        snapshot_source = sources.get(official.get("source_id"))
        if snapshot_source is None:
            raise ReleaseEventRegistryError(
                f"{event_id}.release_date_evidence.official_snapshot references an "
                f"unknown source: {official.get('source_id')!r}"
            )
        if official["sha256"] != snapshot_source["sha256"]:
            raise ReleaseEventRegistryError(
                f"{event_id}.release_date_evidence.official_snapshot does not match "
                f"the registered copy of {snapshot_source['source_id']!r}"
            )
    elif official is not None:
        raise ReleaseEventRegistryError(
            f"{event_id} is level {level!r} but carries an official_snapshot block"
        )

    cross_check = evidence.get("cross_check")
    if not isinstance(cross_check, dict):
        raise ReleaseEventRegistryError(
            f"registry event {event_id!r} has no release_date_evidence.cross_check"
        )
    if cross_check.get("rule_derived_date") != event.get("release_date"):
        raise ReleaseEventRegistryError(
            f"{event_id} records a rule-derived date of "
            f"{cross_check.get('rule_derived_date')!r} but registers "
            f"{event.get('release_date')!r}"
        )
    if cross_check.get("agrees_with_registered_date") is not True:
        raise ReleaseEventRegistryError(
            f"{event_id} does not confirm that the rule reproduces the registered date"
        )

    calendar = cross_check.get("calendar")
    if calendar is not None:
        if not isinstance(calendar, dict):
            raise ReleaseEventRegistryError(
                f"{event_id}.release_date_evidence.cross_check.calendar must be an object"
            )
        for name in ("source_id", "month_status", "h15_release_on_date", "sha256"):
            if name not in calendar:
                raise ReleaseEventRegistryError(
                    f"{event_id}.release_date_evidence.cross_check.calendar is missing {name}"
                )
        month_status = calendar["month_status"]
        on_date = calendar["h15_release_on_date"]
        if month_status == "captured":
            if on_date is not True:
                raise ReleaseEventRegistryError(
                    f"{event_id} registers {event.get('release_date')} but the captured "
                    f"release calendar does not list an H.15 release on that date"
                )
        elif month_status == "not_rendered":
            if on_date is not None:
                raise ReleaseEventRegistryError(
                    f"{event_id} claims an H.15 release day for a month that was not "
                    f"captured"
                )
        else:
            raise ReleaseEventRegistryError(
                f"{event_id}.release_date_evidence.cross_check.calendar has an "
                f"unknown month status: {month_status!r}"
            )
        calendar_source = sources.get(calendar.get("source_id"))
        if calendar_source is None:
            raise ReleaseEventRegistryError(
                f"{event_id} references an unknown calendar source: "
                f"{calendar.get('source_id')!r}"
            )
        if calendar.get("sha256") != calendar_source["sha256"]:
            raise ReleaseEventRegistryError(
                f"{event_id} does not match the registered copy of the release "
                f"calendar {calendar_source['source_id']!r}"
            )

    package = cross_check.get("ddp_package")
    if package is not None:
        if not isinstance(package, dict):
            raise ReleaseEventRegistryError(
                f"{event_id}.release_date_evidence.cross_check.ddp_package must be an object"
            )
        package_source = sources.get(package.get("source_id"))
        if package_source is None:
            raise ReleaseEventRegistryError(
                f"{event_id} references an unknown package source: "
                f"{package.get('source_id')!r}"
            )
        if package.get("sha256") != package_source["sha256"]:
            raise ReleaseEventRegistryError(
                f"{event_id} does not match the registered copy of the DDP package "
                f"{package_source['source_id']!r}"
            )
        if not isinstance(package.get("reference_period_covered_by_snapshot"), bool):
            raise ReleaseEventRegistryError(
                f"{event_id} does not state whether the captured package covers its "
                f"reference period"
            )


def validate_evidence_sources(raw: dict) -> dict[str, dict]:
    """Validate the captured sources the registry refers to."""
    entries = raw.get("evidence_sources")
    if not isinstance(entries, list) or not entries:
        raise ReleaseEventRegistryError(
            "release-event registry has no evidence_sources"
        )
    sources: dict[str, dict] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise ReleaseEventRegistryError("every evidence source must be an object")
        source_id = entry.get("source_id")
        if not source_id:
            raise ReleaseEventRegistryError("an evidence source has no source_id")
        if source_id in sources:
            raise ReleaseEventRegistryError(
                f"two evidence sources share the id {source_id!r}"
            )
        _require_snapshot_fields(entry, field=f"evidence_sources[{source_id}]")
        if not entry.get("publisher") or not entry.get("document"):
            raise ReleaseEventRegistryError(
                f"evidence source {source_id!r} is missing publisher or document"
            )
        sources[source_id] = entry
    return sources


def load_registry(path: str | Path) -> dict:
    """Load and validate the release-event registry."""
    registry_path = Path(path)
    try:
        raw = json.loads(registry_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise ReleaseEventRegistryError(
            f"release-event registry not found: {registry_path}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise ReleaseEventRegistryError(
            f"release-event registry is not valid JSON: {exc}"
        ) from exc
    if not isinstance(raw, dict):
        raise ReleaseEventRegistryError("release-event registry must be an object")
    schema = raw.get("registry_schema") or raw.get("schema")
    if schema != REGISTRY_SCHEMA:
        raise ReleaseEventRegistryError(
            f"unexpected release-event registry schema: {schema!r}"
        )
    holidays = frozenset(
        _parse_date(item, field="holidays[]") for item in raw.get("holidays", [])
    )
    sources = validate_evidence_sources(raw)
    holidays_evidence = raw.get("holidays_evidence")
    if not isinstance(holidays_evidence, dict):
        raise ReleaseEventRegistryError(
            "release-event registry has no holidays_evidence"
        )
    holiday_source = sources.get(holidays_evidence.get("source_id"))
    if holiday_source is None:
        raise ReleaseEventRegistryError(
            "holidays_evidence references an unknown source: "
            f"{holidays_evidence.get('source_id')!r}"
        )
    if holidays_evidence.get("sha256") != holiday_source["sha256"]:
        raise ReleaseEventRegistryError(
            "holidays_evidence does not match the registered copy of "
            f"{holiday_source['source_id']!r}"
        )
    if holidays_evidence.get("agrees_with_derived_holidays") is not True:
        raise ReleaseEventRegistryError(
            "the registered federal holidays do not match the published list"
        )
    events = raw.get("events")
    if not isinstance(events, list) or not events:
        raise ReleaseEventRegistryError("release-event registry has no events")

    seen: dict[str, dict] = {}
    for event in events:
        if not isinstance(event, dict):
            raise ReleaseEventRegistryError("every registry event must be an object")
        for field in ("event_id", "source_id", "series_id", "reference_period",
                      "fred_observation_date", "release_date", "release_date_rule"):
            if not event.get(field):
                raise ReleaseEventRegistryError(
                    f"registry event is missing {field}: {event.get('event_id')!r}"
                )
        if event["release_date_rule"] != RELEASE_DATE_RULE_FIRST_BUSINESS_DAY:
            raise ReleaseEventRegistryError(
                "unsupported release_date_rule: "
                f"{event['release_date_rule']!r}"
            )
        release_date = _parse_date(event["release_date"], field="release_date")
        derived = derive_release_date(event["reference_period"], holidays)
        if derived != release_date:
            raise ReleaseEventRegistryError(
                "registered release_date does not match the registered rule for "
                f"{event['event_id']}: {release_date} vs {derived}"
            )
        if release_date.isoformat() in seen:
            raise ReleaseEventRegistryError(
                f"two registry events share the release date {release_date}"
            )
        validate_release_date_evidence(event, sources)
        seen[release_date.isoformat()] = event
    return {**raw, "holidays": holidays, "events": list(seen.values()),
            "evidence_sources": sources}


def events_for_date(registry: dict, et_date: date) -> list[dict]:
    """Return the registry events whose release date is ``et_date``."""
    matches = [
        event for event in registry["events"]
        if event["release_date"] == et_date.isoformat()
    ]
    return sorted(matches, key=lambda event: event["event_id"])


def event_for_release_date(registry: dict, release_date: str) -> dict | None:
    """Return the registry event registered for a release date."""
    wanted = _parse_date(release_date, field="release_date")
    for event in registry["events"]:
        if event["release_date"] == wanted.isoformat():
            return event
    return None
