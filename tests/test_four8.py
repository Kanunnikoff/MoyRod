import sys, unittest, json
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/moyrod/scripts"))

import international as lang, proofdesk, studio, parish, tempfile


class Languages(unittest.TestCase):
    def test_routes(self):
        for code in lang.LANG:
            names = set(" ".join(lang.LOCAL[code]["topics"]).split())
            self.assertFalse(set(studio.ROUTES) - names)

    def test_desk(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "demo"
            parish.demo(path)
            book, _ = proofdesk.read_project(path)
            book.d["title"] = "</script>Тест"
            for code in lang.LANG:
                doc = lang.desk(book, code)
                self.assertNotIn("</script>Тест", doc)
                self.assertIn(lang.terms(code)["Руководство"], doc)
                self.assertIn(
                    lang.terms(code)["Проверка родства"],
                    proofdesk.render(proofdesk.packet(book), code),
                )
