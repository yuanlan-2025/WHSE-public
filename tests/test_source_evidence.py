import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from whse.source_evidence import assess_bls_direct_source_pit


class DirectBlsSourcePitTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.row = {"series_id": "CUSR0000SA0", "period": "2026-11", "value": 326.1}
        self.notice = (
            "<html><body>Consumer Price Index November 2026. "
            "Transmission of material in this news release is embargoed until "
            "8:30 a.m. (ET) Thursday, December 10, 2026</body></html>"
        ).encode()
        self.request = json.dumps({
            "seriesid": ["CUSR0000SA0"], "startyear": "2026", "endyear": "2026"
        }).encode()
        self.response = json.dumps({
            "status": "REQUEST_SUCCEEDED",
            "Results": [{"series": [{
                "seriesID": "CUSR0000SA0",
                "data": [{"year": "2026", "period": "M11", "value": "326.100"}],
            }]}],
        }).encode()
        self.bundle = {
            "source_id": "bls_cpi",
            "reference_period": "2026-11",
            "scheduled_at": "2026-12-10T08:30:00-05:00",
            "published_at": "2026-12-10T13:30:00+00:00",
            "published_at_source": "official_bls_release_embargo_notice",
            "published_at_validation": "explicit_official_embargo_notice",
            "publication_notice_url": "https://www.bls.gov/news.release/archives/cpi_12102026.htm",
            "publication_notice_body_path": "evidence/bls-release.html",
            "endpoint_source_id": "bls_public_api_v1",
            "endpoint_method": "POST",
            "endpoint_request_body_path": "evidence/bls-request.json",
            "endpoint_url": "https://api.bls.gov/publicAPI/v1/timeseries/data/",
            "endpoint_request_started_at": "2026-12-10T13:31:00+00:00",
            "endpoint_observed_at": "2026-12-10T13:31:02+00:00",
            "endpoint_response_body_path": "evidence/bls-api.json",
        }
        evidence = self.root / "evidence"
        evidence.mkdir()
        (evidence / "bls-release.html").write_bytes(self.notice)
        (evidence / "bls-api.json").write_bytes(self.response)
        (evidence / "bls-request.json").write_bytes(self.request)
        self.bundle["endpoint_request_body_sha256"] = hashlib.sha256(self.request).hexdigest()
        self.bundle["publication_notice_body_sha256"] = hashlib.sha256(self.notice).hexdigest()
        self.bundle["endpoint_response_body_sha256"] = hashlib.sha256(self.response).hexdigest()

    def check(self, cutoff="2026-12-10T13:32:00+00:00", row=None, bundle=None):
        return assess_bls_direct_source_pit(
            row or self.row, bundle or self.bundle, cutoff, evidence_root=self.root
        )

    def test_hash_valid_bundle_does_not_authenticate_self_reported_capture_time(self):
        result = self.check()
        self.assertFalse(result["eligible"])
        self.assertTrue(result["evidence_valid"], result)
        self.assertIn("self-asserted bundle metadata", result["reason"])
        self.assertEqual(
            result["availability_basis"],
            "untrusted_self_reported_capture_timestamp",
        )

    def test_cutoff_before_positive_observation_is_rejected(self):
        result = self.check(cutoff="2026-12-10T13:31:01+00:00")
        self.assertFalse(result["eligible"])
        self.assertIn("not captured by cutoff", result["reason"])

    def test_request_must_start_after_official_publication(self):
        bundle = dict(self.bundle, endpoint_request_started_at="2026-12-10T13:29:59+00:00")
        result = self.check(bundle=bundle)
        self.assertFalse(result["eligible"])
        self.assertIn("began before official publication", result["reason"])

    def test_series_family_mismatch_is_rejected(self):
        row = dict(self.row, series_id="LNS14000000")
        result = self.check(row=row)
        self.assertFalse(result["eligible"])
        self.assertIn("does not authorize this series", result["reason"])

    def test_period_mismatch_is_rejected(self):
        row = dict(self.row, period="2026-10")
        result = self.check(row=row)
        self.assertFalse(result["eligible"])
        self.assertIn("reference period does not match", result["reason"])

    def test_value_mismatch_is_rejected(self):
        row = dict(self.row, value=326.2)
        result = self.check(row=row)
        self.assertFalse(result["eligible"])
        self.assertIn("does not match row value", result["reason"])

    def test_non_bls_endpoint_is_rejected(self):
        bundle = dict(self.bundle, endpoint_url="https://example.com/publicAPI/v2/timeseries/data/")
        result = self.check(bundle=bundle)
        self.assertFalse(result["eligible"])
        self.assertIn("not the official BLS API v1", result["reason"])

    def test_non_bls_publication_url_is_rejected(self):
        bundle = dict(self.bundle, publication_notice_url="https://example.com/news.release/cpi_12102026.htm")
        result = self.check(bundle=bundle)
        self.assertFalse(result["eligible"])
        self.assertIn("official BLS release archive", result["reason"])

    def test_schedule_time_must_match_explicit_embargo_time(self):
        bundle = dict(self.bundle, scheduled_at="2026-12-10T08:31:00-05:00")
        result = self.check(bundle=bundle)
        self.assertFalse(result["eligible"])
        self.assertIn("scheduled release time", result["reason"])

    def test_request_body_must_match_series_and_year(self):
        request = json.dumps({
            "seriesid": ["LNS14000000"], "startyear": "2026", "endyear": "2026"
        }).encode()
        (self.root / "evidence/bls-request.json").write_bytes(request)
        bundle = dict(self.bundle, endpoint_request_body_sha256=hashlib.sha256(request).hexdigest())
        result = self.check(bundle=bundle)
        self.assertFalse(result["eligible"])
        self.assertIn("exact series and observation year", result["reason"])

    def test_tampered_response_is_rejected(self):
        (self.root / "evidence/bls-api.json").write_text("{}", encoding="utf-8")
        result = self.check()
        self.assertFalse(result["eligible"])
        self.assertIn("SHA-256 mismatch", result["reason"])




    def test_evidence_paths_reject_windows_backslash_separators(self):
        bundle = dict(
            self.bundle,
            endpoint_response_body_path=r"evidence\\bls-api.json",
        )
        result = self.check(bundle=bundle)
        self.assertFalse(result["eligible"])
        self.assertIn("unsafe BLS API response path", result["reason"])

    def test_publication_url_rejects_nonstandard_port(self):
        bundle = dict(self.bundle, publication_notice_url="https://www.bls.gov:8443/news.release/archives/cpi_12102026.htm")
        result = self.check(bundle=bundle)
        self.assertFalse(result["eligible"])
        self.assertIn("official BLS release archive", result["reason"])

    def test_publication_url_rejects_query_and_fragment(self):
        for suffix in ("?mirror=1", "#section"):
            with self.subTest(suffix=suffix):
                bundle = dict(self.bundle, publication_notice_url=self.bundle["publication_notice_url"] + suffix)
                result = self.check(bundle=bundle)
                self.assertFalse(result["eligible"])
                self.assertIn("official BLS release archive", result["reason"])

    def test_endpoint_url_rejects_nonstandard_port(self):
        bundle = dict(self.bundle, endpoint_url="https://api.bls.gov:8443/publicAPI/v1/timeseries/data/")
        result = self.check(bundle=bundle)
        self.assertFalse(result["eligible"])
        self.assertIn("official BLS API v1 endpoint", result["reason"])

    def test_endpoint_url_rejects_query_and_fragment(self):
        for suffix in ("?redirect=1", "#payload"):
            with self.subTest(suffix=suffix):
                bundle = dict(self.bundle, endpoint_url=self.bundle["endpoint_url"] + suffix)
                result = self.check(bundle=bundle)
                self.assertFalse(result["eligible"])
                self.assertIn("official BLS API v1 endpoint", result["reason"])

if __name__ == "__main__":
    unittest.main()
