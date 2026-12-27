import sys, unittest, json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/moyrod/scripts"))

import tempfile, os, proofdesk, quality, international, mission, parish


class Final(unittest.TestCase):
    def test_whole(self):
        result = quality.check()
        self.assertGreater(result["preserved"], 10)
        self.assertGreater(result["sample"]["sources"], result["sample"]["people"])
        self.assertFalse(result["payments"])

    def test_library(self):
        for lang in international.LANG:
            html = international.library(lang)
            self.assertIn('"course":', html)
            self.assertIn('"gazetteer":', html)
            self.assertNotIn("FAILURE", html)

    @unittest.skipUnless(os.getenv("BROWSER_PATH"), "Chrome")
    def test_views(self):
        from playwright.sync_api import sync_playwright

        with tempfile.TemporaryDirectory() as d, sync_playwright() as api:
            folder = Path(d) / "sample"
            parish.demo(folder)
            book, _ = proofdesk.read_project(folder)
            browser = api.chromium.launch(executable_path=os.environ["BROWSER_PATH"])
            errors = []
            for lang in international.LANG:
                for width in (390, 1360):
                    page = browser.new_page(
                        offline=True, viewport=dict(width=width, height=860)
                    )
                    page.on("pageerror", lambda e: errors.append(str(e)))
                    page.set_default_timeout(3500)
                    page.set_content(international.desk(book, lang))
                    page.select_option("#group", international.terms(lang)["Люди"])
                    self.assertEqual(
                        page.locator("main details").count(), len(book.people)
                    )
                    self.assertTrue(
                        page.evaluate("document.body.scrollWidth<=innerWidth")
                    )
                    page.goto("about:blank")
                    page.set_content(proofdesk.render(proofdesk.packet(book), lang))
                    self.assertEqual(
                        page.locator("article").count(), len(book.d["links"])
                    )
                    self.assertTrue(
                        page.evaluate("document.body.scrollWidth<=innerWidth")
                    )
                    page.close()
            page = browser.new_page(offline=True)
            page.set_default_timeout(3500)
            page.set_content(international.library("ru"))
            page.select_option("#topic", "course")
            page.click("#go")
            self.assertEqual(page.inner_text("#copy"), page.inner_text("#source"))
            for source in mission.SELECTORS:
                page.set_content(
                    "<table><tr><td>Образцов</td></tr><tr hidden><td>Пропустить</td></tr></table>"
                )
                self.assertEqual(mission.visible_rows(page, source), ["Образцов"])
            self.assertFalse(errors)
            browser.close()
