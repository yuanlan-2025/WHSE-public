import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from whse.cli import main


class CalendarPitCliTests(unittest.TestCase):
    def test_calendar_pit_audit_excludes_events_not_yet_archived_at_cutoff(self):
        event = {
            "source_id": "bls_master_calendar",
            "event_title": "Consumer Price Index",
            "source_sha256": "a" * 64,
            "snapshot_observed_at": "2026-12-15T10:00:00+00:00",
            "first_observed_by_whse_at": "2026-12-10T14:00:00+00:00",
            "scheduled_at": "2027-01-13T08:30:00-05:00",
        }
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "events.jsonl"
            output = root / "audit.json"
            source.write_text(json.dumps(event) + "\n", encoding="utf-8")
            stdout = io.StringIO()
            with patch("sys.argv", [
                "whse", "calendar-pit-audit", str(source),
                "--cutoff", "2026-12-10T13:59:59+00:00",
                "--out", str(output),
            ]), contextlib.redirect_stdout(stdout):
                main()
            report = json.loads(stdout.getvalue())
            self.assertEqual(report["audit"]["input_events"], 1)
            self.assertEqual(report["audit"]["visible_events"], 0)
            self.assertEqual(
                report["audit"]["excluded_by_reason"],
                {"calendar_event_first_observed_after_cutoff": 1},
            )
            self.assertEqual(json.loads(output.read_text(encoding="utf-8")), report)

    def test_calendar_pit_audit_includes_event_at_first_observation_boundary(self):
        event = {
            "source_id": "bls_master_calendar",
            "event_title": "Consumer Price Index",
            "source_sha256": "b" * 64,
            "snapshot_observed_at": "2026-12-15T10:00:00+00:00",
            "first_observed_by_whse_at": "2026-12-10T14:00:00+00:00",
        }
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "events.jsonl"
            source.write_text(json.dumps(event) + "\n", encoding="utf-8")
            stdout = io.StringIO()
            with patch("sys.argv", [
                "whse", "calendar-pit-audit", str(source),
                "--cutoff", "2026-12-10T14:00:00+00:00",
            ]), contextlib.redirect_stdout(stdout):
                main()
            report = json.loads(stdout.getvalue())
            self.assertEqual(report["audit"]["visible_events"], 1)


if __name__ == "__main__":
    unittest.main()
