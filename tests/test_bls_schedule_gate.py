import unittest
from datetime import datetime, timezone

from whse.bls_schedule_gate import due_events


class BLSScheduleGateTests(unittest.TestCase):
    def event(self, scheduled_at, source_id="bls_cpi"):
        return {"source_id": source_id, "scheduled_at": scheduled_at}

    def check(self, scheduled_at, now, event_name="schedule", **kwargs):
        events = [self.event(scheduled_at, **kwargs)]
        return due_events(
            events,
            now=datetime.fromisoformat(now),
            event_name=event_name,
        )

    def test_winter_correct_cron_is_allowed(self):
        self.assertEqual(
            len(self.check("2027-01-08T08:30:00-05:00", "2027-01-08T13:15:00+00:00")),
            1,
        )

    def test_winter_other_cron_is_rejected(self):
        self.assertEqual(
            self.check("2027-01-08T08:30:00-05:00", "2027-01-08T12:15:00+00:00"),
            [],
        )

    def test_summer_correct_cron_is_allowed(self):
        self.assertEqual(
            len(self.check("2027-04-02T08:30:00-04:00", "2027-04-02T12:15:00+00:00")),
            1,
        )

    def test_summer_other_cron_is_rejected(self):
        self.assertEqual(
            self.check("2027-04-02T08:30:00-04:00", "2027-04-02T13:15:00+00:00"),
            [],
        )

    def test_scheduled_gate_allows_end_of_registered_local_hour(self):
        self.assertEqual(
            len(self.check("2027-01-08T08:30:00-05:00", "2027-01-08T13:59:59+00:00")),
            1,
        )

    def test_scheduled_gate_rejects_next_local_hour(self):
        self.assertEqual(
            self.check("2027-01-08T08:30:00-05:00", "2027-01-08T14:00:00+00:00"),
            [],
        )

    def test_manual_window_end_is_inclusive(self):
        self.assertEqual(
            len(self.check(
                "2027-01-08T08:30:00-05:00",
                "2027-01-08T14:30:00+00:00",
                "workflow_dispatch",
            )),
            1,
        )

    def test_manual_window_after_end_is_rejected(self):
        self.assertEqual(
            self.check(
                "2027-01-08T08:30:00-05:00",
                "2027-01-08T14:30:01+00:00",
                "workflow_dispatch",
            ),
            [],
        )

    def test_manual_dispatch_inside_window_is_allowed(self):
        self.assertEqual(
            len(self.check(
                "2027-01-08T08:30:00-05:00",
                "2027-01-08T13:20:00+00:00",
                "workflow_dispatch",
            )),
            1,
        )

    def test_manual_dispatch_before_window_is_rejected(self):
        self.assertEqual(
            self.check(
                "2027-01-08T08:30:00-05:00",
                "2027-01-08T13:19:59+00:00",
                "workflow_dispatch",
            ),
            [],
        )

    def test_wrong_local_date_is_rejected(self):
        self.assertEqual(
            self.check("2027-01-08T08:30:00-05:00", "2027-01-09T13:15:00+00:00"),
            [],
        )

    def test_unregistered_source_is_ignored(self):
        self.assertEqual(
            self.check(
                "2027-01-08T08:30:00-05:00",
                "2027-01-08T13:15:00+00:00",
                source_id="bls_master_calendar",
            ),
            [],
        )

    def test_unknown_trigger_fails_closed(self):
        self.assertEqual(
            self.check(
                "2027-01-08T08:30:00-05:00",
                "2027-01-08T13:15:00+00:00",
                "push",
            ),
            [],
        )

    def test_naive_now_is_rejected(self):
        with self.assertRaises(ValueError):
            due_events(
                [self.event("2027-01-08T08:30:00-05:00")],
                now=datetime(2027, 1, 8, 13, 15),
                event_name="schedule",
            )

    def test_naive_scheduled_time_is_rejected(self):
        with self.assertRaises(ValueError):
            due_events(
                [self.event("2027-01-08T08:30:00")],
                now=datetime(2027, 1, 8, 13, 15, tzinfo=timezone.utc),
                event_name="schedule",
            )


if __name__ == "__main__":
    unittest.main()
