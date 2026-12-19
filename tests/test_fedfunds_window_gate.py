import unittest
from datetime import datetime, timedelta, timezone

from whse.fedfunds_window_gate import (
    EARLY_START_TOLERANCE_SECONDS,
    MAX_START_DELAY_SECONDS,
    SCHEDULE_CRON_TO_WINDOW_HOUR,
    WindowIdentityError,
    build_window_identity,
    evaluate_window,
    window_hour_for_cron,
)


class FedfundsWindowGateTests(unittest.TestCase):
    RELEASE_DATE = "2027-01-04"

    def identity(self, cron, *, created, started, duration=21200):
        return build_window_identity(
            schedule_cron=cron,
            release_date=self.RELEASE_DATE,
            run_created_at=created,
            runner_started_at=started,
            duration_seconds=duration,
        )

    def test_each_cron_maps_to_a_distinct_window_hour(self):
        hours = [window_hour_for_cron(c) for c in SCHEDULE_CRON_TO_WINDOW_HOUR]
        # Four local slots, each registered for the standard-time and the
        # daylight-saving cron.
        self.assertEqual(sorted(set(hours)), [0, 6, 12, 18])
        self.assertEqual(len(hours), 8)

    def test_unregistered_cron_fails_closed(self):
        with self.assertRaises(WindowIdentityError):
            window_hour_for_cron("0 5,11,17,23 * * 1-5")
        with self.assertRaises(WindowIdentityError):
            window_hour_for_cron("*/5 * * * *")

    def test_window_identity_is_derived_from_the_cron_not_the_runner_clock(self):
        # The very same runner start time must map to a different window
        # depending on the cron that triggered the run. Every local slot is
        # registered for both UTC offsets, so there are eight crons and
        # eight distinct window identities.
        started = datetime(2027, 1, 4, 5, 30, tzinfo=timezone.utc)
        created = datetime(2027, 1, 4, 5, 0, tzinfo=timezone.utc)
        ids = []
        hours = []
        for cron in SCHEDULE_CRON_TO_WINDOW_HOUR:
            identity = self.identity(cron, created=created, started=started)
            ids.append(identity["window_id"])
            hours.append(identity["window_hour_et"])
            self.assertEqual(identity["scheduled_cron"], cron)
            self.assertEqual(identity["window_hour_et"], window_hour_for_cron(cron))
        self.assertEqual(len(set(ids)), 8, "every registered cron needs its own window id")
        self.assertEqual(sorted(set(hours)), [0, 6, 12, 18],
                         "the four local slots must stay distinguishable")

    def test_each_local_slot_is_registered_for_both_utc_offsets(self):
        # The same local slot fires at a different UTC minute in summer, so
        # registering only the standard-time crons would leave the
        # daylight-saving half of the year unprobeable.
        by_hour = {}
        for cron, hour in SCHEDULE_CRON_TO_WINDOW_HOUR.items():
            by_hour.setdefault(hour, []).append(cron)
        self.assertEqual(sorted(by_hour), [0, 6, 12, 18])
        for hour, crons in by_hour.items():
            self.assertEqual(len(crons), 2, f"slot {hour} needs both offsets")
            self.assertIn(f"0 {5 + hour} * * 1-5", crons)
            self.assertIn(f"0 {4 + hour} * * 1-5", crons)

    def test_a_late_runner_keeps_the_original_slot(self):
        created = datetime(2027, 1, 4, 5, 0, tzinfo=timezone.utc)
        started = datetime(2027, 1, 4, 5, 45, tzinfo=timezone.utc)
        identity = self.identity("0 5 * * 1-5", created=created, started=started)
        self.assertEqual(identity["window_hour_et"], 0)
        # 00:00 New York in January is 05:00 UTC.
        self.assertEqual(identity["scheduled_at"], "2027-01-04T05:00:00+00:00")
        self.assertEqual(identity["start_delay_seconds"], 45 * 60)
        decision = evaluate_window(
            identity, now=started, event_name="schedule"
        )
        self.assertEqual(decision["status"], "run_probe")
        self.assertTrue(decision["run_probe"])

    def test_a_run_that_starts_after_the_window_is_missed_not_moved(self):
        created = datetime(2027, 1, 4, 5, 0, tzinfo=timezone.utc)
        # The window is 21200 seconds long and closes at 10:53 UTC. A runner
        # that only starts at 11:30 must not probe the current hour.
        started = datetime(2027, 1, 4, 11, 30, tzinfo=timezone.utc)
        identity = self.identity("0 5 * * 1-5", created=created, started=started)
        decision = evaluate_window(
            identity, now=started, event_name="schedule"
        )
        self.assertEqual(decision["status"], "missed_window")
        self.assertFalse(decision["run_probe"])
        # The recorded slot is still the original one.
        self.assertEqual(decision["window_hour_et"], 0)
        self.assertEqual(decision["scheduled_at"], "2027-01-04T05:00:00+00:00")

    def test_start_delay_beyond_the_limit_is_missed(self):
        created = datetime(2027, 1, 4, 5, 0, tzinfo=timezone.utc)
        started = datetime(2027, 1, 4, 5, 0, tzinfo=timezone.utc) + timedelta(
            seconds=MAX_START_DELAY_SECONDS + 1
        )
        identity = self.identity("0 5 * * 1-5", created=created, started=started)
        decision = evaluate_window(identity, now=started, event_name="schedule")
        self.assertEqual(decision["status"], "missed_window")
        self.assertFalse(decision["run_probe"])

    def test_an_early_runner_before_the_tolerance_is_rejected(self):
        created = datetime(2027, 1, 4, 5, 0, tzinfo=timezone.utc)
        started = datetime(2027, 1, 4, 5, 0, tzinfo=timezone.utc) - timedelta(
            seconds=EARLY_START_TOLERANCE_SECONDS + 60
        )
        identity = self.identity("0 5 * * 1-5", created=created, started=started)
        decision = evaluate_window(identity, now=started, event_name="schedule")
        self.assertEqual(decision["status"], "not_yet_open")
        self.assertFalse(decision["run_probe"])

    def test_unknown_trigger_fails_closed(self):
        created = datetime(2027, 1, 4, 5, 0, tzinfo=timezone.utc)
        started = datetime(2027, 1, 4, 5, 10, tzinfo=timezone.utc)
        identity = self.identity("0 5 * * 1-5", created=created, started=started)
        decision = evaluate_window(identity, now=started, event_name="push")
        self.assertEqual(decision["status"], "unsupported_trigger")
        self.assertFalse(decision["run_probe"])

    def test_dst_pairing_is_resolved_by_the_timezone_database(self):
        # In July the same local hour is one hour earlier in UTC, so the
        # registered slot must follow. The registered release date is in
        # January, so this check uses a summer date to prove the gate does
        # not hard-code a fixed UTC offset.
        summer = build_window_identity(
            schedule_cron="0 11 * * 1-5",
            release_date="2027-07-05",
            run_created_at=datetime(2027, 7, 5, 11, 0, tzinfo=timezone.utc),
            runner_started_at=datetime(2027, 7, 5, 11, 5, tzinfo=timezone.utc),
            duration_seconds=21200,
        )
        # 06:00 New York in July is 10:00 UTC (EDT, UTC-4).
        self.assertEqual(summer["scheduled_at"], "2027-07-05T10:00:00+00:00")
        self.assertEqual(summer["window_hour_et"], 6)

    def test_window_end_follows_the_requested_duration(self):
        created = datetime(2027, 1, 4, 5, 0, tzinfo=timezone.utc)
        started = datetime(2027, 1, 4, 5, 0, tzinfo=timezone.utc)
        identity = self.identity(
            "0 5 * * 1-5", created=created, started=started, duration=21200
        )
        self.assertEqual(
            identity["window_end"],
            (datetime(2027, 1, 4, 5, 0, tzinfo=timezone.utc)
             + timedelta(seconds=21200)).isoformat(),
        )


if __name__ == "__main__":
    unittest.main()
