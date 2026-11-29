import contextlib
from hashlib import sha256
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from donor_split_audit.cli import main
from donor_split_audit.core import AuditError, Policy
from donor_split_audit.exports import build_receipt

HEADER = "fold\trole\tstudy\tdonor\tsample\tsection\tcell\tlabel"
TRAIN = "D\ttrain\ta\td1\ts1\t\tc1\talpha"
TEST = "D\ttest\ta\td1\ts2\t\tc2\tbeta"


class ReceiptTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.source = Path(directory.name) / "private-export.tsv"
        self.report = Path(directory.name) / "receipt.json"
        self.payload = ("\ufeff" + "\r\n".join([HEADER, TRAIN, TEST])).encode()
        self.source.write_bytes(self.payload)

    def run_cli(self, command, *options):
        output, errors = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            code = main([command, str(self.source), "--report", str(self.report), *options])
        return code, output.getvalue(), errors.getvalue()

    def test_blocked_receipt_has_exact_hash_and_replays(self):
        self.assertEqual(self.run_cli("audit")[0], 1)
        receipt = json.loads(self.report.read_bytes())
        self.assertEqual(receipt["source"], {
            "filename": self.source.name, "bytes": len(self.payload), "sha256": sha256(self.payload).hexdigest(),
        })
        self.assertEqual(self.run_cli("verify")[0], 0)
        self.source.write_bytes(self.payload + b"\r\n")
        self.assertEqual(self.run_cli("verify")[0], 2)

    def test_count_only_receipt_hides_inputs_and_witnesses(self):
        self.assertEqual(self.run_cli("audit", "--counts-only")[0], 1)
        text = self.report.read_text(encoding="utf-8")
        for secret in ("private-export", '"d1"', '"D"', "alpha", "beta", "first_line"):
            self.assertNotIn(secret, text)
        self.assertEqual(self.run_cli("verify")[0], 0)

    def test_verifier_rejects_changed_evidence_and_invalid_receipts(self):
        self.assertEqual(self.run_cli("audit")[0], 1)
        tampered = self.report.read_text(encoding="utf-8").replace('"blocked"', '"eligible"')
        self.report.write_text(tampered, encoding="utf-8")
        self.assertEqual(self.run_cli("verify")[0], 2)
        for invalid in (b"{}", b"null", b"\xff", b"broken", b'{"policy": {"required_levels": "donor"}}'):
            with self.subTest(invalid=invalid):
                self.report.write_bytes(invalid)
                self.assertEqual(self.run_cli("verify")[0], 2)

    def test_wrong_fields_bad_roles_and_invalid_encoding_leave_existing_receipt(self):
        self.report.write_text("keep", encoding="utf-8")
        for invalid in (b"fold\n", self.payload + b"\r\n\xff", self.payload.replace(b"\ttest\t", b"\tother\t"),
                        self.payload.replace(b"\td1\t", b"\t   \t")):
            with self.subTest(invalid=invalid):
                self.source.write_bytes(invalid)
                self.assertEqual(self.run_cli("audit")[0], 2)
                self.assertEqual(self.report.read_text(encoding="utf-8"), "keep")

    def test_header_can_be_reordered(self):
        fields = [item.split("\t") for item in (HEADER, TRAIN, TEST)]
        self.source.write_text("\n".join("\t".join(reversed(item)) for item in fields), encoding="utf-8")
        self.assertEqual(self.run_cli("audit")[0], 1)
        self.assertEqual(self.run_cli("verify")[0], 0)

    def test_directory_or_self_as_output_fails_without_altering_input(self):
        self.report = self.source
        self.assertEqual(self.run_cli("audit")[0], 2)
        self.assertEqual(self.source.read_bytes(), self.payload)
        self.report = self.source.parent
        self.assertEqual(self.run_cli("audit")[0], 2)

    def test_documented_limits_can_reject_oversized_metadata(self):
        with patch("donor_split_audit.exports.MAX_BYTES", 4):
            with self.assertRaisesRegex(AuditError, "exceeds"):
                build_receipt(self.source, Policy())
        with patch("donor_split_audit.exports.MAX_RECORDS", 1):
            with self.assertRaisesRegex(AuditError, "data rows"):
                build_receipt(self.source, Policy())
        with patch("donor_split_audit.exports.MAX_LINE", 16):
            with self.assertRaisesRegex(AuditError, "line 1"):
                build_receipt(self.source, Policy())
