import hashlib
import unittest
from decimal import Decimal
from datetime import date
from pathlib import Path

from whse.g17_direct import (
    DOCUMENTED_REV5_REV6_START_YEAR,
    STAGES,
    build_release_events,
    classify_release_type,
    documented_rev5_rev6_start_discrepancies,
    map_stage_to_release,
    parse_g17_release_dates,
    parse_revh_sa,
    release_month_for,
    sha256_bytes,
)

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "g17"
ANNUAL_REVISIONS = (date(2026, 11, 24),)


def _revh_fixture():
    return parse_revh_sa((FIXTURES / "revh_sa_excerpt.txt").read_bytes())


def _release_fixture():
    return parse_g17_release_dates((FIXTURES / "release_dates_excerpt.txt").read_bytes())


def _row(code, year, values=None, periods=12):
    tokens = values if values is not None else ["1.0000"] * periods
    code_field = f'"{code}"'.ljust(25)
    year_field = str(year).rjust(4)
    return code_field + year_field + "".join(f"{token:>10}" for token in tokens)


class RevhSaParserTests(unittest.TestCase):
    def test_fixture_parses_cleanly_and_preserves_na(self):
        revh = _revh_fixture()
        self.assertTrue(revh.ok, revh.issues)
        self.assertEqual(revh.descriptor_count, 2)
        self.assertEqual(len(revh.rows), 16)

        row = revh.row("init.b50001.s", 2026)
        self.assertIsNotNone(row)
        self.assertEqual(row.stage, "init")
        self.assertEqual(row.industry, "b50001")
        self.assertEqual(row.suffix, "s")
        self.assertEqual(len(row.values), 12)
        self.assertEqual(row.value(1), Decimal("102.3412"))
        self.assertEqual(row.value(11), Decimal("102.2902"))
        self.assertIsNone(row.value(12))
        self.assertEqual(revh.row("init.b50001.s", 2025).value(12), Decimal("102.3250"))

        # Row 2026 of rev5.b50001.s has values only for Jan..Jun, then na.
        rev5 = revh.row("rev5.b50001.s", 2026)
        self.assertEqual(rev5.value(1), Decimal("101.0388"))
        self.assertEqual(rev5.value(6), Decimal("101.9524"))
        self.assertIsNone(rev5.value(7))

        # Quarterly suffix has four values and a quarterly period label.
        qpct = revh.row("init.b50001.qpct", 2026)
        self.assertEqual(qpct.periods_per_year, 4)
        self.assertEqual(qpct.value(1), Decimal("2.4136"))
        self.assertEqual(qpct.value(2), Decimal("4.0491"))
        self.assertEqual(qpct.value(3), Decimal("2.8277"))
        self.assertIsNone(qpct.value(4))
        labels = [obs.period_label for obs in revh.observations() if obs.code == "init.b50001.qpct" and obs.year == 2026]
        self.assertEqual(labels, ["2026-Q1", "2026-Q2", "2026-Q3"])
        monthly_labels = [obs.period_label for obs in revh.observations() if obs.code == "init.b50001.s" and obs.year == 2026]
        self.assertEqual(monthly_labels[0], "2026-01")
        self.assertEqual(len(monthly_labels), 11)

        # Period bounds are validated, not silently wrapped.
        with self.assertRaises(ValueError):
            row.value(0)
        with self.assertRaises(ValueError):
            row.value(13)
        with self.assertRaises(ValueError):
            qpct.value(5)

    def test_row_validation_rejects_unknown_code_parts_and_bad_year(self):
        cases = [
            (_row("base.b50001.s", 2026), "unknown_stage"),
            (_row("init.b99999.s", 2026), "unknown_industry"),
            (_row("init.b50001.zzz", 2026), "unknown_suffix"),
            (_row("init.b50001", 2026), "malformed_series_code"),
            (_row("init.b50001.s", "20x6"), "invalid_year"),
            (_row("init.b50001.s", 1206), "invalid_year"),
        ]
        for line, expected_kind in cases:
            with self.subTest(kind=expected_kind):
                result = parse_revh_sa(line)
                self.assertFalse(result.ok)
                self.assertEqual(result.rows, ())
                self.assertIn(expected_kind, [issue.kind for issue in result.issues])

    def test_row_validation_rejects_truncated_trailing_and_invalid_values(self):
        monthly = _row("init.b50001.s", 2026)
        cases = [
            (monthly[:140], "truncated_line"),
            (monthly[:20], "truncated_line"),
            (_row("init.b50001.s", 2026, periods=4), "truncated_line"),
            (_row("init.b50001.qpct", 2026, periods=12), "unexpected_trailing_characters"),
            (_row("init.b50001.s", 2026, ["12.34"] + ["1.0000"] * 11), "invalid_value"),
            (_row("init.b50001.s", 2026, ["abc"] + ["1.0000"] * 11), "invalid_value"),
            (_row("init.b50001.s", 2026, ["1.0000", "na", "2.0000"] + ["3.0000"] * 9), "interior_missing_value"),
        ]
        for line, expected_kind in cases:
            with self.subTest(kind=expected_kind):
                result = parse_revh_sa(line)
                self.assertFalse(result.ok)
                self.assertEqual(result.rows, ())
                self.assertIn(expected_kind, [issue.kind for issue in result.issues])

    def test_duplicate_key_keeps_first_row_and_reports_issue(self):
        first = _row("init.b50001.s", 2026, ["1.0000"] * 12)
        second = _row("init.b50001.s", 2026, ["2.0000"] * 12)
        result = parse_revh_sa(first + "\n" + second + "\n")
        self.assertFalse(result.ok)
        self.assertEqual(len(result.rows), 1)
        self.assertEqual(result.rows[0].value(1), Decimal("1.0000"))
        self.assertEqual([issue.kind for issue in result.issues], ["duplicate_key"])
        self.assertIn("line 1", result.issues[0].detail)

    def test_descriptors_blank_lines_and_crlf_are_accepted(self):
        text = (
            "Series                   YEAR       JAN       FEB       MAR       APR       MAY       JUN       JUL       AUG       SEP       OCT       NOV       DEC\r\n"
            '"Initial index level for Total Industrial Production"\r\n'
            "\r\n"
            + _row("init.b50001.s", 2026)
            + "\r\n"
            "Series                   YEAR        Q1        Q2        Q3        Q4\r\n"
            '"Initial quarterly rate of change for Total Industrial Production"\r\n'
            + _row("init.b50001.qpct", 2026, periods=4)
            + "\r\n"
        )
        result = parse_revh_sa(text)
        self.assertTrue(result.ok, result.issues)
        self.assertEqual(result.descriptor_count, 2)
        self.assertEqual(len(result.rows), 2)

    def test_release_month_for_validation(self):
        self.assertEqual(release_month_for("init", 2026, 5), (2026, 6))
        self.assertEqual(release_month_for("rev6", 2026, 5), (2026, 12))
        self.assertEqual(release_month_for("rev1", 2025, 12), (2026, 2))
        with self.assertRaises(ValueError):
            release_month_for("bogus", 2026, 5)
        with self.assertRaises(ValueError):
            release_month_for("init", 2026, 0)
        with self.assertRaises(ValueError):
            release_month_for("init", 2026, 13)
        with self.assertRaises(ValueError):
            release_month_for("init", 1800, 5)

    def test_rev5_rev6_data_start_preserved_and_documentation_discrepancy_flagged(self):
        revh = _revh_fixture()
        self.assertEqual(DOCUMENTED_REV5_REV6_START_YEAR, 2007)
        self.assertEqual(revh.first_available("rev5.b50001.s"), (1989, 11))
        self.assertEqual(revh.first_available("rev6.b50001.s"), (1989, 10))
        rev5_1989 = revh.row("rev5.b50001.s", 1989)
        rev6_1989 = revh.row("rev6.b50001.s", 1989)
        self.assertIsNone(rev5_1989.value(10))
        self.assertEqual(rev5_1989.value(11), Decimal("108.1372"))
        self.assertIsNone(rev6_1989.value(9))
        self.assertEqual(rev6_1989.value(10), Decimal("107.7001"))

        discrepancies = documented_rev5_rev6_start_discrepancies(revh)
        self.assertEqual(discrepancies["rev5.b50001.s"], (1989, 11))
        self.assertEqual(discrepancies["rev6.b50001.s"], (1989, 10))

        # The fixture shows a rev5/rev6 level break (annual/major revision effect).
        self.assertEqual(revh.row("rev5.b50001.s", 2025).value(3), Decimal("103.5408"))
        self.assertEqual(revh.row("rev6.b50001.s", 2025).value(3), Decimal("101.0404"))


class ReleaseDatesParserTests(unittest.TestCase):
    def test_fixture_preserves_missing_and_dual_dates(self):
        table = _release_fixture()
        self.assertTrue(table.ok, table.issues)
        self.assertEqual(len(table.entries), 36)

        october = table.entry(2025, 10)
        self.assertEqual(october.status, "missing")
        self.assertEqual(october.dates, ())
        self.assertEqual(table.entry(2025, 11).status, "missing")

        december = table.entry(2025, 12)
        self.assertEqual(december.status, "multiple")
        self.assertEqual(december.dates, (date(2025, 12, 3), date(2025, 12, 23)))

        may = table.entry(2026, 5)
        self.assertEqual(may.status, "single")
        self.assertEqual(may.dates, (date(2026, 5, 15),))
        self.assertEqual(table.entry(2026, 12).dates, (date(2026, 12, 16),))
        self.assertEqual(table.entry(2027, 12).dates, (date(2027, 12, 16),))

        # The same rows parse from a full HTML page containing a <pre> block.
        html_fixture = "<html><body><pre>\n" + (FIXTURES / "release_dates_excerpt.txt").read_text(encoding="utf-8") + "</pre></body></html>"
        self.assertEqual(len(parse_g17_release_dates(html_fixture).entries), 36)

    def test_invalid_release_date_rows_are_reported(self):
        text = "\n".join(
            [
                "October 2025    NA",
                "Smarch 2026    15-March-2026",
                "January 2026    15-Zzzz-2026",
                "February 2026   31-February-2026",
                "March 2026      15-March-2026",
                "March 2026      16-March-2026",
                "not a release row",
            ]
        )
        table = parse_g17_release_dates(text)
        self.assertFalse(table.ok)
        kinds = [issue.kind for issue in table.issues]
        self.assertIn("invalid_release_month", kinds)
        self.assertEqual(kinds.count("invalid_release_date"), 2)
        self.assertIn("duplicate_release_month", kinds)
        self.assertIn("invalid_release_month_line", kinds)
        self.assertEqual(table.entry(2025, 10).status, "missing")
        self.assertEqual(table.entry(2026, 3).dates, (date(2026, 3, 15),))


class ReleaseMappingTests(unittest.TestCase):
    def test_init_through_rev6_map_to_official_may_2026_release_dates(self):
        table = _release_fixture()
        expected = {
            "init": date(2026, 6, 15),
            "rev1": date(2026, 7, 17),
            "rev2": date(2026, 8, 18),
            "rev3": date(2026, 9, 18),
            "rev4": date(2026, 10, 16),
            "rev5": date(2026, 11, 17),
            "rev6": date(2026, 12, 16),
        }
        self.assertEqual(tuple(expected), STAGES)
        for stage, expected_date in expected.items():
            with self.subTest(stage=stage):
                mapping = map_stage_to_release(
                    stage, 2026, 5, table, ANNUAL_REVISIONS, suffix="s"
                )
                self.assertEqual(mapping.status, "mapped_single_date")
                self.assertEqual(mapping.release_date, expected_date)
                self.assertEqual(mapping.release_year, expected_date.year)
                self.assertEqual(mapping.release_month, expected_date.month)
                self.assertEqual(mapping.revision_type, "regular")
                self.assertEqual(mapping.observation_month_label, "2026-05")
                self.assertIn("release_month = observation_month", mapping.mapping_basis)
                expected_window = stage == "rev6"
                self.assertEqual(mapping.annual_revision_in_window, expected_window)

    def test_2025_abnormal_release_dates_fail_closed(self):
        table = _release_fixture()

        normal = map_stage_to_release("init", 2025, 8, table, suffix="s")
        self.assertEqual(normal.status, "mapped_single_date")
        self.assertEqual(normal.release_date, date(2025, 9, 16))

        october = map_stage_to_release("init", 2025, 9, table, suffix="s")
        self.assertEqual(october.status, "release_month_missing")
        self.assertIsNone(october.release_date)
        self.assertEqual(october.revision_type, "unknown")
        self.assertEqual(october.candidate_release_dates, ())

        november = map_stage_to_release("init", 2025, 10, table, suffix="s")
        self.assertEqual(november.status, "release_month_missing")
        self.assertIsNone(november.release_date)

        december = map_stage_to_release("init", 2025, 11, table, suffix="s")
        self.assertEqual(december.status, "release_month_multiple_dates")
        self.assertIsNone(december.release_date)
        self.assertEqual(december.revision_type, "unknown")
        self.assertEqual(
            december.candidate_release_dates,
            (date(2025, 12, 3), date(2025, 12, 23)),
        )

        # rev6 for April 2025 maps to November 2025, which is NA.
        rev6_hit = map_stage_to_release("rev6", 2025, 4, table, suffix="s")
        self.assertEqual(rev6_hit.status, "release_month_missing")

        # A release month outside the table is not guessed.
        outside = map_stage_to_release("init", 2027, 12, table, suffix="s")
        self.assertEqual(outside.status, "release_month_not_in_table")
        self.assertIsNone(outside.release_date)
        self.assertEqual(outside.revision_type, "unknown")

    def test_annual_revision_is_modeled_separately_from_regular_releases(self):
        table = _release_fixture()
        self.assertEqual(
            classify_release_type(date(2026, 11, 24), ANNUAL_REVISIONS), "annual"
        )
        self.assertEqual(
            classify_release_type(date(2026, 11, 17), ANNUAL_REVISIONS), "regular"
        )

        events = build_release_events(table, ANNUAL_REVISIONS)
        annual_events = [event for event in events if event.revision_type == "annual"]
        self.assertEqual(len(annual_events), 1)
        self.assertEqual(annual_events[0].release_date, date(2026, 11, 24))
        self.assertEqual(annual_events[0].source, "annual_revision_schedule")
        self.assertEqual(annual_events[0].sources, ("annual_revision_schedule",))
        self.assertIsNone(annual_events[0].release_month)

        regular_november = [
            event
            for event in events
            if event.release_date == date(2026, 11, 17)
        ]
        self.assertEqual(len(regular_november), 1)
        self.assertEqual(regular_november[0].revision_type, "regular")
        self.assertEqual(regular_november[0].release_month, "2026-11")
        self.assertNotIn(
            date(2026, 11, 24),
            [event.release_date for event in events if event.revision_type == "regular"],
        )

        # A release-dates row coinciding with an annual revision is still annual.
        synthetic = parse_g17_release_dates("November 2026   24-November-2026\n")
        coincident = build_release_events(synthetic, ANNUAL_REVISIONS)
        self.assertEqual(len(coincident), 1)
        self.assertEqual(coincident[0].revision_type, "annual")
        self.assertEqual(coincident[0].source, "release_dates_table")
        self.assertEqual(coincident[0].sources, ("release_dates_table", "annual_revision_schedule"))

        # Regular stage mapping for a May 2026 observation never maps to the
        # annual revision date; only its rev6 release sits after that date.
        rev5 = map_stage_to_release("rev5", 2026, 5, table, ANNUAL_REVISIONS, suffix="s")
        rev6 = map_stage_to_release("rev6", 2026, 5, table, ANNUAL_REVISIONS, suffix="s")
        self.assertEqual(rev5.release_date, date(2026, 11, 17))
        self.assertEqual(rev6.release_date, date(2026, 12, 16))
        self.assertTrue(rev6.annual_revision_in_window)
        self.assertFalse(rev5.annual_revision_in_window)

    def test_quarterly_suffix_never_uses_monthly_release_mapping(self):
        table = _release_fixture()
        mapping = map_stage_to_release("init", 2026, 3, table, suffix="qpct")
        self.assertEqual(mapping.status, "quarterly_mapping_unsupported")
        self.assertEqual(mapping.revision_type, "unknown")
        self.assertIsNone(mapping.release_date)
        self.assertIsNone(mapping.release_year)
        self.assertIsNone(mapping.release_month)
        with self.assertRaises(ValueError):
            map_stage_to_release("init", 2026, 3, table, suffix="not-a-suffix")
        with self.assertRaises(ValueError):
            map_stage_to_release("bogus", 2026, 3, table, suffix="qpct")
        with self.assertRaises(ValueError):
            map_stage_to_release("init", 2026, 13, table, suffix="qpct")
        with self.assertRaises(ValueError):
            map_stage_to_release("bogus", 2026, 3, table, suffix="qpct")
        with self.assertRaises(ValueError):
            map_stage_to_release("init", 2026, 13, table, suffix="qpct")

    def test_release_date_must_match_release_month_single_and_dual(self):
        single = parse_g17_release_dates("October 2025 15-November-2025\n")
        self.assertFalse(single.ok)
        self.assertEqual(single.entry(2025, 10).status, "invalid")
        self.assertIn("release_date_month_mismatch", [i.kind for i in single.issues])
        dual = parse_g17_release_dates("December 2025 03-December-2025 and 23-January-2026\n")
        self.assertFalse(dual.ok)
        self.assertEqual(dual.entry(2025, 12).status, "invalid")
        self.assertEqual(dual.entry(2025, 12).dates, (date(2025, 12, 3), date(2026, 1, 23)))
        cross_year = parse_g17_release_dates("December 2025 03-December-2026\n")
        self.assertFalse(cross_year.ok)
        self.assertEqual(cross_year.entry(2025, 12).status, "invalid")

    def test_ambiguous_quoted_non_descriptor_line_is_not_silently_skipped(self):
        result = parse_revh_sa('"unrecognized quoted text"\n')
        self.assertFalse(result.ok)
        self.assertEqual(result.descriptor_count, 0)
        self.assertTrue(result.issues)

    def test_sha256_bytes_matches_hashlib(self):
        payload = b"whse g17 direct fixture"
        self.assertEqual(sha256_bytes(payload), hashlib.sha256(payload).hexdigest())


if __name__ == "__main__":
    unittest.main()
