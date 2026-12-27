"""Проверки на вымышленных документах. Никакие семейные данные не требуются."""

import os
import shutil
import sys
import tempfile
import unittest
from importlib.util import find_spec
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageOps

ROOT = Path(__file__).resolve().parents[1] / "skills/empire-ussr-genealogy"
sys.path.insert(0, str(ROOT / "scripts"))
from book import Book
from plates import Collection, read, region, sha, tilt, variants, write
from project import start
from reading import (
    FIELDS,
    add_pass,
    handwritten,
    modern,
    recognize,
    score,
    suggest,
    validate_line,
    xml_lines,
)
from scans import index, review, run, sample, transfer
from workspace import begin

NOTE = ROOT / "assets/note.png"
BOX = [0.07, 0.42, 0.64, 0.12]


def spread():
    # Два начертания от руки условны. Фон, сгиб, зачёркивание и утрата
    # проверяют сохранность исходных пикселей, а не точность чтения почерка.
    with Image.open(NOTE) as note:
        pale = ImageOps.colorize(note.convert("L"), "#a79370", "#f5deb3")
        leaf = Image.blend(pale, ImageOps.mirror(pale), 0.18)
    page = Image.new("RGB", (2000, 720), "#eadbb0")
    page.paste(leaf)
    page.paste(leaf, (1000, 0))
    pen = ImageDraw.Draw(page)
    pen.rectangle((978, 0, 1010, 719), fill="#a08d62")
    pen.rectangle((280, 265, 350, 355), fill="#eadbb0")
    pen.line((65, 507, 700, 520), fill="#655744", width=6)
    for start_x, slope in ((120, 18), (1150, -7)):
        for offset in range(0, 400, 60):
            x = start_x + offset
            pen.line(
                [
                    (x, 680),
                    (x + slope, 631),
                    (x + 23, 674),
                    (x + 32 + slope, 638),
                    (x + 42, 678),
                    (x + 60, 680),
                ],
                fill="#63402b",
                width=3,
            )
    return page.rotate(4, expand=True, fillcolor="white")


class Scans(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "case"
        start(self.root, "Условная семья")
        self.c = Collection(self.root)
        self.file = self.c.root / "page001.png"
        shutil.copy(NOTE, self.file)
        self.key = self.c.scan()["queue"][0]
        self.row, self.im = self.c.load(self.key)
        self.line = {
            "box": BOX,
            "literal": "Ветрова Нина Павловна",
            "reviewed": True,
            "mentions": [{"role": "Учительница", "name": "Нина", "person": "P3"}],
        }
        self.v = {
            "id": self.key,
            "source": "S2",
            "title": "Список",
            "total": 5,
            "roles": ["Фамилия", "Должность"],
            "frame": {
                "n": 4,
                "status": "read",
                "section": "Учителя",
                "leaf": "Л. 2",
                "roles": ["Фамилия", "Должность"],
                "result": "Проверена строка",
            },
            "lines": [self.line],
        }

    def test_gaps_duplicates_and_replacement(self):
        shutil.copy(NOTE, self.c.root / "page003.png")
        self.im.resize((500, 315)).save(self.c.root / "small.png")
        (self.c.root / "broken.jpg").write_bytes(b"bad")
        r = self.c.scan()
        self.assertEqual(r["frames"], 2)
        self.assertEqual(r["gaps"][0][1:], [2, 2])
        self.assertEqual(r["duplicates"], ["page003.png"])
        self.assertEqual(r["incomplete"], ["broken.jpg"])
        self.assertEqual(r["similar"][0][-1], self.key)
        self.file.write_bytes(b"replaced")
        with self.assertRaises(ValueError):
            self.c.load(self.key)

    def test_resume_series(self):
        pages = [Image.new("L", (48, 32), n) for n in range(187)]
        pages[0].save(self.c.root / "book.tiff", save_all=True, append_images=pages[1:])
        self.assertEqual(self.c.scan(30)["frames"], 31)
        c = Collection(self.root)
        self.assertEqual(c.scan()["frames"], 188)
        self.assertEqual(c.scan()["statuses"], {"pending": 188})
        self.assertEqual(
            c.load(c.files["book.tiff"]["frames"][-1])[1].getpixel((0, 0)), (186,) * 3
        )

    @unittest.skipUnless(find_spec("pypdfium2"), "Дополнение для PDF")
    def test_pdf(self):
        self.im.resize((120, 60)).save(
            self.c.root / "book.pdf",
            save_all=True,
            append_images=[self.im.resize((80, 60))],
        )
        self.assertEqual(self.c.scan()["frames"], 3)
        self.assertEqual(
            self.c.load(self.c.files["book.pdf"]["frames"][1])[0]["page"], 2
        )

    def test_no_symlink(self):
        (self.c.root / "fake.png").symlink_to(self.file)
        with self.assertRaises(ValueError):
            self.c.scan()
        with self.assertRaises(ValueError):
            self.c.path("../other")

    def test_split_gray_light_zoom(self):
        before = sha(self.file)
        views = dict(variants(spread(), box=[0.1, 0.3, 0.3, 0.25], split=True, zoom=2))
        self.assertEqual(len(views), 14)
        self.assertEqual(views["right-light"].mode, "L")
        self.assertEqual(sha(self.file), before)
        with self.assertRaises(ValueError):
            region(self.im.size, [0, 0, 1.1, 1])

    @unittest.skipUnless(find_spec("cv2"), "Дополнение OpenCV")
    def test_geometry(self):
        im = spread()
        self.assertAlmostEqual(tilt(im), -4, delta=1)
        view = next(variants(im, quad=[0, 0, 1, 0, 1, 1, 0, 1], deskew=True))[1]
        self.assertGreater(view.height, im.height)

    @unittest.skipUnless(os.getenv("TESSDATA_TEST"), "Нужна локальная модель rus")
    def test_live_print(self):
        config = Path(os.environ["TESSDATA_TEST"])
        out = recognize(self.im, config, "rus")
        self.assertIn(self.line["literal"], [r["literal"] for r in out["lines"]])
        opts = SimpleNamespace(
            action="batch",
            models=config,
            lang="rus",
            kraken=None,
            limit=2,
            retry=False,
            variant="base",
        )
        self.assertEqual(run(self.c, opts), [[self.key, "ok"]])
        self.assertFalse(run(self.c, opts))
        self.assertEqual(self.c.report()["statuses"], {"pending": 1})

        opts.key = self.key
        opts.action = "ocr"
        opts.box = BOX
        run(self.c, opts)
        reread = read(self.c.path(self.key))["passes"][-1]
        self.assertNotIn("differences", reread)
        self.assertGreater(reread["lines"][0]["box"][1], 0.42)
        self.assertIn("Нина", reread["lines"][0]["literal"])

    def test_resume_after_failed_engine(self):
        opts = SimpleNamespace(
            action="batch",
            kraken=None,
            limit=1,
            retry=False,
            variant="base",
            models=self.root,
            lang="rus",
        )
        with patch("scans.recognize", side_effect=RuntimeError("Ошибка чтения")):
            self.assertEqual(run(self.c, opts), [[self.key, "Ошибка чтения"]])
            self.assertFalse(run(self.c, opts))
        opts.retry = True
        with patch("scans.recognize", return_value={"lines": [{"literal": "Марія"}]}):
            self.assertEqual(run(self.c, opts), [[self.key, "ok"]])
        self.assertEqual(read(self.c.path(self.key))["failures"], ["Ошибка чтения"])

    def test_local_handwriting_command(self):
        # Подмена только для проверки договора запуска без весов и обращения к сети.
        def simulate(args, cwd, **kw):
            self.assertEqual(args[4:8], ["segment", "-bl", "ocr", "-m"])
            self.assertTrue(Path(cwd, "page.png").is_file())
            Path(cwd, "out.txt").write_text("Іоаннъ", encoding="utf8")

        model = self.root / "sample.safetensors"
        model.write_bytes(b"test")
        with patch("reading.subprocess.run", simulate):
            self.assertEqual(
                handwritten(self.im, model)["lines"][0]["literal"], "Іоаннъ"
            )

    @unittest.skipUnless(find_spec("defusedxml"), "Дополнение XML")
    def test_xml(self):
        path = self.root / "in.xml"
        path.write_text(
            '<PcGts xmlns="urn:page"><Page imageWidth="1000" imageHeight="630"><TextLine><Coords points="100,63 300,63 300,126"/><TextEquiv><Unicode>Иван</Unicode></TextEquiv><TextEquiv><Unicode>Іоаннъ</Unicode></TextEquiv></TextLine></Page></PcGts>'
        )
        line = xml_lines(path, self.im.size)["lines"][0]
        self.assertEqual(line["alternatives"], ["Іоаннъ"])
        self.assertEqual(line["box"], [0.1, 0.1, 0.2, 0.1])
        path.write_text(
            '<alto><Page WIDTH="1000" HEIGHT="630"><TextLine HPOS="0" VPOS="0" WIDTH="100" HEIGHT="40"><String CONTENT="שם"/></TextLine></Page></alto>'
        )
        self.assertEqual(xml_lines(path, self.im.size)["lines"][0]["literal"], "שם")
        with self.assertRaises(ValueError):
            xml_lines(path, (50, 100))
        path.write_text("<!DOCTYPE a><a/>")
        with self.assertRaises(ValueError):
            xml_lines(path, self.im.size)

    def test_spellings_roles_and_dates(self):
        result = suggest(
            "Крещен 12.05.1877. Отецъ Иванъ, мать Марія. Воспріемники Анна и Петръ. Поручитель Фома. Священник Лев. Мещ. учит."
        )
        self.assertEqual(len(result["mentions"]), 6)
        self.assertIn("мещ.", result["terms"])
        self.assertEqual(result["dates"], ["12.05.1877"])
        self.assertIn("Рождение и крещение", [q["type"] for q in result["types"]])
        self.assertEqual(modern("Мѣсто. Іоаннъ"), "Место. Иоанн")

    def test_two_hands(self):
        for hand in ("A", "B"):
            options = SimpleNamespace(
                confirmed=True, hand=hand, kind="name", label="Нина", box=BOX
            )
            for _ in range(2):
                self.assertEqual(sample(self.c, self.row, self.im, options), 1)
            self.assertTrue((self.c.work / "hands" / hand / "1.png").exists())
        options.confirmed = False
        with self.assertRaises(ValueError):
            sample(self.c, self.row, self.im, options)

    def test_disagreement_reopens(self):
        add_pass(self.row, {"lines": [{"literal": "Петрова"}]})
        review(self.row, self.v)
        add_pass(self.row, {"lines": [{"literal": "Ветрова"}]})
        first, last = self.row["passes"]
        self.assertEqual(first["stage"], "blind")
        self.assertEqual(last["differences"][0]["from"], ["Петрова"])
        self.assertEqual(self.row["status"], "partial")
        write(self.c.path(self.key), self.row)
        self.assertFalse(index(self.c)[0]["verified"])
        begin(self.root)
        with self.assertRaisesRegex(ValueError, "Новый проход"):
            transfer(self.root, self.row, self.im, True)

    def test_uncertainty(self):
        for mark in [
            "[слово?]",
            "[а / о]",
            "Ив[неразб.]ъ",
            "[утрата]",
            "[закрыто сгибом]",
            "[зачёркнуто]",
            "[приписка]",
        ]:
            with self.assertRaises(ValueError):
                validate_line(dict(self.line, literal=mark), self.im.size)
        with self.assertRaises(ValueError):
            review(
                self.row, dict(self.v, frame=dict(self.v["frame"], roles=["Фамилия"]))
            )

    def test_export(self):
        d = read(ROOT / "assets/example.json")
        write(self.root / "family.json", d)
        shutil.copy(NOTE, self.root / "media/note.png")
        begin(self.root)
        self.line["event"] = {
            "id": "Test",
            "person": "P3",
            "date": "1938",
            "place": "L1",
            "text": "Сверена запись",
        }
        review(self.row, self.v)
        with self.assertRaises(ValueError):
            transfer(self.root, self.row, self.im, False)
        for _ in range(2):
            transfer(self.root, self.row, self.im, True)
        data = read(self.root / "draft/family.json")
        self.assertEqual(data["links"], d["links"])
        self.assertEqual(
            len(data["research"]["events"]), len(d["research"]["events"]) + 1
        )
        self.assertEqual(len(data["media"]), 2)
        self.assertEqual(read(self.root / "family.json"), d)
        self.assertIn("Строка", Book(self.root, data).html())

    def test_unresolved_and_escaping(self):
        d = read(ROOT / "assets/example.json")
        shutil.copy(NOTE, self.root / "media/note.png")
        line = d["media"][0]["lines"][0]
        line.update(
            literal="[Ἰωάννης?] <script>",
            alternatives=["Jan", "Johann"],
            transliteration="Ioannes",
            translation="Иоанн",
            facts={"имя": "Иван"},
        )
        htm = Book(self.root, d).html()
        self.assertIn("Иван (?)", htm)
        self.assertIn("&lt;script&gt;", htm)
        self.assertIn("Jan / Johann", htm)
        line["comment"] = "test@example.org"
        with self.assertRaises(ValueError):
            Book(self.root, d).html()

    def test_error_counts(self):
        expected = dict(zip(FIELDS, ["Иванов", "Пётр", "Ильич", "1871", "сын"]))
        measured = score(
            [
                {
                    "expected": expected,
                    "actual": dict(expected, surname="Ивановъ", date=""),
                }
            ]
        )
        self.assertEqual(measured["surname"]["errors"], 1)
        self.assertEqual(measured["date"]["missing"], 1)
        self.assertEqual(measured["kinship"]["errors"], 0)
