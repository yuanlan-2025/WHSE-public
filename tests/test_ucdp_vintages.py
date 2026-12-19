import unittest
from whse.ucdp_vintages import compare_candidate_versions


class CandidateVintageDiffTests(unittest.TestCase):
    def test_added_removed_changed_and_unchanged_events(self):
        old = [
            {"id": 1, "date_end": "2026-09-01", "best": 2, "relid": "A"},
            {"id": 2, "date_end": "2026-09-02", "best": 1, "relid": "B"},
            {"id": 3, "date_end": "2026-09-03", "best": 4, "relid": "C"},
        ]
        new = [
            {"id": 1, "date_end": "2026-09-01", "best": 2, "relid": "A"},
            {"id": 2, "date_end": "2026-09-04", "best": 3, "relid": "B2"},
            {"id": 4, "date_end": "2026-09-05", "best": 1, "relid": "D"},
        ]
        result = compare_candidate_versions(old, new, "26.0.9", "26.0.10")
        self.assertEqual(result["common_event_count"], 2)
        self.assertEqual(result["unchanged_event_count"], 1)
        self.assertEqual(result["changed_event_count"], 1)
        self.assertEqual(result["added_event_ids"], ["4"])
        self.assertEqual(result["removed_event_ids"], ["3"])
        self.assertEqual(result["changed_fields"]["date_end"], 1)
        self.assertEqual(result["changed_fields"]["best"], 1)
        self.assertEqual(result["changed_fields"]["relid"], 1)

    def test_duplicate_ids_rejected(self):
        with self.assertRaisesRegex(ValueError, "duplicate"):
            compare_candidate_versions(
                [{"id": 1}, {"id": 1}], [{"id": 1}], "26.0.8", "26.0.9"
            )

    def test_missing_id_rejected(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            compare_candidate_versions([{}], [{"id": 1}], "26.0.8", "26.0.9")

    def test_same_version_rejected(self):
        with self.assertRaisesRegex(ValueError, "distinct"):
            compare_candidate_versions([{"id": 1}], [{"id": 1}], "26.0.9", "26.0.9")


if __name__ == "__main__":
    unittest.main()
