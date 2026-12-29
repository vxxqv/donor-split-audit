from contextlib import redirect_stdout, redirect_stderr
from io import StringIO
import json
from pathlib import Path
import unittest

from donor_split_audit.cli import main

EX = Path(__file__).resolve().parents[1] / "examples"


class SummaryCommandTest(unittest.TestCase):
    def invoke(self, filename, code, *options):
        with redirect_stdout(StringIO()) as out, redirect_stderr(StringIO()):
            self.assertEqual(main(["summary", str(EX / filename), *options]), code)
        return out.getvalue()

    def test_suppresses_labels_and_paths(self):
        for fmt in ("json", "markdown"):
            report = self.invoke("review.tsv", 1, "--format", fmt)
            for value in ("private-fold", "person-one", "hidden-label", "review.tsv",
                          "project-x", "sha256", "unit-a"):
                self.assertNotIn(value, report)
        self.assertIn("| donor | yes | 1 | 1 | 1 | 1 |", report)

    def test_policy_and_invalid_input(self):
        result = json.loads(self.invoke("review.tsv", 0, "--require", "sample"))
        self.assertEqual(result["status"], "eligible")
        self.assertFalse(result["levels"]["donor"]["required"])
        self.assertEqual(self.invoke("missing.tsv", 2), "")

    def test_fold_headings(self):
        self.assertIn("1 fold /", self.invoke("grouped.tsv", 0, "--format", "markdown"))
        self.assertIn("2 folds /", self.invoke("review.tsv", 1, "--format", "markdown"))

    def test_defaults_with_crosswalk(self):
        result = json.loads(self.invoke("cross-study-assignments.tsv", 1, "--donor-crosswalk",
                                        str(EX / "donor-crosswalk.tsv")))
        self.assertTrue(result["levels"]["linked_donor"]["required"])
        self.assertTrue(result["levels"]["donor"]["required"])
