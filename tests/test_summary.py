from pathlib import Path
import unittest

from donor_split_audit.core import Policy
from donor_split_audit.summary import build_summary

EX = Path(__file__).resolve().parents[1] / "examples"


class SummaryTest(unittest.TestCase):
    def test_standard_example(self):
        result = build_summary(EX / "assignments.tsv", Policy())
        self.assertEqual(result["fold_statuses"], {"eligible": 1, "incomplete": 1, "blocked": 2})
        self.assertEqual(result["partitions"]["train"]["rows"], 7)
        self.assertEqual(result["partitions"]["validation"]["folds_present"], 3)
        self.assertEqual(result["levels"]["section"]["unresolved_rows"], 12)

    def test_missing_and_crossing_in_same_fold(self):
        result = build_summary(EX / "review.tsv", Policy())
        self.assertEqual(result["fold_statuses"]["incomplete"], 0)
        self.assertEqual(result["levels"]["donor"], {
            "required": True, "folds_with_crossings": 1, "folds_with_unresolved": 1,
            "crossing_key_instances": 1, "unresolved_rows": 1,
        })

    def test_scope_controls_required_levels(self):
        path = EX / "grouped.tsv"
        self.assertEqual(build_summary(path, Policy(("cell",)))["status"], "eligible")
        result = build_summary(path, Policy(("cell",), "study"))
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(result["partitions"]["validation"]["folds_present"], 0)

    def test_linked_identity_counts(self):
        result = build_summary(EX / "cross-study-assignments.tsv", Policy(("linked_donor",)),
                               donor_crosswalk=EX / "donor-crosswalk.tsv")
        self.assertEqual(result["levels"]["linked_donor"]["unresolved_rows"], 4)
        self.assertFalse(result["levels"]["donor"]["required"])
