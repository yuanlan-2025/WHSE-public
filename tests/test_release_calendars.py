import unittest
import hashlib, json, tempfile
from pathlib import Path
from datetime import datetime
from whse.release_calendars import parse_ics, parse_bls_html, parse_bea_html, parse_g17_html, parse_fomc_archive, first_observed_feed_items

class ReleaseCalendarParserTests(unittest.TestCase):
    def test_ics_unfold_and_timezone(self):
        source="""BEGIN:VCALENDAR
BEGIN:VEVENT
UID:abc
DTSTART;TZID=US-Eastern:20270113T083000
SUMMARY:Consumer Price Index
END:VEVENT
END:VCALENDAR"""
        rows=parse_ics(source,"bls_master_calendar","https://www.bls.gov/schedule/news_release/bls.ics","a"*64)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["series_ids"],["CPIAUCSL","CPILFESL"])
        self.assertEqual(rows[0]["scheduled_at"],"2027-01-13T08:30:00-05:00")
        self.assertIsNone(rows[0]["actual_available_at"])
        self.assertIsNone(rows[0]["published_at"])

    def test_bls_html_table(self):
        source="""<table id="release-list"><tr><th>Reference Month</th><th>Release Date</th><th>Release Time</th></tr>
        <tr><td>December 2026</td><td>Jan. 13, 2027</td><td>08:30 AM</td></tr></table>"""
        rows=parse_bls_html(source,"bls_cpi","https://www.bls.gov/schedule/news_release/cpi.htm","b"*64)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["reference_period"],"December 2026")
        self.assertEqual(rows[0]["series_ids"],["CPIAUCSL","CPILFESL"])
        self.assertEqual(rows[0]["scheduled_at"],"2027-01-13T08:30:00-05:00")

    def test_bea_release_table(self):
        source="""<h2>Year 2027</h2><table id="release-schedule-table"><tr><td class="scheduled-date">January 28 8:30 AM</td><td>News</td><td>Gross Domestic Product, 4th Quarter and Year 2026 (Advance Estimate)</td></tr></table>"""
        rows=parse_bea_html(source,"bea_schedule","https://www.bea.gov/news/schedule","c"*64)
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]["series_ids"],["GDPC1"])
        self.assertEqual(rows[0]["scheduled_at"],"2027-01-28T08:30:00-05:00")
        self.assertIn("GDP estimate",rows[0]["event_kind"])

    def test_bls_rss_pubdate_is_feed_metadata_only(self):
        source="""<?xml version="1.0"?>
        <rss version="2.0"><channel><item>
        <title>Consumer Price Index: November 2026</title>
        <link>https://www.bls.gov/news.release/archives/cpi_12102026.htm</link>
        <guid>cpi-2026-11</guid>
        <pubDate>Thu, 10 Dec 2026 08:30:00 -0500</pubDate>
        </item><entry>
        <title>Consumer Price Index: October 2026</title>
        <link href="https://www.bls.gov/news.release/archives/cpi_11102026.htm"/>
        <id>cpi-2026-10</id>
        <published>2026-11-10T07:55:47.272-05:00</published>
        </entry></channel></rss>"""
        from whse.release_calendars import parse_bls_rss
        rows=parse_bls_rss(source,"bls_cpi_rss","https://www.bls.gov/feed/cpi.rss","e"*64)
        self.assertEqual(len(rows),2)
        self.assertEqual(rows[0]["series_ids"],["CPIAUCSL","CPILFESL"])
        self.assertEqual(rows[0]["reference_period"],"November 2026")
        self.assertEqual(rows[0]["feed_published_at"],"2026-12-10T08:30:00-05:00")
        self.assertIsNone(rows[0]["published_at"])
        self.assertIsNone(rows[0]["actual_available_at"])
        self.assertEqual(rows[0]["availability_class"],"feed_publication_metadata_only")
        self.assertEqual(rows[1]["feed_published_at"],"2026-11-10T07:55:47.272000-05:00")
        self.assertIsNone(rows[1]["published_at"])

    def test_bls_rss_month_only_title_uses_explicit_archive_release_date(self):
        from whse.release_calendars import parse_bls_rss
        source = """<rss><channel>
        <item><title>CPI for all items rises 0.3% in December; shelter and food up</title>
        <link>https://www.bls.gov/news.release/archives/cpi_01132026.htm</link>
        <guid>cpi-dec-2025</guid><pubDate>Tue, 13 Jan 2026 08:30:00 -0500</pubDate></item>
        <item><title>Nov. payroll employment essentially unchanged</title>
        <link>https://www.bls.gov/news.release/archives/empsit_12042026.htm</link>
        <guid>empsit-nov-2026</guid><pubDate>Fri, 04 Dec 2026 08:30:00 -0500</pubDate></item>
        </channel></rss>"""
        cpi = parse_bls_rss(source, "bls_cpi_rss", "https://www.bls.gov/feed/cpi.rss", "f" * 64)[0]
        employment = parse_bls_rss(source, "bls_employment_rss", "https://www.bls.gov/feed/empsit.rss", "f" * 64)[1]
        self.assertEqual(cpi["reference_period"], "December 2025")
        self.assertEqual(cpi["reference_period_basis"], "explicit_title_month_plus_archive_release_date")
        self.assertEqual(cpi["release_archive_date"], "2026-01-13")
        self.assertEqual(employment["reference_period"], "November 2026")
        self.assertEqual(employment["release_archive_date"], "2026-12-04")
        self.assertIsNone(cpi["published_at"])
        self.assertIsNone(cpi["actual_available_at"])

    def test_first_observed_feed_item_uses_earliest_verified_snapshot(self):
        xml=b"""<rss><channel><item><title>Consumer Price Index: November 2026</title><guid>stable-cpi-guid</guid><pubDate>Thu, 10 Dec 2026 08:30:00 -0500</pubDate></item></channel></rss>"""
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for stamp,observed in (("20261210T140000Z","2026-12-10T14:00:00+00:00"),
                                   ("20261211T140000Z","2026-12-11T14:00:00+00:00")):
                folder=root/"data"/"raw"/"official_release_calendars"/stamp/"run"
                folder.mkdir(parents=True)
                raw=folder/"bls_cpi_rss.rss"
                raw.write_bytes(xml)
                digest=hashlib.sha256(xml).hexdigest()
                manifest={"source_url":"https://www.bls.gov/feed/cpi.rss","sha256":digest}
                (folder/"bls_cpi_rss.manifest.json").write_text(json.dumps(manifest),encoding="utf-8")
                entry={"source_id":"bls_cpi_rss","raw_path":str(raw.relative_to(root)),
                       "manifest_path":str((folder/"bls_cpi_rss.manifest.json").relative_to(root)),
                       "sha256":digest}
                index={"retrieved_at_utc":observed,"entries":[entry]}
                (folder/"index.json").write_text(json.dumps(index),encoding="utf-8")
            result=first_observed_feed_items(root)
            self.assertEqual(result[("bls_cpi_rss","stable-cpi-guid")],"2026-12-10T14:00:00+00:00")

    def test_g17_monthly_and_annual_release_times(self):
        source="""<h5>The G.17 release will be issued on the following dates. The monthly releases are issued at 9:15 a.m. The annual revision is issued at noon.</h5>
        <p><strong>2026:</strong> November&nbsp;17 <a>(most recent monthly)</a>, November&nbsp;24 <a>(annual revision)</a>, and December&nbsp;16.</p>
        <p><strong>2027:</strong> January&nbsp;15, February&nbsp;17, and March&nbsp;15.</p>
        <h5>Historical Release Dates</h5>"""
        rows=parse_g17_html(source,"fed_g17","https://www.federalreserve.gov/releases/g17/","d"*64)
        scheduled=[x for x in rows if x["event_kind"].startswith("scheduled_")]
        self.assertEqual(len(scheduled),6)
        annual=next(x for x in scheduled if x["event_kind"]=="scheduled_annual_revision")
        monthly=next(x for x in scheduled if x["scheduled_at"].startswith("2026-11-17"))
        self.assertEqual(annual["scheduled_at"],"2026-11-24T12:00:00-05:00")
        self.assertEqual(monthly["scheduled_at"],"2026-11-17T09:15:00-05:00")
        self.assertTrue(all(x["actual_available_at"] is None for x in scheduled))

    def test_fomc_archive_url_template_rolls_forward(self):
        registry = json.loads((Path(__file__).resolve().parents[1] / "configs" / "official_release_calendars.json").read_text(encoding="utf-8"))
        source = next(row for row in registry["sources"] if row["source_id"] == "fed_fomc_archive")
        self.assertEqual(source["url_template"].format(year=2027),
            "https://www.federalreserve.gov/newsevents/pressreleases/2027-press-fomc.htm")

    def test_fomc_archive_distinguishes_statement_projections_and_minutes(self):
        source = """<html><body>
        <p><a href="/newsevents/pressreleases/monetary20261209a.htm"><em>Federal Reserve issues FOMC statement</em></a></p>
        <p><a href="/newsevents/pressreleases/monetary20261209b.htm">Federal Reserve Board and Federal Open Market Committee release economic projections from the December 8-9 FOMC meeting</a></p>
        <p><a href="/newsevents/pressreleases/monetary20261230a.htm">Minutes of the Federal Open Market Committee, December 8-9, 2026</a></p>
        <p><a href="/newsevents/pressreleases/monetary20261209a.htm">Federal Reserve issues FOMC statement</a></p>
        <p><a href="/monetarypolicy/fomccalendars.htm">Meeting calendars and information</a></p>
        </body></html>"""
        rows = parse_fomc_archive(source, "fed_fomc_archive",
            "https://www.federalreserve.gov/newsevents/pressreleases/2026-press-fomc.htm", "a" * 64)
        self.assertEqual(len(rows), 3)
        by_kind = {row["event_kind"]: row for row in rows}
        self.assertEqual(by_kind["fomc_statement"]["event_date"], "2026-12-09")
        self.assertEqual(by_kind["fomc_economic_projections"]["event_date"], "2026-12-09")
        self.assertEqual(by_kind["fomc_minutes"]["event_date"], "2026-12-30")
        for row in rows:
            self.assertIsNone(row["scheduled_at"])
            self.assertIsNone(row["published_at"])
            self.assertIsNone(row["actual_available_at"])
            self.assertEqual(row["time_precision"], "date")
            self.assertEqual(row["availability_class"], "archive_date_only")
            self.assertEqual(row["series_ids"], [])

    def test_federal_funds_daily_h15_source_is_not_confused_with_monthly_fedfunds(self):
        root = Path(__file__).resolve().parents[1]
        registry = json.loads((root / "configs" / "official_release_calendars.json").read_text(encoding="utf-8"))
        catalog = json.loads((root / "configs" / "macro_series_catalog.json").read_text(encoding="utf-8"))
        sources = {row["source_id"]: row for row in registry["sources"]}
        status = {row["series_id"]: row for row in registry["series_status"]}
        series = {row["series_id"]: row for row in catalog["series"]}

        self.assertEqual(sources["fed_h15"]["series_ids"], ["DFF"])
        self.assertEqual(sources["fed_statistical_release_calendar"]["series_ids"], ["DFF"])
        self.assertNotIn("FEDFUNDS", sources["fed_fomc_archive"]["series_ids"])
        self.assertEqual(status["FEDFUNDS"]["status"], "monthly_average_date_rule_known_intraday_publication_and_endpoint_availability_unverified")
        self.assertEqual(status["FEDFUNDS"]["source_ids"], ["fed_h15_monthly_averages"])
        self.assertEqual(sources["fed_h15_monthly_averages"]["series_ids"], ["FEDFUNDS"])
        self.assertIsNone(sources["fed_h15_monthly_averages"]["scheduled_release_time"])
        self.assertEqual(sources["fed_h15_monthly_averages"]["time_precision"], "date_only_first_business_day_after_month_end")
        self.assertIn("first-business-day-after-month-end", series["FEDFUNDS"]["release_source"])
        self.assertEqual(series["DFF"]["frequency"], "daily")
        self.assertEqual(status["DFF"]["status"], "calendar_mapped_scheduled_time_business_days")
        self.assertEqual(set(status["DFF"]["source_ids"]), {"fed_h15", "fed_statistical_release_calendar"})
        self.assertIn("H.15", series["FEDFUNDS"]["release_source"])

    def test_first_observed_calendar_event_covers_non_rss_sources(self):
        ics = b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:stable-cpi-event\r\nDTSTART;TZID=US-Eastern:20270113T083000\r\nSUMMARY:Consumer Price Index\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for stamp, observed in (("20261210T140000Z", "2026-12-10T14:00:00+00:00"),
                                    ("20261211T140000Z", "2026-12-11T14:00:00+00:00")):
                folder = root / "data" / "raw" / "official_release_calendars" / stamp / "run"
                folder.mkdir(parents=True)
                raw = folder / "bls_master_calendar.ics"
                raw.write_bytes(ics)
                digest = hashlib.sha256(ics).hexdigest()
                manifest_path = folder / "bls_master_calendar.manifest.json"
                manifest_path.write_text(json.dumps({"source_url": "https://www.bls.gov/schedule/news_release/bls.ics", "sha256": digest}), encoding="utf-8")
                entry = {"source_id": "bls_master_calendar", "raw_path": str(raw.relative_to(root)),
                         "manifest_path": str(manifest_path.relative_to(root)), "sha256": digest}
                (folder / "index.json").write_text(json.dumps({"retrieved_at_utc": observed, "entries": [entry]}), encoding="utf-8")
            from whse.release_calendars import first_observed_calendar_events
            result = first_observed_calendar_events(root)
            self.assertEqual(list(result.values()), ["2026-12-10T14:00:00+00:00"])

    def test_calendar_event_revision_with_same_uid_gets_new_first_observed_time(self):
        versions = (
            b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:stable-cpi-event\r\nDTSTART;TZID=US-Eastern:20270113T083000\r\nSUMMARY:Consumer Price Index\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n",
            b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:stable-cpi-event\r\nDTSTART;TZID=US-Eastern:20270114T083000\r\nSUMMARY:Consumer Price Index\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n",
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for i, (ics, observed) in enumerate(zip(versions, ("2026-12-10T14:00:00+00:00", "2026-12-11T14:00:00+00:00"))):
                stamp = "20261210T140000Z" if i == 0 else "20261211T140000Z"
                folder = root / "data" / "raw" / "official_release_calendars" / stamp / "run"
                folder.mkdir(parents=True)
                raw = folder / "bls_master_calendar.ics"
                raw.write_bytes(ics)
                digest = hashlib.sha256(ics).hexdigest()
                manifest_path = folder / "bls_master_calendar.manifest.json"
                manifest_path.write_text(json.dumps({"source_url": "https://www.bls.gov/schedule/news_release/bls.ics", "sha256": digest}), encoding="utf-8")
                entry = {"source_id": "bls_master_calendar", "raw_path": str(raw.relative_to(root)),
                         "manifest_path": str(manifest_path.relative_to(root)), "sha256": digest}
                (folder / "index.json").write_text(json.dumps({"retrieved_at_utc": observed, "entries": [entry]}), encoding="utf-8")
            from whse.release_calendars import first_observed_calendar_events
            result = first_observed_calendar_events(root)
            self.assertEqual(sorted(result.values()), ["2026-12-10T14:00:00+00:00", "2026-12-11T14:00:00+00:00"])

    def test_first_observed_calendar_event_fails_on_tampered_snapshot(self):
        ics = b"BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:stable-cpi-event\r\nDTSTART;TZID=US-Eastern:20270113T083000\r\nSUMMARY:Consumer Price Index\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "data" / "raw" / "official_release_calendars" / "20261210T140000Z" / "run"
            folder.mkdir(parents=True)
            raw = folder / "bls_master_calendar.ics"
            raw.write_bytes(ics)
            digest = hashlib.sha256(ics).hexdigest()
            manifest_path = folder / "bls_master_calendar.manifest.json"
            manifest_path.write_text(json.dumps({"source_url": "https://www.bls.gov/schedule/news_release/bls.ics", "sha256": digest}), encoding="utf-8")
            entry = {"source_id": "bls_master_calendar", "raw_path": str(raw.relative_to(root)),
                     "manifest_path": str(manifest_path.relative_to(root)), "sha256": digest}
            (folder / "index.json").write_text(json.dumps({"retrieved_at_utc": "2026-12-10T14:00:00+00:00", "entries": [entry]}), encoding="utf-8")
            raw.write_bytes(ics + b"tampered")
            from whse.release_calendars import first_observed_calendar_events
            with self.assertRaisesRegex(RuntimeError, "SHA-256 mismatch"):
                first_observed_calendar_events(root)

if __name__ == "__main__":
    unittest.main()
