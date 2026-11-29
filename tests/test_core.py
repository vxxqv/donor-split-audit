import unittest

from donor_split_audit.core import AuditError, Policy, SplitRow, audit


def row(line, role, donor, sample, cell, *, study="a", fold="demo", section="", label=""):
    return SplitRow(line, fold, role, study, donor, sample, section, cell, label)


class SplitAuditTests(unittest.TestCase):
    def test_shared_donor_with_distinct_samples_produces_first_row_witnesses(self):
        result = audit([
            row(2, "train", "donor-1", "a", "c1"),
            row(3, "train", "donor-2", "b", "c1"),
            row(4, "train", "donor-1", "a", "c1"),
            row(5, "validation", "donor-3", "c", "c1"),
            row(6, "test", "donor-1", "d", "c1"),
        ], Policy())
        levels = result["folds"]["demo"]["levels"]
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(levels["donor"]["crossings"], [{
            "key": ["a", "donor-1"],
            "witnesses": [
                {"role": "train", "first_line": 2, "rows": 2},
                {"role": "test", "first_line": 6, "rows": 1},
            ],
        }])
        self.assertEqual(levels["sample"]["crossing_keys"], 0)
        self.assertEqual(levels["cell"]["crossing_keys"], 0)
        self.assertEqual(levels["cell"]["partitions"]["train"]["additional_rows_for_repeated_keys"], 1)

    def test_roles_checked_within_fold_and_keys_include_declared_study(self):
        result = audit([
            row(2, "train", "d1", "s1", "c1", fold="first"),
            row(3, "test", "d1", "s1", "c1", study="other", fold="first"),
            row(4, "test", "d1", "s1", "c1", fold="second"),
            row(5, "train", "d2", "s2", "c2", fold="second"),
        ], Policy(("donor", "sample", "cell")))
        self.assertEqual(result["status"], "eligible")
        self.assertEqual(list(result["folds"]), ["first", "second"])

    def test_unresolved_donor_is_incomplete_but_other_keys_remain_resolved(self):
        result = audit([
            row(2, "train", "", "s1", "c1"),
            row(3, "validation", "", "s2", "c2"),
            row(4, "test", "", "s3", "c3"),
        ], Policy())
        states = result["folds"]["demo"]["levels"]
        self.assertEqual(result["status"], "incomplete")
        self.assertEqual(states["donor"]["crossings"], [])
        self.assertEqual(states["donor"]["partitions"]["test"]["unresolved_rows"], 1)
        self.assertEqual(states["cell"]["status"], "no_crossing_observed")

    def test_required_level_changes_gate_but_not_other_evidence(self):
        rows = [
            row(2, "train", "d1", "s1", "c1", section="slice"),
            row(3, "validation", "d2", "s2", "c2", section="slice"),
            row(4, "test", "d1", "s1", "c3", section="slice"),
        ]
        result = audit(rows, Policy(("cell",)))
        findings = result["folds"]["demo"]["levels"]
        self.assertEqual(result["status"], "eligible")
        self.assertEqual(findings["section"]["crossings"][0]["key"], ["a", "s1", "slice"])
        self.assertEqual(audit(rows, Policy(("section",)))["status"], "blocked")

    def test_cell_scope_changes_the_meaning_of_reused_cell_labels(self):
        rows = [
            row(2, "train", "d1", "s1", "cell", section="one"),
            row(3, "test", "d2", "s1", "cell", section="two"),
        ]
        self.assertEqual(audit(rows, Policy(("cell",), "section"))["status"], "eligible")
        self.assertEqual(audit(rows, Policy(("cell",), "sample"))["status"], "blocked")
        self.assertEqual(audit(rows, Policy(("cell",), "study"))["status"], "blocked")

    def test_validation_and_test_can_cross_even_without_train_in_key(self):
        result = audit([
            row(2, "train", "d1", "s1", "c1"),
            row(3, "validation", "d2", "s2", "c2"),
            row(4, "test", "d2", "s3", "c3"),
        ], Policy())
        witness = result["folds"]["demo"]["levels"]["donor"]["crossings"][0]["witnesses"]
        self.assertEqual([item["role"] for item in witness], ["validation", "test"])

    def test_labels_are_separate_and_removed_from_count_only_results(self):
        rows = [
            row(2, "train", "d1", "s1", "c1", fold="internal", label="label-a"),
            row(3, "test", "d2", "s2", "c2", fold="internal", label="label-b"),
        ]
        detail = audit(rows, Policy())
        self.assertEqual(detail["status"], "eligible")
        self.assertEqual(detail["folds"]["internal"]["partitions"]["test"]["label_row_counts"], {"label-b": 1})
        count = audit(rows, Policy(), counts_only=True)
        self.assertEqual(list(count["folds"]), ["fold-1"])
        self.assertNotIn("crossings", count["folds"]["fold-1"]["levels"]["donor"])
        self.assertNotIn("label_row_counts", count["folds"]["fold-1"]["partitions"]["test"])

    def test_empty_inputs_and_missing_required_partition_are_errors(self):
        with self.assertRaisesRegex(AuditError, "no split assignments"):
            audit([], Policy())
        with self.assertRaisesRegex(AuditError, "one train row and one test"):
            audit([row(2, "train", "d1", "s1", "c1")], Policy())
        with self.assertRaisesRegex(AuditError, "must be unique"):
            Policy(("donor", "donor"))
