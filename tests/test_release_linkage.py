import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from whse.release_linkage import link_bls_events, load_alfred_vintages


class ReleaseLinkageTests(unittest.TestCase):
    def test_explicit_reference_month_linkage_and_pit_exclusion(self):
        vintages = {
            ("CPIAUCSL", "2026-11"): {
                "2026-12-10": 326.1,
                "2026-12-11": 326.2,
            }
        }
        events = [{
            "source_id": "bls_cpi_rss",
            "event_id": "cpi-nov-2026",
            "event_title": "Consumer Price Index: November 2026",
            "reference_period": "November 2026",
            "series_ids": ["CPIAUCSL"],
            "feed_published_at": "2026-12-10T08:30:00-05:00",
            "first_observed_by_whse_at": "2026-12-10T13:00:00+00:00",
        }]
        row = link_bls_events(events, vintages)[0]
        self.assertEqual(row["observation_period"], "2026-11")
        self.assertEqual(row["alfred_first_vintage_date"], "2026-12-10")
        self.assertEqual(row["feed_date_vs_alfred_vintage_date"], "same_calendar_date")
        self.assertTrue(row["feed_date_matches_first_alfred_vintage"])
        self.assertFalse(row["strict_pit_eligible"])
        self.assertIsNone(row["published_at"])
        self.assertIsNone(row["actual_available_at"])

    def test_unparseable_reference_month_is_not_guessed(self):
        row = link_bls_events([{
            "source_id": "bls_cpi_rss", "event_id": "x",
            "reference_period": None, "series_ids": ["CPIAUCSL"],
        }], {})[0]
        self.assertIsNone(row["observation_period"])
        self.assertEqual(row["alfred_vintage_count"], 0)
        self.assertEqual(row["feed_date_vs_alfred_vintage_date"], "not_comparable")

    def _write_snapshot(self, root, stamp, value, series_id="CPIAUCSL"):
        run = root / stamp / "run"
        run.mkdir(parents=True)
        raw_rel = Path("data/raw/fred_alfred") / stamp / "run" / f"{series_id}.json"
        manifest_rel = Path("data/raw/fred_alfred") / stamp / "run" / f"{series_id}.manifest.json"
        snapshot = {"rows": [{
            "series_id": series_id, "period": "2026-11",
            "availability_date": "2026-12-10", "value": value,
        }]}
        body = (json.dumps(snapshot, sort_keys=True) + "\n").encode()
        (run / f"{series_id}.json").write_bytes(body)
        digest = hashlib.sha256(body).hexdigest()
        manifest = {
            "series_id": series_id, "snapshot_path": raw_rel.as_posix(),
            "snapshot_sha256": digest,
        }
        (run / f"{series_id}.manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        index = {
            "output_type": 2, "retrieved_at_utc": "2026-12-15T00:00:00+00:00",
            "series": [{
                "series_id": series_id, "manifest": manifest_rel.as_posix(),
                "sha256": digest, "rows": 1,
            }],
        }
        (run / "index.json").write_text(json.dumps(index), encoding="utf-8")

    def test_loads_only_sha_verified_archives(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            root = repo / "data" / "raw" / "fred_alfred"
            root.mkdir(parents=True)
            self._write_snapshot(root, "20261215T000000Z", 326.1)
            vintages, snapshots = load_alfred_vintages(root)
            self.assertEqual(vintages[("CPIAUCSL", "2026-11")]["2026-12-10"], 326.1)
            self.assertEqual(len(snapshots), 1)

    def _write_snapshot_v11(self, root, stamp="20261216T000000Z", value=326.1):
        run = root / stamp / "run"
        run.mkdir(parents=True)
        raw_rel = Path("data/raw/fred_alfred") / stamp / "run" / "CPIAUCSL.json"
        manifest_rel = Path("data/raw/fred_alfred") / stamp / "run" / "CPIAUCSL.manifest.json"
        retrieved = "2026-12-16T00:00:00+00:00"
        snapshot = {
            "source": "FRED_ALFRED", "series_id": "CPIAUCSL",
            "output_type": 2, "realtime_start": "2000-01-01",
            "realtime_end": "9999-12-31", "retrieved_at_utc": retrieved,
            "rows": [{"series_id": "CPIAUCSL", "period": "2026-11",
                      "availability_date": "2026-12-10", "value": value}],
        }
        body = (json.dumps(snapshot, sort_keys=True) + "\n").encode()
        raw_path = run / "CPIAUCSL.json"
        raw_path.write_bytes(body)
        digest = hashlib.sha256(body).hexdigest()
        manifest = {
            "source": "FRED/ALFRED", "series_id": "CPIAUCSL",
            "output_type": 2, "realtime_start": "2000-01-01",
            "realtime_end": "9999-12-31", "retrieved_at_utc": retrieved,
            "snapshot_path": raw_rel.as_posix(), "snapshot_sha256": digest,
            "snapshot_bytes": len(body),
        }
        manifest_body = (json.dumps(manifest, sort_keys=True) + "\n").encode()
        (run / "CPIAUCSL.manifest.json").write_bytes(manifest_body)
        index = {
            "index_version": "1.1", "source": "FRED/ALFRED",
            "run_id": "test-run", "output_type": 2,
            "realtime_start": "2000-01-01", "realtime_end": "9999-12-31",
            "retrieved_at_utc": retrieved, "series_count": 1,
            "series": [{
                "series_id": "CPIAUCSL", "snapshot": raw_rel.as_posix(),
                "manifest": manifest_rel.as_posix(),
                "sha256": digest,
                "manifest_sha256": hashlib.sha256(manifest_body).hexdigest(),
                "rows": 1,
            }],
        }
        (run / "index.json").write_text(json.dumps(index), encoding="utf-8")
        return run

    def test_v11_index_manifest_snapshot_chain_is_verified(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data" / "raw" / "fred_alfred"
            root.mkdir(parents=True)
            self._write_snapshot_v11(root)
            vintages, snapshots = load_alfred_vintages(root)
            self.assertEqual(vintages[("CPIAUCSL", "2026-11")]["2026-12-10"], 326.1)
            self.assertEqual(snapshots[0]["index_version"], "1.1")
            self.assertEqual(len(snapshots[0]["manifest_sha256"]), 64)
            self.assertEqual(snapshots[0]["rows"], 1)

    def test_v11_manifest_tampering_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data" / "raw" / "fred_alfred"
            root.mkdir(parents=True)
            run = self._write_snapshot_v11(root)
            manifest = run / "CPIAUCSL.manifest.json"
            manifest.write_text(manifest.read_text(encoding="utf-8") + " ", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "manifest SHA-256 mismatch"):
                load_alfred_vintages(root)

    def test_v11_snapshot_symlink_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "data" / "raw" / "fred_alfred"
            root.mkdir(parents=True)
            run = self._write_snapshot_v11(root)
            raw = run / "CPIAUCSL.json"
            target = run / "target.json"
            raw.rename(target)
            raw.symlink_to(target)
            with self.assertRaisesRegex(ValueError, "symlink path is not permitted"):
                load_alfred_vintages(root)

    def test_conflicting_values_for_same_vintage_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            root = repo / "data" / "raw" / "fred_alfred"
            root.mkdir(parents=True)
            self._write_snapshot(root, "20261215T000000Z", 326.1)
            self._write_snapshot(root, "20261216T000000Z", 326.2)
            with self.assertRaisesRegex(ValueError, "conflicting ALFRED values"):
                load_alfred_vintages(root)

    def test_tampered_snapshot_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp)
            root = repo / "data" / "raw" / "fred_alfred"
            root.mkdir(parents=True)
            self._write_snapshot(root, "20261215T000000Z", 326.1)
            raw = next(root.rglob("CPIAUCSL.json"))
            raw.write_text("tampered", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "SHA-256 mismatch"):
                load_alfred_vintages(root)


if __name__ == "__main__":
    unittest.main()
