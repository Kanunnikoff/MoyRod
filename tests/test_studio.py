import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1] / "skills/moyrod"
sys.path.insert(0, str(SKILL / "scripts"))

import contextlib
import io
import os
import re
import subprocess
from unittest.mock import patch
from zipfile import ZipFile

import book
import parish
import project
import strategy
import studio
import workspace

sys.path.insert(0, str(SKILL.parents[1]))
import package_skill as package


class StudioTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.root = self.base / "семья"
        with contextlib.redirect_stdout(io.StringIO()):
            project.start(self.root, "Автор")

    def test_routes(self):
        for key, name in studio.ROUTES.items():
            self.assertTrue((SKILL / "scripts" / (name + ".py")).is_file())
            with patch(
                "studio.subprocess.run", return_value=subprocess.CompletedProcess([], 4)
            ) as run:
                self.assertEqual(4, studio.main([key, "путь с пробелами"]))
                self.assertEqual(
                    run.call_args.args[0],
                    [
                        sys.executable,
                        str(studio.HERE / (name + ".py")),
                        "путь с пробелами",
                    ],
                )

    def test_guide(self):
        with contextlib.redirect_stdout(io.StringIO()) as stream:
            studio.guide("ancestry")
        self.assertEqual(
            stream.getvalue().strip(),
            (SKILL / "references/ancestry.md").read_text(encoding="utf8").strip(),
        )
        with self.assertRaises(ValueError):
            studio.guide("../SKILL")

    def test_status(self):
        before = (self.root / "family.json").read_bytes()
        with contextlib.redirect_stdout(io.StringIO()) as stream:
            self.assertEqual(0, studio.main(["status", str(self.root)]))
        self.assertIn("Карточек 1", stream.getvalue())
        self.assertEqual(before, (self.root / "family.json").read_bytes())
        self.assertFalse((self.root / workspace.HOME).exists())

    def test_home(self):
        b, _ = book.read_project(self.root)
        b.d["title"] = "<script>bad()</script>$office"
        html = studio.page(b, False)
        self.assertNotIn("<script>bad", html)
        self.assertIn("&lt;script&gt;bad()&lt;/script&gt;$office", html)
        self.assertIn("book.htm#person-P1", html)
        self.assertNotIn("dashboard.htm", html)
        self.assertIn("default-src 'none'", html)

    def test_snapshot(self):
        b, _ = book.read_project(self.root)
        path = self.root / workspace.HOME
        path.write_text(studio.page(b, False), encoding="utf8")
        studio.check_home(path)
        archive = workspace.snapshot(self.root, "edition")
        copy = self.base / "restored"
        workspace.restore(archive, copy)
        self.assertEqual(path.read_bytes(), (copy / workspace.HOME).read_bytes())

    def test_existing_home(self):
        path = self.root / workspace.HOME
        path.write_bytes(b"personal")
        with self.assertRaisesRegex(ValueError, "index.htm"):
            book.build(self.root)
        self.assertEqual(path.read_bytes(), b"personal")

    def test_gedcom_session(self):
        d = self.base / "demo"
        with contextlib.redirect_stdout(io.StringIO()):
            parish.demo(d)
        data = (d / "family.json").read_bytes()
        b, _ = book.read_project(d)
        path = self.base / "input.ged"
        path.write_bytes(
            """0 HEAD
1 GEDC
2 VERS 5.5.1
0 @I1@ INDI
1 NAME Антон Львович /Соколов/
1 BIRT
2 DATE 1908
0 @I2@ INDI
1 NAME Антон Львович /Соколов/
1 BIRT
2 DATE 1909
0 TRLR
""".encode("cp1251")
        )
        tasks, _ = strategy.discrepancies(b, path, "cp1251")
        self.assertTrue(any("рождение" in t["question"] for t in tasks.values()))
        self.assertTrue(any("тёзки" in t["question"] for t in tasks.values()))
        result = strategy.evaluate(b, tasks, minutes=40)
        self.assertLessEqual(sum(x["minutes"] for x in result["session"]), 40)
        self.assertTrue(any(t["id"] in tasks for t in result["queue"]))
        self.assertEqual(data, (d / "family.json").read_bytes())
        html = studio.page(b, True)
        self.assertIn('data-type="candidate"', html)
        self.assertIn('href="dashboard.htm"', html)
        self.assertEqual(len(b.people), html.count('class="person"'))

    def test_portable(self):
        out = self.base / "out"
        package.main(out)
        lite = (out / "MoyRod-Lite.md").read_text(encoding="utf8")
        self.assertIn("Не разыскивай", lite)
        self.assertIn("GEDCOM", lite)
        self.assertLess(len(lite.encode()), 16384)
        self.assertNotIn("](references/", lite)
        chapters = {f"references/{g}.md" for g in package.GUIDES}
        self.assertEqual(
            chapters,
            {
                str(x.relative_to(SKILL).as_posix())
                for x in (SKILL / "references").glob("*.md")
            },
        )
        for filename in ["MoyRod.zip", "MoyRod-Modules.zip"]:
            with ZipFile(out / filename) as z:
                self.assertIsNone(z.testzip())
                self.assertEqual(len(z.namelist()), len(set(z.namelist())))
                names = {n.removeprefix("moyrod/") for n in z.namelist()}
                self.assertTrue(chapters <= names)
                self.assertIn("LICENSE", names)
                self.assertNotIn("family.json", names)
                self.assertEqual(filename == "MoyRod.zip", "scripts/studio.py" in names)
                for item in chapters | {"SKILL.md"}:
                    for link in re.findall(
                        r"\]\(([^)]+)\)", (SKILL / item).read_text(encoding="utf8")
                    ):
                        if not link.startswith(("http", "#")):
                            resource = (SKILL / item).parent / link.split("#")[0]
                            self.assertIn(
                                resource.resolve()
                                .relative_to(SKILL.resolve())
                                .as_posix(),
                                names,
                            )

    @unittest.skipUnless(
        os.getenv("BROWSER_PATH"), "Укажите BROWSER_PATH для проверки экрана"
    )
    def test_interaction(self):
        from playwright.sync_api import sync_playwright

        folder = self.base / "demo"
        with contextlib.redirect_stdout(io.StringIO()):
            parish.demo(folder)
        b, _ = book.read_project(folder)
        with sync_playwright() as tools:
            browser = tools.chromium.launch(executable_path=os.environ["BROWSER_PATH"])
            for width in (390, 1360):
                with self.subTest(width=width):
                    tab = browser.new_page(
                        offline=True, viewport={"width": width, "height": 844}
                    )
                    tab.set_content(studio.page(b, True))
                    self.assertLessEqual(
                        tab.evaluate("document.body.scrollWidth"), width
                    )
                    first = tab.locator("article:visible").count()
                    tab.select_option("#when", "")
                    self.assertGreater(tab.locator("article:visible").count(), first)
                    tab.select_option("#group", "candidate")
                    self.assertEqual(tab.locator(".person:visible").count(), 1)
                    tab.fill("#name", "нет такого имени")
                    self.assertTrue(tab.locator("#family [role=status]").is_visible())
                    tab.click('[href="#review"]')
                    self.assertTrue(tab.locator("#review[open]").is_visible())
                    tab.close()
            browser.close()
