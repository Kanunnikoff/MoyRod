import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/moyrod/scripts"))
import unittest
import lookup


class Lookup(unittest.TestCase):
    def test_queries(self):
        a = lookup.routes(["Иванов", "Ивановъ"], "Тула", "полк", "987")
        self.assertEqual(len(a), 10)
        self.assertIn("last_name=", a[4]["url"])
        self.assertIn("987", a[2]["url"])

    def test_scope(self):
        doc = "<script>Орел</script><tr><td>Орёл</td><td>Ивановъ</td></tr><p>Иванов</p>"
        r = lookup.scan(doc.encode(), ".htm", ["Иванов"], "Орел")
        self.assertEqual([1], [x["row"] for x in r["hits"]])
        self.assertEqual(lookup.scan(b"", ".txt", ["x"])["state"], "unread")

    def test_redirect(self):
        for address in [
            "http://forum.vgd.ru/439/",
            "https://forum.vgd.ru@localhost/1/",
            "https://forum.vgd.ru/1/?a=remove",
        ]:
            with self.assertRaises(ValueError):
                lookup.page(address)

    def test_json(self):
        self.assertEqual(
            1,
            len(
                lookup.scan(b'{"entries":[{"family":"Test"}]}', ".json", ["test"])[
                    "hits"
                ]
            ),
        )
