from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from donor_split_audit.cli import main
from donor_split_audit.core import AuditError, Policy
from donor_split_audit.exports import build_locator, build_receipt, read_donor_crosswalk


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"
ASSIGNMENTS = EXAMPLES / "cross-study-assignments.tsv"
CROSSWALK = EXAMPLES / "donor-crosswalk.tsv"
LINKED_POLICY = Policy(("donor", "linked_donor"))


def invoke(*args):
    output, error = StringIO(), StringIO()
    with redirect_stdout(output), redirect_stderr(error):
        status = main([str(arg) for arg in args])
    return status, output.getvalue(), error.getvalue()


class CrosswalkTest(unittest.TestCase):
    def test_crosswalk_adds_a_linked_level_and_preserves_local_levels(self):
        plain = build_receipt(ASSIGNMENTS, Policy())
        report = build_receipt(ASSIGNMENTS, LINKED_POLICY, donor_crosswalk=CROSSWALK)
        self.assertEqual(plain["format_version"], 1)
        self.assertEqual(report["format_version"], 2)
        self.assertEqual(report["donor_crosswalk"], {
            "sha256": sha256(CROSSWALK.read_bytes()).hexdigest(),
            "bytes": CROSSWALK.stat().st_size,
            "entries": 4,
        })
        for fold, old in plain["folds"].items():
            for level in ("donor", "sample", "section", "cell"):
                self.assertEqual(report["folds"][fold]["levels"][level], old["levels"][level])
        linked = report["folds"]["linked-overlap"]
        self.assertEqual(plain["folds"]["linked-overlap"]["status"], "eligible")
        self.assertEqual(linked["status"], "blocked")
        self.assertEqual(linked["levels"]["linked_donor"]["crossings"], [{
            "key": ["donor-fixture-01"],
            "witnesses": [
                {"role": "train", "first_line": 2, "rows": 1},
                {"role": "test", "first_line": 3, "rows": 1},
            ],
        }])
        self.assertEqual(report["folds"]["independent"]["status"], "eligible")
        self.assertEqual(report["folds"]["unresolved"]["status"], "incomplete")
        self.assertEqual(report["folds"]["local-overlap"]["status"], "blocked")
        coverage = report["folds"]["unresolved"]["levels"]["linked_donor"]["partitions"]
        self.assertEqual((coverage["validation"]["missing_donor_rows"], coverage["validation"]["unmapped_donor_rows"]), (1, 0))
        self.assertEqual((coverage["test"]["missing_donor_rows"], coverage["test"]["unmapped_donor_rows"]), (0, 1))

    def test_crosswalk_records_aggregate_resolution_without_detail_keys(self):
        report = build_receipt(ASSIGNMENTS, LINKED_POLICY, counts_only=True, donor_crosswalk=CROSSWALK)
        serialized = json.dumps(report)
        for literal in ("donor-fixture-01", "local-007", "study-a", "cross-study-assignments.tsv", "donor-crosswalk.tsv"):
            with self.subTest(literal=literal):
                self.assertNotIn(literal, serialized)
        locations = build_locator(ASSIGNMENTS, LINKED_POLICY, from_line=2, max_rows=2, donor_crosswalk=CROSSWALK)
        self.assertEqual(locations["unresolved_rows"], 4)
        self.assertEqual(locations["unresolved_by_level"], {"donor": 1, "linked_donor": 4})
        self.assertEqual(locations["locations"], [
            {"line": 7, "missing_fields": {"donor": ["donor"], "linked_donor": ["donor"]}},
            {"line": 8, "missing_fields": {"linked_donor": ["donor_crosswalk_entry"]}},
        ])
        self.assertEqual(locations["next_from_line"], 9)
        self.assertNotIn("not-linked", json.dumps(locations))

    def test_cli_requires_the_original_mapping_for_replay(self):
        with TemporaryDirectory() as directory:
            folder = Path(directory)
            report = folder / "result.json"
            status, _, error = invoke(
                "audit", ASSIGNMENTS, "--report", report, "--donor-crosswalk", CROSSWALK,
            )
            self.assertEqual(status, 1, error)
            self.assertEqual(json.loads(report.read_text(encoding="utf-8"))["policy"]["required_levels"], [
                "donor", "linked_donor",
            ])
            self.assertEqual(invoke("verify", ASSIGNMENTS, "--report", report)[0], 2)
            self.assertEqual(invoke("verify", ASSIGNMENTS, "--report", report, "--donor-crosswalk", CROSSWALK)[0], 0)
            renamed = folder / "same-bytes.tsv"
            renamed.write_bytes(CROSSWALK.read_bytes())
            self.assertEqual(invoke("verify", ASSIGNMENTS, "--report", report, "--donor-crosswalk", renamed)[0], 0)
            reordered = CROSSWALK.read_bytes().splitlines(keepends=True)
            renamed.write_bytes(b"".join([reordered[0], *reversed(reordered[1:])]))
            self.assertEqual(invoke("verify", ASSIGNMENTS, "--report", report, "--donor-crosswalk", renamed)[0], 2)
            self.assertEqual(invoke("audit", ASSIGNMENTS, "--report", renamed, "--donor-crosswalk", renamed)[0], 2)
            self.assertEqual(invoke("audit", ASSIGNMENTS, "--report", report, "--require", "linked_donor")[0], 2)

    def test_reader_rejects_ambiguous_or_invalid_crosswalk_rows(self):
        with TemporaryDirectory() as directory:
            crosswalk = Path(directory) / "aliases.tsv"
            for raw in (
                b"",
                b"study\tdonor\tcanonical_donor\nstudy-a\t007\tp01\nstudy-a\t007\tp01\n",
                b"study\tdonor\tcanonical_donor\nstudy-a\t007\tp01\nstudy-a\t007\tp02\n",
                b"study\tdonor\tcanonical_donor\nstudy-a\t\tp01\n",
                b"study\tdonor\tunknown\nstudy-a\t007\tp01\n",
                b"study\tdonor\tcanonical_donor\nstudy-a\t007\t\xff\n",
            ):
                with self.subTest(raw=raw):
                    crosswalk.write_bytes(raw)
                    with self.assertRaises(AuditError):
                        read_donor_crosswalk(crosswalk)
            crosswalk.write_bytes(b"\xef\xbb\xbfcanonical_donor\tdonor\tstudy\r\np01\t007\tstudy-a")
            links, _ = read_donor_crosswalk(crosswalk)
            self.assertEqual(links, {("study-a", "007"): "p01"})
