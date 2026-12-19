import hashlib
import json
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from whse.pit import (
    assess_pit_eligibility,
    assess_calendar_event_knowability,
    visible_calendar_events,
    attach_probe_evidence,
    attach_probe_evidence_to_rows,
    latest_outcome,
    visible_rows,
)


def write_alfred_fixture(root, row):
    archive = root / "data/raw/test/alfred"
    archive.mkdir(parents=True, exist_ok=True)
    snapshot_path = archive / "CPIAUCSL.json"
    snapshot = {
        "source": "FRED_ALFRED",
        "series_id": row["series_id"],
        "retrieved_at_utc": "2026-12-15T00:00:00+00:00",
        "output_type": 3,
        "realtime_start": "2026-12-07",
        "realtime_end": "9999-12-31",
        "rows": [{
            "series_id": row["series_id"],
            "period": row["period"],
            "value": row["value"],
            "availability_date": row["availability_date"],
            "vintage_start": row["availability_date"],
        }],
    }
    snapshot_body = (json.dumps(snapshot, sort_keys=True, indent=2) + "\n").encode("utf-8")
    snapshot_path.write_bytes(snapshot_body)
    snapshot_digest = hashlib.sha256(snapshot_body).hexdigest()
    manifest_path = archive / "CPIAUCSL.manifest.json"
    manifest = {
        "source": "FRED/ALFRED",
        "series_id": row["series_id"],
        "retrieved_at_utc": "2026-12-15T00:00:00+00:00",
        "output_type": 3,
        "realtime_start": "2026-12-07",
        "realtime_end": "9999-12-31",
        "snapshot_path": snapshot_path.relative_to(root).as_posix(),
        "snapshot_sha256": snapshot_digest,
        "snapshot_bytes": len(snapshot_body),
    }
    manifest_body = (json.dumps(manifest, sort_keys=True, indent=2) + "\n").encode("utf-8")
    manifest_path.write_bytes(manifest_body)
    manifest_digest = hashlib.sha256(manifest_body).hexdigest()
    index_path = archive / "index.json"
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
            "series_id": row["series_id"],
            "rows": 1,
            "sha256": snapshot_digest,
            "snapshot": snapshot_path.relative_to(root).as_posix(),
            "manifest": manifest_path.relative_to(root).as_posix(),
            "manifest_sha256": manifest_digest,
        }],
    }
    index_path.write_text(json.dumps(index, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return index_path


def eligible_row(**updates):
    row = {
        "series_id": "CPIAUCSL",
        "period": "2026-11",
        "value": 326.1,
        "published_at": "2026-12-10T13:30:00+00:00",
        "published_at_source": "official_bls_release_embargo_notice",
        "vintage_quality": "availability_date_only",
        "availability_date": "2026-12-10",
        "availability_evidence_realtime_start": "2026-12-10",
        "availability_evidence_type": "direct_fred_series_observation_endpoint_probe",
        "availability_evidence_series_id": "CPIAUCSL",
        "availability_evidence_period": "2026-11",
        "availability_evidence_value": "326.1",
        "availability_evidence_response_sha256": "a" * 64,
        "availability_evidence_body_path": "data/raw/test/response.json",
        "availability_evidence_verified": True,
        "actual_available_interval_lower_bound_exclusive": "2026-12-10T13:30:02+00:00",
        "actual_available_interval_upper_bound_inclusive": "2026-12-10T13:30:32+00:00",
    }
    row.update(updates)
    return row


class PitTests(unittest.TestCase):
    def test_calendar_event_is_knowable_only_after_first_verified_whse_observation(self):
        event = {
            "source_id": "bls_master_calendar",
            "event_title": "Consumer Price Index",
            "event_id": "cpi-2027-01",
            "source_sha256": "b" * 64,
            "snapshot_observed_at": "2026-12-15T10:00:00+00:00",
            "first_observed_by_whse_at": "2026-12-10T14:00:00+00:00",
            "scheduled_at": "2027-01-13T08:30:00-05:00",
        }
        before = assess_calendar_event_knowability(event, "2026-12-10T13:59:59+00:00")
        at = assess_calendar_event_knowability(event, "2026-12-10T14:00:00+00:00")
        self.assertFalse(before["eligible"])
        self.assertEqual(before["reason"], "calendar_event_first_observed_after_cutoff")
        self.assertTrue(at["eligible"])

    def test_visible_calendar_events_filters_by_first_whse_observation(self):
        events = [
            {
                "source_id": "bls_master_calendar", "event_title": "CPI",
                "source_sha256": "a" * 64, "first_observed_by_whse_at": "2026-12-10T14:00:00+00:00",
                "snapshot_observed_at": "2026-12-15T09:00:00+00:00",
            },
            {
                "source_id": "fed_fomc_archive", "event_title": "FOMC statement",
                "source_sha256": "b" * 64, "first_observed_by_whse_at": "2026-12-11T14:00:00+00:00",
                "snapshot_observed_at": "2026-12-15T09:00:00+00:00",
            },
            {
                "source_id": "bea_schedule", "event_title": "GDP release",
                "source_sha256": "c" * 64, "snapshot_observed_at": "2026-12-15T09:00:00+00:00",
            },
        ]
        visible, report = visible_calendar_events(events, "2026-12-10T14:00:00+00:00")
        self.assertEqual([event["event_title"] for event in visible], ["CPI"])
        self.assertEqual(report["input_events"], 3)
        self.assertEqual(report["visible_events"], 1)
        self.assertEqual(report["excluded_events"], 2)
        self.assertEqual(report["excluded_by_reason"]["calendar_event_first_observed_after_cutoff"], 1)
        self.assertEqual(report["excluded_by_reason"]["calendar_event_first_observation_missing"], 1)

    def test_calendar_event_without_first_seen_timestamp_is_never_retroactively_eligible(self):
        event = {
            "source_id": "fed_fomc_archive",
            "event_title": "Federal Reserve issues FOMC statement",
            "source_sha256": "c" * 64,
            "event_date": "2026-12-09",
            "snapshot_observed_at": "2026-12-15T10:00:00+00:00",
        }
        result = assess_calendar_event_knowability(event, "2026-12-10T00:00:00+00:00")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reason"], "calendar_event_first_observation_missing")

    def test_calendar_event_first_observation_cannot_follow_its_containing_snapshot(self):
        event = {
            "source_id": "fed_fomc_archive",
            "event_title": "FOMC statement",
            "source_sha256": "e" * 64,
            "snapshot_observed_at": "2026-12-10T13:00:00+00:00",
            "first_observed_by_whse_at": "2026-12-10T14:00:00+00:00",
        }
        result = assess_calendar_event_knowability(event, "2026-12-11T00:00:00+00:00")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reason"], "first_observation_after_containing_snapshot")

    def test_calendar_event_requires_verified_source_digest_and_timezone(self):
        event = {
            "source_id": "fed_fomc_archive",
            "event_title": "FOMC minutes",
            "source_sha256": "invalid",
            "first_observed_by_whse_at": "2026-12-10T14:00:00+00:00",
        }
        result = assess_calendar_event_knowability(event, "2026-12-11T00:00:00+00:00")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reason"], "calendar_source_sha256_missing_or_invalid")
        event["source_sha256"] = "d" * 64
        event["first_observed_by_whse_at"] = "2026-12-10T14:00:00"
        result = assess_calendar_event_knowability(event, "2026-12-11T00:00:00+00:00")
        self.assertFalse(result["eligible"])
        self.assertIn("timezone-aware", result["reason"])

    def test_metadata_only_endpoint_row_is_not_strictly_eligible_without_evidence_root(self):
        result = assess_pit_eligibility(eligible_row(), "2026-12-10T13:31:00+00:00")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reason"], "evidence_root_required_for_strict_pit")


    def test_interval_lower_bound_cannot_precede_official_publication(self):
        row = eligible_row(
            actual_available_interval_lower_bound_exclusive="2026-12-10T13:29:59+00:00",
            actual_available_interval_upper_bound_inclusive="2026-12-10T13:30:32+00:00",
        )
        result = assess_pit_eligibility(row, "2026-12-10T13:31:00+00:00")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reason"], "availability_interval_precedes_official_publication")

    def test_positive_endpoint_upper_bound_without_archived_chain_is_not_strictly_eligible(self):
        row = eligible_row(actual_available_interval_lower_bound_exclusive=None)
        result = assess_pit_eligibility(row, "2026-12-10T13:31:00+00:00")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reason"], "evidence_root_required_for_strict_pit")

    def test_cutoff_inside_or_before_observation_interval_is_excluded(self):
        result = assess_pit_eligibility(eligible_row(), "2026-12-10T13:30:10+00:00")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reason"], "endpoint_observation_not_verified_by_cutoff")


    def test_endpoint_observation_before_official_publication_is_excluded(self):
        row = eligible_row(
            actual_available_interval_lower_bound_exclusive="2026-12-10T13:29:50+00:00",
            actual_available_interval_upper_bound_inclusive="2026-12-10T13:29:59+00:00",
        )
        result = assess_pit_eligibility(row, "2026-12-10T13:31:00+00:00")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reason"], "availability_interval_precedes_official_publication")

    def test_future_observation_period_is_excluded_even_with_other_evidence(self):
        row = eligible_row(period="2027-01", availability_evidence_period="2027-01")
        result = assess_pit_eligibility(row, "2026-12-10T13:31:00+00:00")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reason"], "observation_period_after_cutoff")


    def test_alfred_vintage_date_must_match_attached_endpoint_evidence(self):
        row = eligible_row(availability_date="2026-12-11", availability_evidence_realtime_start="2026-12-10")
        result = assess_pit_eligibility(row, "2026-12-10T13:31:00+00:00")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reason"], "alfred_vintage_date_mismatch")


    def test_endpoint_realtime_start_without_alfred_vintage_date_is_excluded(self):
        row = eligible_row(availability_date=None, availability_evidence_realtime_start="2026-12-10")
        result = assess_pit_eligibility(row, "2026-12-10T13:31:00+00:00")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reason"], "alfred_vintage_date_mismatch")

    def test_rss_timestamp_is_not_an_authoritative_publication_timestamp(self):
        row = eligible_row(published_at_source="bls_rss_pubdate")
        result = assess_pit_eligibility(row, "2026-12-10T13:31:00+00:00")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reason"], "publication_timestamp_source_not_authoritative")

    def test_mismatched_value_or_series_cannot_borrow_probe_evidence(self):
        self.assertEqual(
            assess_pit_eligibility(eligible_row(value=326.2), "2026-12-10T13:31:00+00:00")["reason"],
            "endpoint_evidence_value_mismatch",
        )
        self.assertEqual(
            assess_pit_eligibility(eligible_row(availability_evidence_series_id="UNRATE"), "2026-12-10T13:31:00+00:00")["reason"],
            "endpoint_evidence_series_mismatch",
        )

    def test_date_only_alfred_vintage_without_probe_is_not_strict_pit(self):
        row = {
            "series_id": "CPIAUCSL", "period": "2026-11", "value": 326.1,
            "published_at": None, "vintage_quality": "availability_date_only",
        }
        result = assess_pit_eligibility(row, "2026-12-15T00:00:00+00:00")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reason"], "missing_authoritative_published_at")

    def test_attach_probe_evidence_verifies_bls_and_fred_raw_bodies(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            relative = Path("data/raw/release_availability_probes/body.json")
            body_path = root / relative
            body_path.parent.mkdir(parents=True)
            body = b'{"observations":[{"date":"2026-11-01","value":"326.1","realtime_start":"2026-12-10"}]}'
            body_path.write_bytes(body)
            digest = hashlib.sha256(body).hexdigest()
            bls_relative = Path("data/raw/release_availability_probes/bls.html")
            bls_path = root / bls_relative
            bls_body = (
                b"Transmission of material in this release is embargoed until "
                b"8:30 a.m. (ET) Thursday, December 10, 2026. "
                b"Consumer Price Index - November 2026"
            )
            bls_path.write_bytes(bls_body)
            bls_digest = hashlib.sha256(bls_body).hexdigest()
            bundle = {
                "source_id": "bls_cpi",
                "reference_period": "November 2026",
                "scheduled_at": "2026-12-10T08:30:00-05:00",
                "published_at": "2026-12-10T13:30:00+00:00",
                "published_at_source": "official_bls_release_embargo_notice",
                "published_at_validation": "explicit_official_embargo_notice",
                "bls_page_body_path": bls_relative.as_posix(),
                "bls_page_body_sha256": bls_digest,
                "direct_fred_endpoint_observations": {
                    "CPIAUCSL": {
                        "first_target_observation_value": "326.1",
                        "first_post_publication_target_observation_observed_at": "2026-12-10T13:30:32+00:00",
                        "first_post_publication_target_observation_request_started_at": "2026-12-10T13:30:30+00:00",
                        "first_post_publication_target_observation_lower_bound_exclusive": "2026-12-10T13:30:02+00:00",
                        "first_post_publication_target_observation_value": "326.1",
                        "first_post_publication_target_observation_realtime_start": "2026-12-10",
                        "first_target_observation_interval": {
                            "lower_bound_exclusive": "2026-12-10T13:30:02+00:00",
                            "upper_bound_inclusive": "2026-12-10T13:30:32+00:00",
                        },
                        "post_publication_body_sha256": digest,
                        "post_publication_body_path": relative.as_posix(),
                    }
                },
            }
            row = {"series_id": "CPIAUCSL", "period": "2026-11", "value": 326.1, "vintage_quality": "availability_date_only", "availability_date": "2026-12-10"}
            enriched = attach_probe_evidence(row, bundle, root=root)
            self.assertEqual(enriched["availability_date"], "2026-12-10")
            self.assertEqual(
                assess_pit_eligibility(enriched, "2026-12-10T13:31:00+00:00")["reason"],
                "evidence_root_required_for_strict_pit",
            )
            no_negative_bundle = {
                **bundle,
                "direct_fred_endpoint_observations": {
                    "CPIAUCSL": {
                        **bundle["direct_fred_endpoint_observations"]["CPIAUCSL"],
                        "first_post_publication_target_observation_lower_bound_exclusive": None,
                    }
                },
            }
            positive_only = attach_probe_evidence(row, no_negative_bundle, root=root)
            self.assertIsNone(positive_only["actual_available_interval_lower_bound_exclusive"])
            self.assertEqual(
                assess_pit_eligibility(positive_only, "2026-12-10T13:31:00+00:00")["reason"],
                "evidence_root_required_for_strict_pit",
            )
            with self.assertRaisesRegex(ValueError, "ALFRED vintage date"):
                attach_probe_evidence({**row, "availability_date": "2026-12-11"}, bundle, root=root)
            body_path.write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "FRED response body SHA-256 mismatch"):
                attach_probe_evidence(row, bundle, root=root)
            body_path.write_bytes(body)
            bls_path.write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "BLS release page body SHA-256 mismatch"):
                attach_probe_evidence(row, bundle, root=root)

    def test_attach_probe_evidence_prefers_timestamped_publication_notice_body(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fred_relative = Path("data/raw/test/fred.json")
            fred_path = root / fred_relative
            fred_path.parent.mkdir(parents=True)
            fred_body = b'{"observations":[{"date":"2026-11-01","value":"326.1","realtime_start":"2026-12-10"}]}'
            fred_path.write_bytes(fred_body)
            early_relative = Path("data/raw/test/first-match.html")
            early_path = root / early_relative
            early_body = b"Consumer Price Index - November 2026"
            early_path.write_bytes(early_body)
            notice_relative = Path("data/raw/test/publication-notice.html")
            notice_path = root / notice_relative
            notice_body = (
                b"Transmission of material in this release is embargoed until "
                b"8:30 a.m. (ET) Thursday, December 10, 2026. "
                b"Consumer Price Index - November 2026"
            )
            notice_path.write_bytes(notice_body)
            bundle = {
                "source_id": "bls_cpi",
                "reference_period": "November 2026",
                "scheduled_at": "2026-12-10T08:30:00-05:00",
                "published_at": "2026-12-10T13:30:00+00:00",
                "published_at_source": "official_bls_release_embargo_notice",
                "published_at_validation": "explicit_official_embargo_notice",
                "bls_page_body_path": early_relative.as_posix(),
                "bls_page_body_sha256": hashlib.sha256(early_body).hexdigest(),
                "publication_notice_body_path": notice_relative.as_posix(),
                "publication_notice_body_sha256": hashlib.sha256(notice_body).hexdigest(),
                "publication_notice_observed_at": "2026-12-10T13:30:04+00:00",
                "publication_notice_request_started_at": "2026-12-10T13:30:02+00:00",
                "publication_notice_attempt": 2,
                "direct_fred_endpoint_observations": {
                    "CPIAUCSL": {
                        "first_post_publication_target_observation_observed_at": "2026-12-10T13:30:32+00:00",
                        "first_post_publication_target_observation_request_started_at": "2026-12-10T13:30:30+00:00",
                        "first_post_publication_target_observation_lower_bound_exclusive": "2026-12-10T13:30:02+00:00",
                        "first_post_publication_target_observation_value": "326.1",
                        "first_post_publication_target_observation_realtime_start": "2026-12-10",
                        "post_publication_body_sha256": hashlib.sha256(fred_body).hexdigest(),
                        "post_publication_body_path": fred_relative.as_posix(),
                    }
                },
            }
            row = {
                "series_id": "CPIAUCSL", "period": "2026-11", "value": 326.1,
                "vintage_quality": "availability_date_only", "availability_date": "2026-12-10",
            }
            enriched = attach_probe_evidence(row, bundle, root=root)
            self.assertEqual(enriched["published_at"], "2026-12-10T13:30:00+00:00")

    def test_attach_probe_evidence_rejects_incomplete_publication_notice_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle = {
                "source_id": "bls_cpi",
                "reference_period": "November 2026",
                "scheduled_at": "2026-12-10T08:30:00-05:00",
                "published_at": "2026-12-10T13:30:00+00:00",
                "published_at_source": "official_bls_release_embargo_notice",
                "published_at_validation": "explicit_official_embargo_notice",
                "publication_notice_body_path": "notice.html",
                "publication_notice_body_sha256": "0" * 64,
            }
            with self.assertRaisesRegex(ValueError, "publication notice evidence is incomplete"):
                attach_probe_evidence(
                    {"series_id": "CPIAUCSL", "period": "2026-11"},
                    bundle,
                    root=root,
                )

    def test_strict_eligibility_reverifies_bundle_body_and_availability_bounds(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fred_relative = Path("data/raw/test/fred.json")
            fred_path = root / fred_relative
            fred_path.parent.mkdir(parents=True)
            fred_body = b'{"observations":[{"date":"2026-11-01","value":"326.1","realtime_start":"2026-12-10"}]}'
            fred_path.write_bytes(fred_body)
            bls_relative = Path("data/raw/test/bls.html")
            bls_path = root / bls_relative
            bls_body = (
                b"Transmission of material in this release is embargoed until "
                b"8:30 a.m. (ET) Thursday, December 10, 2026. "
                b"Consumer Price Index - November 2026"
            )
            bls_path.write_bytes(bls_body)
            fred_digest = hashlib.sha256(fred_body).hexdigest()
            bundle = {
                "source_id": "bls_cpi",
                "reference_period": "November 2026",
                "scheduled_at": "2026-12-10T08:30:00-05:00",
                "published_at": "2026-12-10T13:30:00+00:00",
                "published_at_source": "official_bls_release_embargo_notice",
                "published_at_validation": "explicit_official_embargo_notice",
                "bls_page_body_path": bls_relative.as_posix(),
                "bls_page_body_sha256": hashlib.sha256(bls_body).hexdigest(),
                "direct_fred_endpoint_observations": {
                    "CPIAUCSL": {
                        "first_post_publication_target_observation_observed_at": "2026-12-10T13:30:32+00:00",
                        "first_post_publication_target_observation_request_started_at": "2026-12-10T13:30:30+00:00",
                        "first_post_publication_target_observation_lower_bound_exclusive": "2026-12-10T13:30:02+00:00",
                        "first_post_publication_target_observation_value": "326.1",
                        "first_post_publication_target_observation_realtime_start": "2026-12-10",
                        "post_publication_body_sha256": fred_digest,
                        "post_publication_body_path": fred_relative.as_posix(),
                    }
                },
            }
            bundle_path = root / "data/raw/test/probe_bundle.json"
            bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
            source_row = {
                "series_id": "CPIAUCSL",
                "period": "2026-11",
                "value": 326.1,
                "vintage_quality": "availability_date_only",
                "availability_date": "2026-12-10",
            }
            alfred_index_path = write_alfred_fixture(root, source_row)
            enriched, report = attach_probe_evidence_to_rows(
                [source_row], bundle, root=root, bundle_path=bundle_path,
                alfred_index_path=alfred_index_path,
            )
            self.assertEqual(report["attached_series_ids"], ["CPIAUCSL"])
            row = enriched[0]
            valid = assess_pit_eligibility(
                row, "2026-12-10T13:31:00+00:00", evidence_root=root
            )
            self.assertTrue(valid["eligible"])

            row_with_forged_time = {
                **row,
                "actual_available_interval_upper_bound_inclusive": "2026-12-10T13:30:05+00:00",
            }
            forged = assess_pit_eligibility(
                row_with_forged_time, "2026-12-10T13:31:00+00:00", evidence_root=root
            )
            self.assertFalse(forged["eligible"])
            self.assertEqual(
                forged["reason"],
                "row_availability_metadata_does_not_match_archived_probe_bundle",
            )

            fred_path.write_bytes(b'{"observations":[]}')
            tampered = assess_pit_eligibility(
                row, "2026-12-10T13:31:00+00:00", evidence_root=root
            )
            self.assertFalse(tampered["eligible"])
            self.assertIn("SHA-256 mismatch", tampered["reason"])

            snapshot_path = root / row["alfred_snapshot_path"]
            snapshot_path.write_bytes(snapshot_path.read_bytes() + b" ")
            alfred_tampered = assess_pit_eligibility(
                row, "2026-12-10T13:31:00+00:00", evidence_root=root
            )
            self.assertFalse(alfred_tampered["eligible"])
            self.assertIn("ALFRED snapshot SHA-256 mismatch", alfred_tampered["reason"])

    def test_archived_bundle_identity_requires_evidence_root(self):
        row = eligible_row(
            availability_evidence_bundle_path="data/raw/probe/bundle.json",
            availability_evidence_bundle_sha256="b" * 64,
        )
        result = assess_pit_eligibility(row, "2026-12-10T13:31:00+00:00")
        self.assertFalse(result["eligible"])
        self.assertEqual(result["reason"], "evidence_root_required_for_strict_pit")
        self.assertEqual(
            visible_rows([row], "2026-12-10T13:31:00+00:00", strict=True),
            [],
        )

    def test_visible_rows_excludes_legacy_metadata_only_rows(self):
        good = eligible_row()
        bad = eligible_row(series_id="UNRATE", availability_evidence_series_id="CPIAUCSL")
        rows = visible_rows([good, bad], "2026-12-10T13:31:00+00:00", strict=True)
        self.assertEqual(rows, [])

    def test_evidence_root_without_bundle_identity_is_not_strict_eligible(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = assess_pit_eligibility(
                eligible_row(), "2026-12-10T13:31:00+00:00", evidence_root=tmp
            )
        self.assertFalse(result["eligible"])
        self.assertEqual(
            result["reason"],
            "archived_probe_bundle_identity_required_for_strict_pit",
        )


    def test_attach_probe_evidence_rejects_prepublication_negative_as_endpoint_lower_bound(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            relative = Path("data/raw/release_availability_probes/body.json")
            body_path = root / relative
            body_path.parent.mkdir(parents=True)
            body = b'{"observations":[{"date":"2026-11-01","value":"326.1","realtime_start":"2026-12-10"}]}'
            body_path.write_bytes(body)
            digest = hashlib.sha256(body).hexdigest()
            bls_relative = Path("data/raw/release_availability_probes/bls.html")
            bls_path = root / bls_relative
            bls_body = (
                b"Transmission of material in this release is embargoed until "
                b"8:30 a.m. (ET) Thursday, December 10, 2026. "
                b"Consumer Price Index - November 2026"
            )
            bls_path.write_bytes(bls_body)
            bls_digest = hashlib.sha256(bls_body).hexdigest()
            bundle = {
                "source_id": "bls_cpi",
                "reference_period": "November 2026",
                "scheduled_at": "2026-12-10T08:30:00-05:00",
                "published_at": "2026-12-10T13:30:00+00:00",
                "published_at_source": "official_bls_release_embargo_notice",
                "published_at_validation": "explicit_official_embargo_notice",
                "bls_page_body_path": bls_relative.as_posix(),
                "bls_page_body_sha256": bls_digest,
                "direct_fred_endpoint_observations": {
                    "CPIAUCSL": {
                        "first_post_publication_target_observation_observed_at": "2026-12-10T13:31:00+00:00",
                        "first_post_publication_target_observation_request_started_at": "2026-12-10T13:30:30+00:00",
                        "first_post_publication_target_observation_lower_bound_exclusive": "2026-12-10T13:29:00+00:00",
                        "first_post_publication_target_observation_value": "326.1",
                        "first_post_publication_target_observation_realtime_start": "2026-12-10",
                        "post_publication_body_sha256": digest,
                        "post_publication_body_path": relative.as_posix(),
                    }
                },
            }
            row = {"series_id": "CPIAUCSL", "period": "2026-11", "value": 326.1, "vintage_quality": "availability_date_only", "availability_date": "2026-12-10"}
            with self.assertRaisesRegex(ValueError, "no definitive negative FRED observation after official publication"):
                attach_probe_evidence(row, bundle, root=root)

    def test_attach_probe_evidence_requires_postpublication_request_start(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            relative = Path("data/raw/release_availability_probes/body.json")
            body_path = root / relative
            body_path.parent.mkdir(parents=True)
            body = b'{"observations":[{"date":"2026-11-01","value":"326.1","realtime_start":"2026-12-10"}]}'
            body_path.write_bytes(body)
            digest = hashlib.sha256(body).hexdigest()
            bls_relative = Path("data/raw/release_availability_probes/bls.html")
            bls_path = root / bls_relative
            bls_body = (
                b"Transmission of material in this release is embargoed until "
                b"8:30 a.m. (ET) Thursday, December 10, 2026. "
                b"Consumer Price Index - November 2026"
            )
            bls_path.write_bytes(bls_body)
            bls_digest = hashlib.sha256(bls_body).hexdigest()
            bundle = {
                "source_id": "bls_cpi",
                "reference_period": "November 2026",
                "scheduled_at": "2026-12-10T08:30:00-05:00",
                "published_at": "2026-12-10T13:30:00+00:00",
                "published_at_source": "official_bls_release_embargo_notice",
                "published_at_validation": "explicit_official_embargo_notice",
                "bls_page_body_path": bls_relative.as_posix(),
                "bls_page_body_sha256": bls_digest,
                "direct_fred_endpoint_observations": {
                    "CPIAUCSL": {
                        "first_post_publication_target_observation_observed_at": "2026-12-10T13:31:00+00:00",
                        "first_post_publication_target_observation_request_started_at": None,
                        "first_post_publication_target_observation_lower_bound_exclusive": None,
                        "first_post_publication_target_observation_value": "326.1",
                        "first_post_publication_target_observation_realtime_start": "2026-12-10",
                        "post_publication_body_sha256": digest,
                        "post_publication_body_path": relative.as_posix(),
                    }
                },
            }
            row = {"series_id": "CPIAUCSL", "period": "2026-11", "value": 326.1, "vintage_quality": "availability_date_only", "availability_date": "2026-12-10"}
            with self.assertRaisesRegex(ValueError, "not proven to start after official publication"):
                attach_probe_evidence(row, bundle, root=root)
            bundle["direct_fred_endpoint_observations"]["CPIAUCSL"]["first_post_publication_target_observation_request_started_at"] = "2026-12-10T13:29:59+00:00"
            with self.assertRaisesRegex(ValueError, "not proven to start after official publication"):
                attach_probe_evidence(row, bundle, root=root)
            bundle["direct_fred_endpoint_observations"]["CPIAUCSL"]["first_post_publication_target_observation_request_started_at"] = "2026-12-10T13:31:01+00:00"
            with self.assertRaisesRegex(ValueError, "occurs after its response observation"):
                attach_probe_evidence(row, bundle, root=root)

    def test_attach_probe_evidence_to_rows_matches_exact_value_and_vintage(self):
        bundle = {
            "source_id": "bls_cpi",
            "reference_period": "November 2026",
            "direct_fred_endpoint_observations": {
                "CPIAUCSL": {
                    "first_post_publication_target_observation_value": "326.1",
                    "first_post_publication_target_observation_realtime_start": "2026-12-10",
                },
                "PAYEMS": {
                    "first_post_publication_target_observation_value": "160000",
                    "first_post_publication_target_observation_realtime_start": "2026-12-10",
                },
            },
        }
        rows = [
            {"series_id": "CPIAUCSL", "period": "2026-11", "value": 326.1, "vintage_quality": "availability_date_only", "availability_date": "2026-12-10"},
            {"series_id": "CPIAUCSL", "period": "2026-11", "value": 325.9, "vintage_quality": "availability_date_only"},
            {"series_id": "CPIAUCSL", "period": "2026-11", "value": 326.1, "availability_date": "2026-12-11", "vintage_quality": "availability_date_only"},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundle_path = root / "probe_bundle.json"
            bundle_path.write_text(json.dumps(bundle), encoding="utf-8")
            bundle_digest = hashlib.sha256(bundle_path.read_bytes()).hexdigest()
            alfred_index_path = write_alfred_fixture(root, rows[0])
            def fake_attach(row, bundle, *, root):
                return {**row, "availability_date": "2026-12-10", "availability_evidence_type": "direct_fred_series_observation_endpoint_probe"}
            with patch("whse.pit.attach_probe_evidence", side_effect=fake_attach):
                enriched, report = attach_probe_evidence_to_rows(
                    rows, bundle, root=root, bundle_path=bundle_path,
                    alfred_index_path=alfred_index_path,
                )
        self.assertIn("availability_evidence_type", enriched[0])
        self.assertEqual(enriched[0]["availability_evidence_bundle_path"], "probe_bundle.json")
        self.assertEqual(enriched[0]["availability_evidence_bundle_sha256"], bundle_digest)
        self.assertEqual(enriched[0]["alfred_snapshot_run_id"], "test-run")
        self.assertTrue(enriched[0]["alfred_snapshot_index_sha256"])
        self.assertTrue(enriched[0]["alfred_series_manifest_sha256"])
        self.assertTrue(enriched[0]["alfred_snapshot_sha256"])
        self.assertNotIn("availability_evidence_type", enriched[1])
        self.assertNotIn("availability_evidence_type", enriched[2])
        self.assertEqual(report["attached_series_ids"], ["CPIAUCSL"])
        self.assertEqual(report["skipped_series"]["PAYEMS"], "no_alfred_row_for_series_and_period")

    def test_latest_outcome_uses_latest_supplied_date_only_vintage(self):
        rows = [
            {"value": 10, "availability_date": "2026-11-01", "vintage_quality": "availability_date_only"},
            {"value": 12, "availability_date": "2026-12-01", "vintage_quality": "availability_date_only"},
        ]
        self.assertEqual(latest_outcome(rows)["value"], 12)


if __name__ == "__main__":
    unittest.main()
