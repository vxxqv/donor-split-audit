"""Check actual exported split rows and replay them with the published CLI."""

from collections import Counter
import csv
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from sklearn.model_selection import GroupKFold, KFold


HERE = Path(__file__).resolve().parent
FILES = {"row-wise": "blocked", "donor-grouped": "eligible"}
ROSTER = [f"V{visit}-D{donor:02d}" for visit in (1, 2, 3) for donor in range(1, 7)]


class SplitHandoffTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.output = Path(directory.name) / "splits"
        cls.export_command = [sys.executable, str(HERE / "make_assignments.py"), "--output-dir", str(cls.output)]
        subprocess.run(cls.export_command, check=True, capture_output=True, text=True)

    def read_assignments(self, method):
        with (self.output / f"{method}.tsv").open(encoding="utf-8", newline="") as source:
            reader = csv.DictReader(source, delimiter="\t")
            self.assertEqual(reader.fieldnames, "fold role study donor sample section cell label".split())
            return list(reader)

    def test_export_matches_split_indices_and_holds_each_row_out_once(self):
        groups = [cell.split("-")[1] for cell in ROSTER]
        references = {
            "row-wise": KFold(n_splits=3).split(ROSTER),
            "donor-grouped": GroupKFold(n_splits=3).split(ROSTER, groups=groups),
        }
        for method, folds in references.items():
            rows = self.read_assignments(method)
            self.assertEqual(len(rows), 54)
            self.assertEqual({row["study"] for row in rows}, {"synthetic-repeat"})
            test_rows = Counter(row["cell"] for row in rows if row["role"] == "test")
            self.assertEqual(test_rows, Counter(ROSTER))

            for fold, (train, test) in enumerate(folds, start=1):
                with self.subTest(method=method, fold=fold):
                    partitions = {
                        role: [row for row in rows if row["fold"] == f"fold-{fold}" and row["role"] == role]
                        for role in ("train", "test")
                    }
                    for role, indices in (("train", train), ("test", test)):
                        self.assertEqual([row["cell"] for row in partitions[role]], [ROSTER[i] for i in indices])
                        self.assertEqual([row["donor"] for row in partitions[role]], [groups[i] for i in indices])
                    train_donors = {row["donor"] for row in partitions["train"]}
                    test_donors = {row["donor"] for row in partitions["test"]}
                    expected = set(groups) if method == "row-wise" else set()
                    self.assertEqual(train_donors & test_donors, expected)

    def test_published_cli_reports_exact_witnesses_and_complete_coverage(self):
        self.assertEqual(version("donor-split-audit"), "0.3.0")
        self.assertEqual(version("scikit-learn"), "1.9.1")
        audit = [sys.executable, "-m", "donor_split_audit.cli"]
        for method, expected in FILES.items():
            with self.subTest(method=method), tempfile.TemporaryDirectory() as directory:
                assignment = self.output / f"{method}.tsv"
                receipt = Path(directory) / "receipt.json"
                args = [str(assignment), "--require", "donor", "--report", str(receipt)]
                result = subprocess.run([*audit, "audit", *args], capture_output=True, text=True)
                self.assertEqual(result.returncode, int(expected == "blocked"), result.stderr)
                report = json.loads(receipt.read_bytes())
                self.assertEqual(report["status"], expected)
                self.assertEqual(report["policy"]["required_levels"], ["donor"])
                self.assertEqual(set(report["folds"]), {"fold-1", "fold-2", "fold-3"})

                rows = self.read_assignments(method)
                for name, fold in report["folds"].items():
                    self.assertEqual(fold["status"], expected)
                    self.assertEqual(fold["levels"]["sample"]["crossing_keys"], 0)
                    donors = fold["levels"]["donor"]
                    lines = {role: {} for role in ("train", "test")}
                    for line, row in enumerate(rows, start=2):
                        if row["fold"] == name:
                            lines[row["role"]].setdefault(row["donor"], []).append(line)
                    for role, matches in lines.items():
                        self.assertEqual(donors["partitions"][role]["resolved_rows"], sum(map(len, matches.values())))
                        self.assertEqual(donors["partitions"][role]["unresolved_rows"], 0)
                    crossings = sorted(lines["train"].keys() & lines["test"].keys())
                    self.assertEqual(donors["crossing_keys"], 6 if method == "row-wise" else 0)
                    self.assertEqual(donors["crossings"], [
                        {"key": ["synthetic-repeat", donor], "witnesses": [
                            {"role": role, "first_line": matches[donor][0], "rows": len(matches[donor])}
                            for role, matches in lines.items()
                        ]}
                        for donor in crossings
                    ])
                verified = subprocess.run([*audit, "verify", str(assignment), "--report", str(receipt)],
                                          capture_output=True, text=True)
                self.assertEqual(verified.returncode, 0, verified.stderr)

    def test_existing_destination_is_preserved(self):
        original = {path.name: path.read_bytes() for path in self.output.iterdir()}
        result = subprocess.run(self.export_command, capture_output=True, text=True)
        self.assertEqual(result.returncode, 2)
        self.assertEqual({path.name: path.read_bytes() for path in self.output.iterdir()}, original)


if __name__ == "__main__":
    unittest.main()
