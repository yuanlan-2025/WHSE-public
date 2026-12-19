"""Tests for the captured OPM federal holiday table."""
import unittest

from tools.fetch_federal_holidays import parse_year_tables, resolve_observed_year


class FederalHolidayParsingTests(unittest.TestCase):
    def test_new_years_day_of_2028_is_observed_in_2027(self):
        page = """
        <h2>2028</h2>
        <table>
          <tr><th>Date</th><th>Holiday</th></tr>
          <tr><td>Friday, December 31</td><td>New Year’s Day</td></tr>
          <tr><td>Monday, January 17</td><td>Birthday of Martin Luther King, Jr.</td></tr>
        </table>
        """
        parsed = parse_year_tables(page, {2028})
        rows = {row["date"]: row for row in parsed[2028]}
        self.assertEqual(rows["2027-12-31"]["schedule_year"], 2028)
        self.assertEqual(rows["2027-12-31"]["day_of_week"], "Friday")
        self.assertEqual(rows["2028-01-17"]["schedule_year"], 2028)

    def test_the_weekday_selects_the_adjacent_year(self):
        self.assertEqual(
            resolve_observed_year(2028, 12, 31, "Friday"), 2027)
        self.assertEqual(
            resolve_observed_year(2028, 1, 17, "Monday"), 2028)

    def test_a_weekday_that_does_not_match_is_rejected(self):
        page = """
        <h2>2028</h2>
        <table>
          <tr><th>Date</th><th>Holiday</th></tr>
          <tr><td>Monday, December 31</td><td>New Year’s Day</td></tr>
        </table>
        """
        with self.assertRaises(ValueError):
            parse_year_tables(page, {2028})


if __name__ == "__main__":
    unittest.main()
