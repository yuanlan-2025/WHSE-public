"""Fail-closed gate for DST-paired BLS release probe schedules."""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

NEW_YORK = ZoneInfo("America/New_York")
BLS_SOURCES = frozenset({"bls_cpi", "bls_employment"})


def due_events(
    events: list[dict],
    *,
    now: datetime,
    event_name: str,
) -> list[dict]:
    """Return registered BLS events eligible for this workflow invocation.

    Scheduled invocations must match the registered New York calendar date
    and hour, which makes the paired UTC cron entries mutually exclusive
    across DST transitions. Manual dispatch is allowed only inside the
    registered observation window. Unknown trigger types fail closed.
    """
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("now must be timezone-aware")
    if event_name not in {"schedule", "workflow_dispatch"}:
        return []

    utc_now = now.astimezone(timezone.utc)
    local_now = utc_now.astimezone(NEW_YORK)
    due: list[dict] = []
    for event in events:
        if event.get("source_id") not in BLS_SOURCES:
            continue
        scheduled = datetime.fromisoformat(
            event["scheduled_at"].replace("Z", "+00:00")
        )
        if scheduled.tzinfo is None or scheduled.utcoffset() is None:
            raise ValueError("scheduled_at must be timezone-aware")
        local_scheduled = scheduled.astimezone(NEW_YORK)
        if local_now.date() != local_scheduled.date():
            continue

        if event_name == "schedule":
            allowed = (
                local_now.hour == local_scheduled.hour
                and local_scheduled - timedelta(minutes=15)
                <= utc_now
                <= local_scheduled + timedelta(minutes=60)
            )
        else:
            allowed = (
                local_scheduled - timedelta(minutes=10)
                <= utc_now
                <= local_scheduled + timedelta(minutes=60)
            )
        if allowed:
            due.append(event)
    return due


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--events", required=True)
    parser.add_argument("--event-name", default=os.environ.get("GITHUB_EVENT_NAME", ""))
    args = parser.parse_args()

    events = [
        json.loads(line)
        for line in Path(args.events).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    now = datetime.now(timezone.utc)
    due = due_events(events, now=now, event_name=args.event_name)
    output_path = os.environ.get("GITHUB_OUTPUT")
    if not output_path:
        raise RuntimeError("GITHUB_OUTPUT is required")
    with open(output_path, "a", encoding="utf-8") as output:
        output.write(f"run_probe={'true' if due else 'false'}\n")
    print(
        f"local_now={now.astimezone(NEW_YORK).isoformat()} "
        f"due_events={len(due)} run_probe={'true' if due else 'false'}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
