import os, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/moyrod/scripts"))
import book, parish, landscape, profiles


class Profiles(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name) / "test"
        parish.demo(self.folder)
        self.b, _ = book.read_project(self.folder)
        self.row = self.b.d["media"][0]
        self.row.update(feature="signature", identified=True, category="record")
        self.b.people["P3"]["profile"] = [
            dict(
                section="Награды",
                category="record",
                text="Тестовая награда",
                refs=["S1"],
            )
        ]

    def test_require_provenance(self):
        profiles.verify(self.b)
        for field, invalid in (
            ("identified", False),
            ("cleared", False),
            ("people", ["P2", "P3"]),
            ("refs", ["S4"]),
            ("feature", "unknown"),
        ):
            good = self.row[field]
            self.row[field] = invalid
            with self.assertRaises(ValueError):
                profiles.verify(self.b)
            self.row[field] = good

    def test_privacy(self):
        self.b.abridged = True
        self.assertFalse(profiles.details(self.b, "P3"))
        self.assertNotIn(
            "Тестовая награда",
            self.b.portrait("P3") if hasattr(self.b, "branches") else self.b.html(),
        )

    def test_areas(self):
        points, _, _ = landscape.layout([(65, 179), (64, -179), (64, -179)])
        self.assertLess(abs(points[0][0] - points[1][0]), 951)
        self.assertEqual(points[1][:2], points[2][:2])
        self.assertNotEqual(points[1][2:], points[2][2:])
        self.assertEqual(landscape.diagram({}, [], "x"), "")
        sites = self.b.study.places
        r = dict(a="L1", b="L2", category="lead")
        self.b.profile_rows = ({"P3": [dict(place=k) for k in sites]}, {"P3": [r]})
        self.assertNotIn("rotate(", profiles.geography(self.b, ["P3"], "check"))
        r["category"] = "record"
        self.assertIn("rotate(", profiles.geography(self.b, ["P3"], "check"))

    @unittest.skipUnless(os.getenv("BROWSER_PATH"), "Chrome")
    def test_browser(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as api:
            browser = api.chromium.launch(executable_path=os.environ["BROWSER_PATH"])
            page = browser.new_page(offline=True, viewport=dict(width=1260, height=900))
            errors = []
            page.on("pageerror", lambda ex: errors.append(str(ex)))
            page.set_content(self.b.html())
            self.assertEqual(page.evaluate("audit()"), [])
            def check_selection(edges):
                # Проверяем каждый экземпляр связи на всех листах и обе её стороны.
                active = page.locator(".tree .mr-line").evaluate_all(
                    "els=>els.map(x=>x.dataset.parent+'-'+x.dataset.child)"
                )
                self.assertEqual(set(active), edges)
                self.assertFalse(page.locator(".tree .dash.mr-line").count())
                cards = page.locator(".tree .mr-ancestor").evaluate_all(
                    "els=>els.map(x=>x.dataset.pid)"
                )
                self.assertEqual(set(cards), {e.split("-")[0] for e in edges})
                for edge in edges:
                    parent, child = edge.split("-")
                    selector = f"[data-parent={parent}][data-child={child}]"
                    self.assertEqual(page.locator(selector + ":not(.mr-line)").count(), 0)

            root = page.locator(".card[data-pid=P1]").first
            root.hover()
            check_selection({"P2-P1", "P3-P1", "P4-P2", "P5-P2", "P6-P3", "P7-P3"})
            page.mouse.move(0, 0)
            check_selection(set())
            node = page.locator(".card[data-pid=P2]").first
            node.focus()
            check_selection({"P4-P2", "P5-P2"})
            node.blur()
            check_selection(set())
            page.locator(".card[data-pid=P4]").first.hover()
            check_selection(set())
            self.assertTrue(
                page.locator("#person-P3 [data-preview] img").evaluate(
                    "e=>e.naturalWidth>0"
                )
            )
            self.assertIn("Тестовая награда", page.locator("#person-P3").inner_text())
            self.assertTrue(page.locator("#mr-world svg").count())
            self.assertEqual(errors, [])
            browser.close()
