"""Fail-closed gate that binds a FEDFUNDS probe run to its scheduled slot.

A scheduled run is identified by the cron expression that triggered it, not
by the moment the runner happened to start. GitHub may hand a run to a runner
minutes after the scheduled minute, and the runner clock must never be used to
reconstruct which slot the run belongs to: a runner that starts after the
window closed must be recorded as ``missed_window`` instead of probing the
current hour.

The gate therefore produces a window identity:

    window_id, scheduled_cron, scheduled_at, window_start, window_end,
    run_created_at, runner_started_at, start_delay_seconds

and only runs the probe when the identity is unambiguous.

A window identity is only ever produced for a release date that is registered
in the release-event registry. The workflow used to carry a hard-coded
release date, which made every weekday run compute a window for a date that
was not a release date at all; the identity was still archived and pushed to
``main``. A date without a registered event now produces no identity, no
probe and no archive entry.

The day the run belongs to comes from the workflow run creation time, which
the workflow-run API reports, and never from the runner clock. A runner that
was unavailable may start a day after the slot it was created for; looking up
the runner's day would find no registered event and the missed window would
leave no record at all. When the creation time cannot be read, the run's day
stays unknown and the gate reports ``identity_unavailable`` instead of
borrowing the runner start time.
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .fedfunds_release_events import (
    ReleaseEventRegistryError,
    events_for_date,
    event_for_release_date,
    load_registry,
)

NEW_YORK = ZoneInfo("America/New_York")

# The four registered observation slots of the FEDFUNDS release date, expressed
# as the local New York hour of the window start. The UTC cron expressions are
# the paired ones that GitHub schedules; the DST pairing is resolved at
# runtime, never by arithmetic on a fixed offset.
WINDOW_HOURS_ET = (0, 6, 12, 18)

# Cron expression -> local New York window hour. GitHub reports the cron that
# triggered the run in ``github.event.schedule``, which is what makes the four
# slots distinguishable at all.
#
# Both offsets are registered. The crons are expressed in UTC because
# ``schedule.timezone`` is not available for this private repository, so the
# same local slot fires at a different UTC minute depending on whether the
# release date is in standard time or in daylight saving time. Registering
# only the standard-time crons would leave the summer half of the year
# unprobeable, and the gate would refuse every summer run as an offset
# mismatch.
SCHEDULE_CRON_TO_WINDOW_HOUR = {
    # Standard time (UTC-5): 00:00 / 06:00 / 12:00 / 18:00 New York.
    "0 5 * * 1-5": 0,
    "0 11 * * 1-5": 6,
    "0 17 * * 1-5": 12,
    "0 23 * * 1-5": 18,
    # Daylight saving time (UTC-4): the same four local slots.
    "0 4 * * 1-5": 0,
    "0 10 * * 1-5": 6,
    "0 16 * * 1-5": 12,
    "0 22 * * 1-5": 18,
}

# A run may start late, but it must still be inside the observation window.
# Beyond this delay the window is considered lost and must not be probed.
MAX_START_DELAY_SECONDS = 60 * 60

# How far before the scheduled minute a run may still start.
EARLY_START_TOLERANCE_SECONDS = 15 * 60

# Provenance of the run creation timestamp. The creation time is read from the
# workflow-run API; when that read fails the field stays empty instead of
# borrowing the runner start time, so the evidence never mixes two different
# clocks.
RUN_CREATED_AT_SOURCE_API = "workflow_run_api"
RUN_CREATED_AT_SOURCE_UNAVAILABLE = "unavailable"
RUN_CREATED_AT_QUALITY_VERIFIED = "verified"
RUN_CREATED_AT_QUALITY_MISSING = "missing"

# Where the local New York date of the run came from.
#
# ``run_created_at``  the date the workflow run was created, read from the
#                     workflow-run API. For a scheduled run this is the date
#                     of the slot the run belongs to.
# ``explicit_release_date``  a manual dispatch named the registered release
#                     date itself.
#
# The runner start time is deliberately not one of these. A run whose runner
# was unavailable may start a day later, and the date the runner happened to
# start on is not the date the run was created for.
ET_DATE_SOURCE_RUN_CREATED_AT = "run_created_at"
ET_DATE_SOURCE_EXPLICIT_RELEASE_DATE = "explicit_release_date"

# Status of a run whose date cannot be established. The gate refuses to
# guess: a runner start time is not a creation time, and a run that cannot
# be bound to a date must not produce a window identity.
IDENTITY_UNAVAILABLE = "identity_unavailable"
MANUAL_DISPATCH_WITHOUT_RELEASE_DATE = "manual_dispatch_without_release_date"


class WindowIdentityError(ValueError):
    """Raised when the window identity cannot be established."""


def _aware(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise WindowIdentityError("timestamps must be timezone-aware")
    return value.astimezone(timezone.utc)


def window_hour_for_cron(schedule_cron: str) -> int:
    """Return the local New York window hour for a registered cron expression."""
    try:
        return SCHEDULE_CRON_TO_WINDOW_HOUR[schedule_cron.strip()]
    except KeyError as exc:
        raise WindowIdentityError(
            f"unregistered schedule cron: {schedule_cron!r}"
        ) from exc


def registered_crons() -> list[str]:
    return list(SCHEDULE_CRON_TO_WINDOW_HOUR)


def _parse_iso(value: str, *, field: str) -> datetime:
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise WindowIdentityError(f"{field} is not an ISO timestamp: {value!r}") from exc
    return _aware(parsed)


def _parse_optional_iso(value: str | None, *, field: str) -> datetime | None:
    """Parse an optional timestamp. An empty value means "not available"."""
    if value is None or not str(value).strip():
        return None
    return _parse_iso(str(value).strip(), field=field)


def _expected_utc_cron_for_slot(window_hour_et: int, release_date: str) -> str:
    """Return the UTC cron that fires at the given local New York hour.

    The crons in the workflow are expressed in UTC because
    ``schedule.timezone`` is not available for this repository. The pairing
    therefore depends on the UTC offset of New York on the release date, so
    it has to be computed rather than assumed.
    """
    try:
        release_day = datetime.fromisoformat(release_date).date()
    except (TypeError, ValueError) as exc:
        raise WindowIdentityError(f"invalid release_date: {release_date!r}") from exc
    local = datetime(
        release_day.year, release_day.month, release_day.day,
        window_hour_et, 0, tzinfo=NEW_YORK,
    )
    utc = local.astimezone(timezone.utc)
    return f"{utc.minute} {utc.hour} * * 1-5"


def resolve_registered_event(
    registry: dict,
    *,
    et_date: date | None,
    requested_release_date: str | None = None,
) -> tuple[dict | None, str | None]:
    """Find the registered release event this run may act on.

    Returns ``(event, error)``. When no event is registered for the date the
    run must not produce a window identity at all: the error is the reason
    and the event is ``None``.
    """
    if requested_release_date:
        event = event_for_release_date(registry, requested_release_date)
        if event is None:
            return None, "release_date_not_registered"
        return event, None
    if et_date is None:
        return None, IDENTITY_UNAVAILABLE
    matches = events_for_date(registry, et_date)
    if not matches:
        return None, "no_registered_event"
    if len(matches) > 1:
        return None, "ambiguous_registered_event"
    return matches[0], None


def resolve_run_date(
    *,
    event_name: str,
    requested_release_date: str | None,
    run_created_at: datetime | None,
) -> tuple[date | None, str | None, str | None]:
    """Establish the local New York date this run belongs to.

    Returns ``(et_date, date_source, error)``.

    A scheduled run belongs to the day the workflow run was created, which
    the workflow-run API reports. The runner may start much later, possibly
    after midnight, and using the runner's date would look up the wrong day
    and lose the record of a window that was missed.

    When the creation time cannot be read the date stays unknown. The gate
    then reports ``identity_unavailable`` instead of borrowing the runner
    start time, which would dress a runner clock up as a creation clock.
    """
    if requested_release_date:
        try:
            requested = datetime.fromisoformat(requested_release_date).date()
        except (TypeError, ValueError) as exc:
            raise WindowIdentityError(
                f"invalid release date: {requested_release_date!r}"
            ) from exc
        return requested, ET_DATE_SOURCE_EXPLICIT_RELEASE_DATE, None

    if run_created_at is not None:
        return (
            _aware(run_created_at).astimezone(NEW_YORK).date(),
            ET_DATE_SOURCE_RUN_CREATED_AT,
            None,
        )

    if event_name == "workflow_dispatch":
        return None, None, MANUAL_DISPATCH_WITHOUT_RELEASE_DATE
    return None, None, IDENTITY_UNAVAILABLE


def build_window_identity(
    *,
    schedule_cron: str,
    release_date: str,
    run_created_at: datetime | None,
    runner_started_at: datetime,
    duration_seconds: int,
    run_created_at_source: str = RUN_CREATED_AT_SOURCE_API,
    et_date_source: str = ET_DATE_SOURCE_RUN_CREATED_AT,
    evaluated_at: datetime | None = None,
) -> dict:
    """Build the identity of the observation window this run belongs to.

    The identity is derived from the registered cron expression and the
    registered release date only. The runner start time is recorded as an
    observation, never used to pick the slot or the day.

    ``run_created_at`` may be ``None``: the workflow-run API is the only
    source for the creation timestamp and it can fail. The field then stays
    empty and is reported as missing rather than being filled with the runner
    start time, which would mix two different clocks in the evidence.
    """
    if duration_seconds <= 0:
        raise WindowIdentityError("duration_seconds must be positive")

    window_hour_et = window_hour_for_cron(schedule_cron)

    created = _aware(run_created_at) if run_created_at is not None else None
    started = _aware(runner_started_at)

    # The scheduled instant is the registered release date at the window hour,
    # expressed in New York time so the DST pairing is resolved by the tz
    # database instead of by a fixed UTC offset.
    try:
        release_day = datetime.fromisoformat(release_date).date()
    except (TypeError, ValueError) as exc:
        raise WindowIdentityError(f"invalid release_date: {release_date!r}") from exc
    scheduled_local = datetime(
        release_day.year, release_day.month, release_day.day,
        window_hour_et, 0, tzinfo=NEW_YORK,
    )
    scheduled_at = scheduled_local.astimezone(timezone.utc)
    window_start = scheduled_at
    window_end = scheduled_at + timedelta(seconds=duration_seconds)

    start_delay = (started - scheduled_at).total_seconds()

    window_id = "{date}T{slot:02d}ET-{schedule_sha}".format(
        date=release_date,
        slot=window_hour_et,
        schedule_sha=__import__("hashlib").sha256(
            schedule_cron.encode("utf-8")
        ).hexdigest()[:8],
    )

    expected_cron = _expected_utc_cron_for_slot(window_hour_et, release_date)
    fired_cron = schedule_cron.strip()
    identity = {
        "window_id": window_id,
        "scheduled_cron": fired_cron,
        "expected_utc_cron_for_release_date": expected_cron,
        "cron_matches_release_date_offset": expected_cron == fired_cron,
        "scheduled_at": scheduled_at.isoformat(),
        "scheduled_at_local": scheduled_local.isoformat(),
        "window_start": window_start.isoformat(),
        "window_end": window_end.isoformat(),
        "window_hour_et": window_hour_et,
        "release_date": release_date,
        "duration_seconds": duration_seconds,
        "run_created_at": created.isoformat() if created is not None else None,
        "run_created_at_source": (
            run_created_at_source if created is not None
            else RUN_CREATED_AT_SOURCE_UNAVAILABLE
        ),
        "run_created_at_quality": (
            RUN_CREATED_AT_QUALITY_VERIFIED if created is not None
            else RUN_CREATED_AT_QUALITY_MISSING
        ),
        "runner_started_at": started.isoformat(),
        "start_delay_seconds": round(start_delay, 3),
        "max_start_delay_seconds": MAX_START_DELAY_SECONDS,
        "et_date_source": et_date_source,
        "local_date_et": release_date,
    }
    if evaluated_at is not None:
        # The day the runner started on. It is recorded next to the day the
        # run belongs to, because a run that crossed midnight is exactly the
        # case the creation timestamp exists for.
        runner_local_date = _aware(evaluated_at).astimezone(NEW_YORK).date()
        identity["evaluated_local_date_et"] = runner_local_date.isoformat()
        identity["run_crossed_local_midnight"] = (
            runner_local_date.isoformat() != release_date
        )
    return identity


def evaluate_window(
    identity: dict,
    *,
    now: datetime,
    event_name: str,
) -> dict:
    """Decide whether the identified window may still be probed.

    Returns a decision dictionary. ``status`` is one of:

    ``run_probe``          the window is open, probe it
    ``missed_window``      the window closed before the runner started
    ``not_yet_open``       the runner started before the window opens
    ``unsupported_trigger`` the trigger type is not recognised
    """
    if event_name not in {"schedule", "workflow_dispatch"}:
        return {**identity, "status": "unsupported_trigger", "run_probe": False}

    current = _aware(now)
    window_start = _parse_iso(identity["window_start"], field="window_start")
    window_end = _parse_iso(identity["window_end"], field="window_end")
    started = _parse_iso(identity["runner_started_at"], field="runner_started_at")

    decision = {**identity, "evaluated_at": current.isoformat()}

    # The cron expressions in the workflow are expressed in UTC. If the UTC
    # offset of New York on the release date does not match the offset the
    # cron was written for, the fired cron does not correspond to the
    # registered local slot and the run must not probe it. This is checked
    # before the window timing, because an offset mismatch explains a
    # "missed" window far better than the timing does.
    if not identity.get("cron_matches_release_date_offset", True):
        decision.update(status="cron_offset_mismatch", run_probe=False)
        return decision

    if started > window_end:
        decision.update(status="missed_window", run_probe=False)
        return decision
    if started < window_start - timedelta(seconds=EARLY_START_TOLERANCE_SECONDS):
        decision.update(status="not_yet_open", run_probe=False)
        return decision
    delay = identity["start_delay_seconds"]
    if delay > MAX_START_DELAY_SECONDS:
        decision.update(status="missed_window", run_probe=False)
        return decision

    if current > window_end:
        decision.update(status="missed_window", run_probe=False)
        return decision

    decision.update(status="run_probe", run_probe=True)
    return decision


def _empty_decision(status: str, *, evaluated_at: datetime, **extra) -> dict:
    """A decision without a window identity.

    The empty ``window_id`` is what keeps the workflow from archiving
    anything: a run on a date without a registered release event must not
    leave a record behind, let alone push one to ``main``.
    """
    return {
        "window_id": "",
        "status": status,
        "run_probe": False,
        "evaluated_at": evaluated_at.isoformat(),
        **extra,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schedule-cron", required=True)
    parser.add_argument(
        "--events-config", required=True,
        help="release-event registry; only registered release dates may be probed",
    )
    parser.add_argument(
        "--release-date", default="",
        help="optional explicit release date; must be registered in the registry",
    )
    parser.add_argument("--run-created-at", default="")
    parser.add_argument(
        "--run-created-at-source", default=RUN_CREATED_AT_SOURCE_API,
        help="provenance of --run-created-at",
    )
    parser.add_argument("--runner-started-at", required=True)
    parser.add_argument("--duration-seconds", type=int, required=True)
    parser.add_argument(
        "--event-name", default=os.environ.get("GITHUB_EVENT_NAME", "")
    )
    parser.add_argument(
        "--now-utc", default="",
        help="override the evaluation instant (ISO timestamp); empty means now",
    )
    parser.add_argument("--identity-out", default="")
    args = parser.parse_args()

    if args.now_utc.strip():
        evaluated_at = _parse_iso(args.now_utc.strip(), field="now_utc")
    else:
        evaluated_at = datetime.now(timezone.utc)
    runner_started = _parse_iso(args.runner_started_at, field="runner_started_at")
    run_created = _parse_optional_iso(args.run_created_at, field="run_created_at")

    try:
        registry = load_registry(args.events_config)
    except ReleaseEventRegistryError as exc:
        raise WindowIdentityError(str(exc)) from exc

    # The local New York date of the run decides which registered event, if
    # any, this run may act on. It is a date, never a slot: the slot comes
    # from the cron alone.
    #
    # The date comes from the workflow run creation time, because a runner
    # that was unavailable may start a day later and looking up that day
    # would lose the record of the window that was missed.
    et_date, et_date_source, date_error = resolve_run_date(
        event_name=args.event_name,
        requested_release_date=args.release_date.strip() or None,
        run_created_at=run_created,
    )
    event, event_error = resolve_registered_event(
        registry,
        et_date=et_date,
        requested_release_date=args.release_date.strip() or None,
    )

    if event is None:
        decision = _empty_decision(
            date_error or event_error or "no_registered_event",
            evaluated_at=evaluated_at,
            local_date_et=et_date.isoformat() if et_date else "",
            runner_local_date_et=evaluated_at.astimezone(NEW_YORK).date().isoformat(),
            et_date_source=et_date_source or "",
            registry_version=registry.get("registry_version"),
        )
    else:
        identity = build_window_identity(
            schedule_cron=args.schedule_cron,
            release_date=event["release_date"],
            run_created_at=run_created,
            runner_started_at=runner_started,
            duration_seconds=args.duration_seconds,
            run_created_at_source=args.run_created_at_source,
            et_date_source=et_date_source or ET_DATE_SOURCE_RUN_CREATED_AT,
            evaluated_at=evaluated_at,
        )
        decision = evaluate_window(
            {**identity, "event_id": event["event_id"],
             "reference_period": event["reference_period"],
             "local_date_et": identity["local_date_et"],
             "runner_local_date_et": identity["evaluated_local_date_et"],
             "run_crossed_local_midnight": identity["run_crossed_local_midnight"]},
            now=evaluated_at,
            event_name=args.event_name,
        )

    output_path = os.environ.get("GITHUB_OUTPUT")
    if not output_path:
        raise RuntimeError("GITHUB_OUTPUT is required")
    with open(output_path, "a", encoding="utf-8") as output:
        output.write(f"run_probe={'true' if decision['run_probe'] else 'false'}\n")
        output.write(f"window_id={decision.get('window_id', '')}\n")
        output.write(f"window_status={decision['status']}\n")
        output.write(f"scheduled_at={decision.get('scheduled_at', '')}\n")
        output.write(f"window_start={decision.get('window_start', '')}\n")
        output.write(f"window_end={decision.get('window_end', '')}\n")
        output.write(f"start_delay_seconds={decision.get('start_delay_seconds', '')}\n")
        output.write(f"runner_started_at={decision.get('runner_started_at', '')}\n")
        output.write(f"run_created_at={decision.get('run_created_at') or ''}\n")
        output.write(f"run_created_at_source={decision.get('run_created_at_source', '')}\n")
        output.write(f"run_created_at_quality={decision.get('run_created_at_quality', '')}\n")
        output.write(f"et_date_source={decision.get('et_date_source', '')}\n")
        output.write(f"runner_local_date_et={decision.get('runner_local_date_et', '')}\n")
        output.write(f"run_crossed_local_midnight={decision.get('run_crossed_local_midnight', '')}\n")

    # An identity file is written only when there is an identity. A run on a
    # date without a registered event must leave nothing behind.
    if args.identity_out and decision.get("window_id"):
        Path(args.identity_out).write_text(
            json.dumps(decision, ensure_ascii=False, sort_keys=True, indent=2) + "\n",
            encoding="utf-8",
        )

    print(
        f"window_id={decision.get('window_id', '')} status={decision['status']} "
        f"scheduled_at={decision.get('scheduled_at', '')} "
        f"start_delay_seconds={decision.get('start_delay_seconds', '')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
