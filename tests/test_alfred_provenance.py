import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from whse.alfred_provenance import (reindex_legacy_alfred_archive, verify_alfred_row_provenance, verify_row_snapshot_identity)


class AlfredProvenanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.archive = self.root / "data/raw/alfred/run-1"
        self.archive.mkdir(parents=True)
        self.row = {
            "series_id": "CPIAUCSL",
            "period": "2026-11",
            "value": 337.196,
            "availability_date": "2026-12-10",
        }
        self.snapshot_path = self.archive / "CPIAUCSL.json"
        snapshot = {
            "source": "FRED_ALFRED",
            "series_id": "CPIAUCSL",
            "retrieved_at_utc": "2026-12-15T00:00:00+00:00",
            "output_type": 3,
            "realtime_start": "2026-12-07",
            "realtime_end": "9999-12-31",
            "rows": [{
                **self.row,
                "observation_date": "2026-11-01",
                "vintage_start": "2026-12-10",
                "vintage_end": "2026-12-10",
            }],
        }
        self.snapshot_body = (json.dumps(snapshot, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8")
        self.snapshot_path.write_bytes(self.snapshot_body)
        self.snapshot_sha = hashlib.sha256(self.snapshot_body).hexdigest()
        self.manifest_path = self.archive / "CPIAUCSL.manifest.json"
        manifest = {
            "source": "FRED/ALFRED",
            "series_id": "CPIAUCSL",
            "retrieved_at_utc": "2026-12-15T00:00:00+00:00",
            "output_type": 3,
            "realtime_start": "2026-12-07",
            "realtime_end": "9999-12-31",
            "snapshot_path": self.snapshot_path.relative_to(self.root).as_posix(),
            "snapshot_sha256": self.snapshot_sha,
            "snapshot_bytes": len(self.snapshot_body),
        }
        self.manifest_body = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode("utf-8")
        self.manifest_path.write_bytes(self.manifest_body)
        self.manifest_sha = hashlib.sha256(self.manifest_body).hexdigest()
        self.index_path = self.archive / "index.json"
        self._write_index()

    def _write_index(self, manifest_sha=None):
        index = {
            "index_version": "1.1",
            "source": "FRED/ALFRED",
            "run_id": "test-run",
            "retrieved_at_utc": "2026-12-15T00:00:00+00:00",
            "output_type": 3,
            "realtime_start": "2026-12-07",
            "realtime_end": "9999-12-31",
            "series_count": 1,
            "series": [{
                "series_id": "CPIAUCSL",
                "rows": 1,
                "sha256": self.snapshot_sha,
                "snapshot": self.snapshot_path.relative_to(self.root).as_posix(),
                "manifest": self.manifest_path.relative_to(self.root).as_posix(),
                "manifest_sha256": manifest_sha if manifest_sha is not None else self.manifest_sha,
            }],
        }
        self.index_path.write_text(json.dumps(index, sort_keys=True, indent=2) + "\n", encoding="utf-8")

    def _write_legacy_archive(self):
        archive = self.root / "data/raw/legacy/run-1"
        archive.mkdir(parents=True)
        retrieved = "2026-12-15T00:00:00+00:00"
        snapshot = {
            "source": "FRED_ALFRED",
            "series_id": "CPIAUCSL",
            "retrieved_at_utc": retrieved,
            "output_type": 2,
            "rows": [{
                **self.row,
                "observation_date": "2026-11-01",
                "vintage_start": "2026-12-10",
                "vintage_end": "2026-12-10",
            }],
        }
        snapshot_body = (json.dumps(snapshot, sort_keys=True, indent=2) + "\n").encode()
        snapshot_path = archive / "CPIAUCSL.json"
        snapshot_path.write_bytes(snapshot_body)
        snapshot_sha = hashlib.sha256(snapshot_body).hexdigest()
        manifest = {
            "manifest_version": "1.0",
            "source": "FRED/ALFRED",
            "series_id": "CPIAUCSL",
            "retrieved_at_utc": retrieved,
            "output_type": 2,
            "snapshot_path": snapshot_path.relative_to(self.root).as_posix(),
            "snapshot_sha256": snapshot_sha,
            "snapshot_bytes": len(snapshot_body),
        }
        manifest_path = archive / "CPIAUCSL.manifest.json"
        manifest_path.write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        index = {
            "index_version": "1.0",
            "source": "FRED/ALFRED",
            "run_id": "legacy-run",
            "retrieved_at_utc": retrieved,
            "series_count": 1,
            "series": [{
                "series_id": "CPIAUCSL",
                "rows": 1,
                "sha256": snapshot_sha,
                "manifest": manifest_path.relative_to(self.root).as_posix(),
            }],
        }
        index_path = archive / "index.json"
        index_path.write_text(json.dumps(index, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        return index_path, manifest_path, snapshot_path, snapshot_sha

    def test_reindexes_legacy_archive_without_copying_or_mutating_raw_snapshot(self):
        source_index, _, snapshot_path, original_snapshot_sha = self._write_legacy_archive()
        report = reindex_legacy_alfred_archive(
            source_index,
            root=self.root,
            output_root="data/derived/alfred_provenance_indexes",
            run_id="migration-test",
            reindexed_at_utc="2026-12-16T14:00:00+00:00",
        )
        identity = verify_alfred_row_provenance(
            self.row, root=self.root, index_path=report["index_path"]
        )
        self.assertEqual(identity["alfred_snapshot_sha256"], original_snapshot_sha)
        verify_row_snapshot_identity({**self.row, **identity}, root=self.root)
        self.assertEqual(hashlib.sha256(snapshot_path.read_bytes()).hexdigest(), original_snapshot_sha)
        self.assertTrue(report["snapshot_bytes_reused"])
        self.assertFalse(report["raw_snapshots_modified"])

    def test_reindexed_chain_rejects_tampered_origin_manifest(self):
        source_index, origin_manifest, _, _ = self._write_legacy_archive()
        report = reindex_legacy_alfred_archive(
            source_index, root=self.root, output_root="data/derived/indexes",
            run_id="migration-test", reindexed_at_utc="2026-12-16T14:00:00+00:00",
        )
        origin_manifest.write_text(origin_manifest.read_text(encoding="utf-8") + " ", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "origin ALFRED manifest SHA-256 mismatch"):
            verify_alfred_row_provenance(self.row, root=self.root, index_path=report["index_path"])

    def test_reindexed_chain_rejects_tampered_origin_index(self):
        source_index, _, _, _ = self._write_legacy_archive()
        report = reindex_legacy_alfred_archive(
            source_index, root=self.root, output_root="data/derived/indexes",
            run_id="migration-test", reindexed_at_utc="2026-12-16T14:00:00+00:00",
        )
        source_index.write_text(source_index.read_text(encoding="utf-8") + " ", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "origin ALFRED index SHA-256 mismatch"):
            verify_alfred_row_provenance(self.row, root=self.root, index_path=report["index_path"])

    def test_reindex_rejects_non_legacy_index(self):
        with self.assertRaisesRegex(ValueError, "only a legacy"):
            reindex_legacy_alfred_archive(
                self.index_path, root=self.root, output_root="data/derived/indexes",
                run_id="migration-test", reindexed_at_utc="2026-12-16T14:00:00+00:00",
            )

    def test_verifies_complete_index_manifest_snapshot_row_chain(self):
        identity = verify_alfred_row_provenance(
            self.row, root=self.root, index_path=self.index_path
        )
        self.assertEqual(identity["alfred_snapshot_sha256"], self.snapshot_sha)
        self.assertEqual(identity["alfred_series_manifest_sha256"], self.manifest_sha)
        self.assertEqual(identity["alfred_snapshot_run_id"], "test-run")
        enriched = {**self.row, **identity}
        verify_row_snapshot_identity(enriched, root=self.root)

    def test_rejects_row_not_present_in_snapshot(self):
        with self.assertRaisesRegex(ValueError, "does not uniquely match"):
            verify_alfred_row_provenance(
                {**self.row, "value": 337.197},
                root=self.root,
                index_path=self.index_path,
            )

    def test_rejects_manifest_tampering(self):
        self.manifest_path.write_bytes(self.manifest_body + b" ")
        with self.assertRaisesRegex(ValueError, "manifest SHA-256 mismatch"):
            verify_alfred_row_provenance(
                self.row, root=self.root, index_path=self.index_path
            )

    def test_rejects_snapshot_tampering(self):
        self.snapshot_path.write_bytes(self.snapshot_body + b" ")
        with self.assertRaisesRegex(ValueError, "snapshot SHA-256 mismatch"):
            verify_alfred_row_provenance(
                self.row, root=self.root, index_path=self.index_path
            )

    def test_rejects_legacy_index_without_manifest_digest(self):
        self._write_index(manifest_sha="")
        with self.assertRaisesRegex(ValueError, "missing a valid series manifest SHA-256"):
            verify_alfred_row_provenance(
                self.row, root=self.root, index_path=self.index_path
            )

    def test_rejects_symlinked_snapshot(self):
        link = self.archive / "linked.json"
        link.symlink_to(self.snapshot_path)
        manifest = json.loads(self.manifest_body)
        manifest["snapshot_path"] = link.relative_to(self.root).as_posix()
        body = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode("utf-8")
        self.manifest_path.write_bytes(body)
        self.manifest_sha = hashlib.sha256(body).hexdigest()
        self._write_index()
        index = json.loads(self.index_path.read_text(encoding="utf-8"))
        index["series"][0]["snapshot"] = link.relative_to(self.root).as_posix()
        self.index_path.write_text(json.dumps(index, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "symlinks are not permitted"):
            verify_alfred_row_provenance(
                self.row, root=self.root, index_path=self.index_path
            )

    def test_rejects_index_manifest_snapshot_path_disagreement(self):
        manifest = json.loads(self.manifest_body)
        manifest["snapshot_path"] = "data/raw/elsewhere.json"
        body = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode("utf-8")
        self.manifest_path.write_bytes(body)
        self.manifest_sha = hashlib.sha256(body).hexdigest()
        self._write_index()
        with self.assertRaisesRegex(ValueError, "identity mismatch"):
            verify_alfred_row_provenance(
                self.row, root=self.root, index_path=self.index_path
            )


if __name__ == "__main__":
    unittest.main()
