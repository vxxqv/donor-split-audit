"""Exercise shipped Donor Split Audit receipts in Chromium."""

from contextlib import ExitStack
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from playwright.sync_api import expect, sync_playwright


REPO = Path(__file__).resolve().parents[2]
SITE = REPO / "site"
EXAMPLES = REPO / "examples"


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *_args):
        pass


class ViewerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        stack = ExitStack()
        cls.addClassCleanup(stack.close)
        temp = Path(stack.enter_context(TemporaryDirectory()))
        cls.counts_receipt = temp / "counts-local.json"
        result = subprocess.run([
            sys.executable, "-B", "-c",
            "from donor_split_audit.cli import main; raise SystemExit(main())", "audit",
            str(EXAMPLES / "cross-study-assignments.tsv"), "--donor-crosswalk",
            str(EXAMPLES / "donor-crosswalk.tsv"), "--counts-only", "--report", str(cls.counts_receipt),
        ], env={**os.environ, "PYTHONPATH": str(REPO / "src")},
            capture_output=True, text=True, timeout=30)
        if result.returncode != 1 or not cls.counts_receipt.is_file():
            raise RuntimeError(f"Expected a blocked counts-only fixture: {result.stdout}{result.stderr}")
        handler = partial(QuietHandler, directory=str(SITE))
        server = stack.enter_context(ThreadingHTTPServer(("127.0.0.1", 0), handler))
        Thread(target=server.serve_forever, daemon=True).start()
        stack.callback(server.shutdown)
        cls.origin = f"http://127.0.0.1:{server.server_port}/"
        cls.browser = stack.enter_context(sync_playwright()).chromium.launch()
        stack.callback(cls.browser.close)

    def open_viewer(self, width, colors="none"):
        context = self.browser.new_context(
            viewport={"width": width, "height": 820},
            forced_colors=colors,
            reduced_motion="reduce",
        )
        self.addCleanup(context.close)
        context.set_default_timeout(10_000)

        def local_only(route):
            if route.request.url.startswith(self.origin):
                route.continue_()
            else:
                route.abort()

        requests = []
        context.route("**/*", local_only)
        context.on("request", lambda request: requests.append(request.url))
        page = context.new_page()
        self.assertTrue(page.goto(self.origin).ok)
        expect(page.locator("#viewer-source")).to_contain_text("Worked example")
        requests.clear()
        return page, requests

    def open_local(self, page, file):
        opener = page.get_by_role("button", name="Open local receipt")
        with page.expect_file_chooser() as event:
            opener.press("Enter")
        event.value.set_files(file)

    def assert_tab(self, page, label):
        selected = page.get_by_role("tab", name=label, exact=True, selected=True)
        expect(selected).to_be_focused()
        expect(selected).to_have_css("outline-style", "solid")
        expect(page.get_by_role("tabpanel", name=label, exact=True)).to_be_visible()
        self.assertEqual(page.get_by_role("tab", selected=True).count(), 1)
        return selected

    def check_layout(self, page, width):
        self.assertEqual(page.evaluate("document.documentElement.scrollWidth"), width)

    def test_legacy_sample_opens_locally_and_keyboard_skips_hidden_tab(self):
        page, requests = self.open_viewer(320, "active")
        self.open_local(page, {
            "name": "legacy-local.json",
            "mimeType": "application/json",
            "buffer": (SITE / "examples" / "report.json").read_bytes(),
        })
        expect(page.locator("#viewer-source")).to_have_text("Local receipt · legacy-local.json")
        expect(page.locator("#viewer-source")).to_have_attribute("aria-live", "polite")
        expect(page.locator("#report-mode")).to_have_text("Detailed")
        expect(page.get_by_role("tab", name="Linked donor", exact=True)).to_have_count(0)
        page.get_by_role("combobox", name="Fold").focus()
        page.keyboard.press("Tab")
        self.assert_tab(page, "Donor")
        page.keyboard.press("ArrowRight")
        self.assert_tab(page, "Sample")
        page.keyboard.press("End")
        self.assert_tab(page, "Cell")
        page.keyboard.press("ArrowRight")
        self.assert_tab(page, "Donor")
        self.check_layout(page, 320)
        self.assertEqual(page.url, self.origin)
        self.assertEqual(requests, [])

    def check_crosswalk_example(self, width, colors):
        page, requests = self.open_viewer(width, colors)
        example = page.get_by_role("button", name="Load cross-study example")
        example.press("Enter")
        expect(page.locator("#viewer-source")).to_contain_text("Cross-study example")
        expect(example).to_be_focused()
        expect(page.locator("#report-status")).to_have_text("Blocked")
        expect(page.locator("#required-levels")).to_have_text("Donor, Linked donor")
        fold = page.get_by_role("combobox", name="Fold")
        page.keyboard.press("Tab")
        expect(fold).to_be_focused()
        page.keyboard.press("Tab")
        selected = self.assert_tab(page, "Linked donor")
        if colors == "active":
            expect(selected).to_have_css("text-decoration-line", "underline")
        witness = page.locator("#witness-list")
        expect(witness).to_contain_text("donor-fixture-01")
        expect(witness).to_contain_text("TSV line 2")
        expect(witness).to_contain_text("TSV line 3")
        page.keyboard.press("ArrowLeft")
        self.assert_tab(page, "Donor")
        expect(page.locator("#level-status")).to_have_text("No crossing observed")
        page.keyboard.press("ArrowRight")
        self.assert_tab(page, "Linked donor")
        page.keyboard.press("Tab")
        expect(page.get_by_role("tabpanel", name="Linked donor")).to_be_focused()

        fold.select_option(label="unresolved")
        expect(page.locator("#level-status")).to_have_text("Incomplete")
        coverage = page.get_by_role("table", name="Partition coverage")
        for label, expected in (
            ("Rows with no donor ID", ["0", "1", "0"]),
            ("Rows without a crosswalk entry", ["0", "0", "1"]),
        ):
            row = coverage.get_by_role("row").filter(has_text=label)
            expect(row.get_by_role("cell")).to_have_text(expected)
        self.check_layout(page, width)
        self.assertEqual(requests, [self.origin + "examples/report-crosswalk.json"])

    def test_crosswalk_example_at_mobile_width_in_forced_colors(self):
        self.check_crosswalk_example(320, "active")

    def test_crosswalk_example_at_desktop_width(self):
        self.check_crosswalk_example(1280, "none")

    def test_counts_only_shows_aggregates_and_fingerprints_without_identities(self):
        page, requests = self.open_viewer(320)
        self.open_local(page, str(self.counts_receipt))
        expect(page.locator("#viewer-source")).to_have_text("Local receipt · counts-local.json")
        expect(page.locator("#report-mode")).to_have_text("Counts only")
        expect(page.get_by_role("tab", name="Linked donor", selected=True)).to_be_visible()
        expect(page.locator("#witness-note")).to_contain_text("Counts-only mode omits identity keys")
        expect(page.locator("#witness-list > li")).to_have_count(0)
        options = page.get_by_role("combobox", name="Fold").locator("option").all_text_contents()
        self.assertTrue(options and all(name.startswith("fold-") for name in options), options)
        page.get_by_text("Input fingerprints", exact=True).press("Enter")
        sha256 = json.loads(self.counts_receipt.read_bytes())["donor_crosswalk"]["sha256"]
        expect(page.get_by_text(sha256, exact=True)).to_be_visible()
        report = page.locator("#report")
        for private_field in ("donor-fixture-01", "linked-overlap", "cross-study-assignments.tsv", "donor-crosswalk.tsv"):
            expect(report).not_to_contain_text(private_field)
        self.check_layout(page, 320)
        self.assertEqual(page.url, self.origin)
        self.assertEqual(requests, [])
