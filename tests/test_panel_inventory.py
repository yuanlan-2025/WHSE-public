import unittest
from whse.panel_inventory import build_macro_panel_inventory

class MacroPanelInventoryTests(unittest.TestCase):
    def setUp(self):
        self.catalog = {"catalog_version":"test","series":[
            {"series_id":"M1","name":"Monthly one","frequency":"monthly"},
            {"series_id":"Q1","name":"Quarterly one","frequency":"quarterly"},
            {"series_id":"D1","name":"Daily one","frequency":"daily"}]}
    def test_monthly_gaps_and_revision_density(self):
        vintages={("M1","2020-01"):{"2020-02-01":1.0,"2020-03-01":1.0,"2020-04-01":1.1},
                  ("M1","2020-03"):{"2020-04-01":3.0}}
        report=build_macro_panel_inventory(self.catalog,vintages,
            [{"series_id":"M1","output_type":2}],generated_at_utc="2026-12-15T00:00:00Z")
        row=report["series"][0]
        self.assertEqual(row["observation_period_count"],2)
        self.assertEqual(row["expected_period_count_between_bounds"],3)
        self.assertEqual(row["missing_period_examples"],["2020-02"])
        self.assertEqual(row["vintage_row_count_after_deduplication"],4)
        self.assertEqual(row["observations_with_multiple_vintage_snapshots"],1)
        self.assertEqual(row["value_revised_observation_count"],1)
        self.assertEqual(row["revision_event_count"],1)
        self.assertEqual(row["max_vintage_snapshots_per_observation"],3)
        self.assertFalse(row["strict_pit_eligible"])
    def test_quarterly_periods_and_frequency_validation(self):
        vintages={("Q1","2020-01"):{"2020-01-30":1.0},
                  ("Q1","2020-04"):{"2020-04-30":2.0},
                  ("Q1","2020-07"):{"2020-07-30":3.0}}
        row=build_macro_panel_inventory(self.catalog,vintages,[],
            generated_at_utc="2026-12-15T00:00:00Z")["series"][1]
        self.assertEqual(row["expected_period_count_between_bounds"],3)
        self.assertEqual(row["missing_period_count_between_bounds"],0)
        self.assertEqual(row["frequency_violation_count"],0)
    def test_quarterly_non_quarter_start_is_flagged(self):
        row=build_macro_panel_inventory(self.catalog,
            {("Q1","2020-02"):{"2020-03-01":1.0}},[],
            generated_at_utc="2026-12-15T00:00:00Z")["series"][1]
        self.assertEqual(row["frequency_violation_examples"],["2020-02"])
    def test_daily_series_is_excluded_not_relabelled(self):
        report=build_macro_panel_inventory(self.catalog,{},[],
            generated_at_utc="2026-12-15T00:00:00Z")
        self.assertEqual(report["series"][2]["inventory_status"],"excluded_from_monthly_panel")
        self.assertEqual(report["non_monthly_excluded_series"],["D1"])
    def test_duplicate_catalog_ids_rejected(self):
        catalog={"series":[{"series_id":"M1","frequency":"monthly"},
                           {"series_id":"M1","frequency":"monthly"}]}
        with self.assertRaisesRegex(ValueError,"duplicate"):
            build_macro_panel_inventory(catalog,{},[],generated_at_utc="2026-12-15T00:00:00Z")
    def test_invalid_observation_period_rejected(self):
        with self.assertRaises(ValueError):
            build_macro_panel_inventory({"series":[{"series_id":"M1","frequency":"monthly"}]},
                {("M1","2020-13"):{"2020-01-01":1.0}},[],
                generated_at_utc="2026-12-15T00:00:00Z")

if __name__=="__main__":
    unittest.main()
