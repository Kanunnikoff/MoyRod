import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/moyrod/scripts"))
import unittest
import os, proofdesk, parish, tempfile


class Desk(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        path = Path(t.name) / "project"
        parish.demo(path)
        self.book, _ = proofdesk.read_project(path)

    def test_reset(self):
        card = proofdesk.packet(self.book)["cards"][0]
        marks = {
            "version": 1,
            "marks": {card["key"]: {"note": "пример", "state": "checked"}},
        }
        self.assertEqual(
            proofdesk.packet(self.book, marks)["cards"][0]["mark"]["state"], "checked"
        )
        self.book.d["links"][0]["reason"] += "?"
        self.assertEqual(proofdesk.packet(self.book, marks)["stale"], 1)

    def test_safe(self):
        h = proofdesk.render({"cards": ["</script><script>bad()"]})
        self.assertNotIn("<script>bad()", h)

    @unittest.skipUnless(os.getenv("BROWSER_PATH"), "Нужен браузер")
    def test_click(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as p:
            b = p.chromium.launch(executable_path=os.environ["BROWSER_PATH"])
            tab = b.new_page(viewport=dict(width=390, height=800))
            tab.set_content(proofdesk.render(proofdesk.packet(self.book)))
            tab.locator("article select").first.select_option("checked")
            tab.locator("#filter").select_option("open")
            self.assertEqual(
                tab.locator("article:visible").count(), len(self.book.d["links"]) - 1
            )
            with tab.expect_download() as d:
                tab.locator("#save").click()
            obj = proofdesk.load(d.value.path())
            self.assertEqual(list(obj["marks"].values())[0]["state"], "checked")
            self.assertTrue(tab.evaluate("document.body.scrollWidth<=innerWidth"))
            b.close()
