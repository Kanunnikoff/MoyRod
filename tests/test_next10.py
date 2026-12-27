import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/moyrod/scripts"))
import unittest
import mission, parish, tempfile, os
from playwright.sync_api import sync_playwright
from studio import page
from deskio import emit


class Unified(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        path = Path(t.name) / "case"
        parish.demo(path)
        self.path = path
        self.book, _ = mission.read_project(path)
        self.report = mission.start(
            self.book, dict(place="Тула", names=["Ветров"], year=1901, event="birth")
        )

    def test_repeated(self):
        for label in ("a", "b"):
            mission.inspect(self.report, "Вѣтровъ Тула".encode(), label, ".txt")
        self.assertEqual(len(self.report["scans"]), 1)
        self.assertEqual(len(self.report["scans"][0]["hits"]), 1)

    def test_revision(self):
        self.book.d["title"] += "!"
        with self.assertRaises(ValueError):
            mission.resume(self.book, self.report)

    def test_network_scope(self):
        def fake(url):
            self.assertNotIn("%D0%92", url)
            return {
                "response": {
                    "numFound": 5,
                    "docs": [{"identifier": "1", "title": "one"}],
                }
            }

        mission.online_catalog(self.report, "ia", fake)
        self.assertEqual(5, self.report["scans"][0]["total"])
        self.assertEqual("index", self.report["scans"][0]["state"])

    def test_empty(self):
        mission.inspect(self.report, b"", "empty", ".txt")
        self.assertEqual(self.report["scans"][0]["state"], "unread")

    @unittest.skipUnless(os.getenv("BROWSER_PATH"), "Chrome")
    def test_page(self):
        mission.inspect(self.report, "Ветров Тула".encode(), "test.csv", ".csv")
        f = self.path / "review.json"
        emit(self.report, f)
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.environ["BROWSER_PATH"])
            for width in [390, 1360]:
                tab = browser.new_page(
                    offline=True, viewport={"width": width, "height": 820}
                )
                tab.set_content(page(self.book, False))
                tab.select_option("#scope", "Источники")
                self.assertGreater(tab.locator("#found details").count(), 0)
                tab.locator("#research-log summary").click()
                tab.set_input_files("#openRun", str(f))
                tab.wait_for_selector("#runRows li", timeout=3500)
                self.assertIn("test.csv", tab.locator("#runRows").inner_text())
                self.assertLessEqual(tab.evaluate("document.body.scrollWidth"), width)
                tab.close()
            browser.close()

    def test_visible_index(self):
        data = ["Иван Ветров", "Другой человек"]
        for _ in range(2):
            mission.scan_rows(self.report, "fs", data)
        self.assertEqual(len(self.report["scans"]), 1)
        self.assertEqual(self.report["scans"][0]["hits"][0]["row"], 1)
        self.assertNotIn("Иван", str(self.report["scans"]))
        with self.assertRaises(ValueError):
            mission.scan_rows(self.report, "ww1", [])
