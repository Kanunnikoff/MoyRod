"""Проверки на вымышленных беседах и собственных иллюстрациях."""

import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from importlib.util import find_spec
from pathlib import Path
from zipfile import ZipFile

from PIL import Image
from playwright.sync_api import sync_playwright
from pypdf import PdfReader

SKILL = Path(__file__).resolve().parents[1] / "skills/empire-ussr-genealogy"
sys.path.insert(0, str(SKILL / "scripts"))

import heritage
import keepsakes
import voices
from book import Book
from plates import read, sha, write
from share_book import edition, selection
from workspace import preserve


class Case(unittest.TestCase):
    def setUp(self):
        work = tempfile.TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.base = Path(work.name)
        self.root = self.base / "tree"
        with redirect_stdout(io.StringIO()):
            heritage.demo(self.root)
        self.file = self.root / "family.json"
        self.data = read(self.file)
        self.rows = self.data["research"]["memories"]
        self.src = self.root / "originals"
        self.pic = self.src / "school.png"
        self.ids = ["P1", "P2", "P3"]
        self.archive = self.base / "private.zip"
        self.browser = os.getenv("BROWSER_PATH")

    def page(self):
        return Book(self.root, self.data).html()


class Oral(Case):
    def test_bank(self):
        self.assertGreaterEqual(
            len({q for t in voices.BANK for q in t["questions"]}), 150
        )
        p = {"id": "A", "person": "P1", "topics": ["war"], "birth": 1945, "year": 1930}
        batches = [
            voices.ask(self.root, p, "школа и хутор", save=True) for _ in range(2)
        ]
        self.assertEqual(
            {r["id"][:-1] for r in batches[0]["questions"]}, {"school", "place"}
        )
        self.assertEqual(len({q["id"] for b in batches for q in b["questions"]}), 8)
        self.assertNotIn("war", str(batches))
        self.assertIn("старших", batches[0]["questions"][0]["question"])
        p.update(allowed=["war"], year=1956)
        self.assertEqual(
            voices.ask(self.root, p, "война")["questions"][0]["id"], "war1"
        )

    def test_claims(self):
        data = [
            {"origin": g, "topic": "D", "value": v}
            for g, v in (("A", "1944"), ("A", "1944"), ("B", "1945"), ("A", "1945"))
        ]
        out = voices.compare(data)[0]
        self.assertTrue(out["conflict"])
        self.assertEqual(out["values"]["1944"], ["A"])
        self.assertEqual(out["shared"], ["A"])

    def test_cues(self):
        r = voices.cues("Вера Антоновна работала в Туле в 1970 году")
        self.assertEqual(set(r), {"names", "places", "events", "years"})

    def test_telegram(self):
        m = {"date": "1", "from": "А", "text": ["В ", {"text": "1947"}], "photo": "a"}
        write(self.src / "part.json", {"messages": [m, m]})
        for n in (2, 0):
            self.assertEqual(voices.ingest(self.root, "part.json", "T")["added"], n)
        write(self.src / "more.json", [m, {**m, "text": "В 1948"}])
        self.assertEqual(voices.ingest(self.root, "more.json", "T")["added"], 1)
        log = read(self.root / "vault/messages.json")
        self.assertEqual(len(log["batches"]), 2)
        self.assertTrue(
            any(
                v["files"] == ["a"] and v["text"] == "В 1947"
                for v in log["messages"].values()
            )
        )

    def test_whatsapp(self):
        f = self.src / "one.txt"
        f.write_text(
            "[20.01.1999, 04:03:02] А: Первая\nВторая\n20/1/99, 14:33 - Б: ответ"
        )
        self.assertEqual(
            [r["text"] for r in voices.parse_messages(f)], ["Первая\nВторая", "ответ"]
        )

    def test_sms(self):
        f = self.src / "m.xml"
        f.write_text('<smses><sms date="100" body="дом" type="1"/></smses>')
        self.assertEqual(next(voices.parse_messages(f))["text"], "дом")

    def test_ingest_escape(self):
        with self.assertRaises(ValueError):
            voices.ingest(self.root, "../family.json", "T")

    @unittest.skipUnless(os.getenv("TESSDATA_TEST"), "Для снимков нужна модель rus")
    def test_ocr(self):
        rows = list(
            voices.parse_messages(
                self.src / "inscription.png", Path(os.environ["TESSDATA_TEST"])
            )
        )
        self.assertFalse(rows[0]["verified"])
        self.assertTrue(rows[0]["lines"])

    @unittest.skipUnless(os.getenv("SPEECH_TEST"), "Для звука нужна местная модель")
    def test_speech(self):
        path = self.base / "speakers.json"
        write(
            path,
            [
                {"speaker": "A", "start": 0, "end": 1.847},
                {"speaker": "B", "start": 1.847, "end": 4.956},
            ],
        )
        # Декодер речи и OpenCV могут включать разные версии одних системных библиотек.
        out = subprocess.check_output(
            [
                sys.executable,
                str(SKILL / "scripts/heritage.py"),
                str(self.root),
                "speech",
                "lesson.wav",
                "--model",
                os.environ["SPEECH_TEST"],
                "--speakers",
                str(path),
            ]
        )
        data = read(self.root / "vault" / json.loads(out)["draft"])
        self.assertFalse(data["verified"])
        self.assertEqual({r["speaker"] for r in data["segments"]}, {"A", "B"})
        self.assertEqual(data["sha256"], sha(self.src / "lesson.wav"))


class Album(Case):
    def test_catalogue(self):
        row = {
            "id": "F1",
            "front": "school.png",
            "back": "inscription.png",
            "source": "Лист 1",
            "access": "семья",
        }
        result = keepsakes.catalogue(self.root, [row])
        files = read(self.root / "vault/album" / result["inventory"])["F1"]["files"]
        self.assertEqual(files["front"]["sha256"], sha(self.pic))
        self.assertEqual(len(files), 2)
        with self.assertRaises(ValueError):
            keepsakes.catalogue(self.root, [row, row])

    def test_palette(self):
        palette = self.base / "palette.json"
        row = {"mask": "tone.png", "color": "#124c50", "basis": "Условный оттенок"}
        write(palette, [row])
        with Image.open(self.pic) as im:
            Image.new("L", im.size, 255).save(self.src / "tone.png")
        painted = keepsakes.photo_copy(self.root, self.pic.name, "art", palette=palette)
        self.assertNotEqual(
            painted["result"],
            keepsakes.photo_copy(self.root, self.pic.name, "art")["result"],
        )
        self.assertEqual(painted["layers"][0]["basis"], row["basis"])

    def test_copies(self):
        before = sha(self.pic)
        for mode in ("archive", "technical", "art"):
            r = keepsakes.photo_copy(self.root, self.pic.name, mode)
            self.assertEqual(r["result"] == before, mode == "archive")
            self.assertEqual(r, keepsakes.photo_copy(self.root, self.pic.name, mode))
        self.assertEqual(sha(self.pic), before)

    @unittest.skipUnless(find_spec("cv2"), "Нужен OpenCV")
    def test_restore(self):
        with Image.open(self.pic) as pic:
            mask = Image.new("L", pic.size)
        mask.paste(255, (210, 180, 218, 289))
        mask.save(self.src / "mask.png")
        r = keepsakes.photo_copy(self.root, self.pic.name, "restore", mask="mask.png")
        self.assertTrue(r["interpretation"])
        self.assertEqual(sha(self.pic), r["sha256"])

    @unittest.skipUnless(find_spec("cv2"), "Нужен OpenCV")
    def test_crop(self):
        with Image.open(self.pic) as pic:
            pic.crop((80, 70, 1250, 820)).resize((780, 500)).save(self.src / "crop.png")
        matches = keepsakes.similar(self.root, ["school.png", "crop.png"])
        self.assertFalse(matches[0]["exact"])

    def test_studio(self):
        rows = keepsakes.studio(
            {
                "towns": ["Город"],
                "names": ["Мастер"],
                "addresses": ["Садовая"],
                "evidence": [
                    {"year": y, "ref": "R", "name": "Мастер"} for y in (1914, 1905)
                ],
            }
        )
        self.assertEqual(rows["timeline"][0]["year"], 1905)
        self.assertTrue(any("Садовая" in q for q in rows["queries"]))

    def test_date(self):
        clues = [
            {"label": "дочь", "ref": "A", "birth": 1940, "age": [8, 9]},
            {"label": "школа", "ref": "B", "years": [1949, 1955]},
        ]
        self.assertEqual(keepsakes.date_photo(clues)["window"], [1949, 1950])
        clues[1]["years"] = [1910, 1911]
        self.assertIsNone(keepsakes.date_photo(clues)["window"])


class Safe(Case):
    def test_restore(self):
        keepsakes.audit(self.root, True)
        destination = self.base / "restored"
        info = keepsakes.backup(self.root, self.archive)
        self.assertEqual(info["sha256"], sha(self.archive))
        keepsakes.verify(self.archive, destination)
        self.assertEqual(
            keepsakes.inventory(destination, True), keepsakes.inventory(self.root, True)
        )
        self.assertFalse(keepsakes.audit(destination)["changed"])
        with self.assertRaises(ValueError):
            keepsakes.verify(self.archive, destination)

    def test_damage(self):
        keepsakes.audit(self.root, True)
        self.pic.write_bytes(b"?")
        (self.src / "lesson.wav").unlink()
        row = keepsakes.audit(self.root, True)
        self.assertTrue(row["changed"] and row["missing"] and row["unreadable"])
        self.assertFalse(row["saved"])

    def test_bad_zip(self):
        with ZipFile(self.archive, "x") as z:
            z.writestr(
                "inventory.json",
                json.dumps({"format": keepsakes.FORMAT, "files": {"family.json": "x"}}),
            )
            z.writestr("project/family.json", "bad")
        with self.assertRaises(ValueError):
            keepsakes.verify(self.archive, self.base / "out")
        self.assertFalse((self.base / "out").exists())

    def test_inside(self):
        with self.assertRaises(ValueError):
            keepsakes.backup(self.root, self.root / "bad.zip")

    def test_link(self):
        (self.src / "link").symlink_to(self.file)
        with self.assertRaises(ValueError):
            keepsakes.audit(self.root)


class Editions(Case):
    def test_hidden(self):
        self.rows[0]["revoked"] = True
        self.rows[1].pop("cleared")
        page = self.page()
        self.assertNotIn("data:audio/", page)
        self.assertNotIn(self.rows[1]["title"], page)
        self.assertNotIn("voice-Mem1", page)

    def test_preserve(self):
        previous = read(self.file)
        self.rows.pop()
        with self.assertRaises(ValueError):
            preserve(previous, self.data)

    def test_invalid_pin(self):
        self.rows[3]["marks"][0]["box"] = [0, 0, 2, 1]
        with self.assertRaises(ValueError):
            self.page()

    def test_bad_time(self):
        self.rows[0]["segments"][0]["end"] = 1000
        with self.assertRaises(ValueError):
            self.page()

    def test_public(self):
        info = edition(self.root, "public", self.ids)
        html = Path(info["preview"]).read_text()
        for token in (
            "Что проверить дальше",
            "Соколова",
            "Ветрова",
            "Нина",
            "voice-Mem",
            "data:audio/",
            "Май 1949",
            "Пенал из липы",
        ):
            self.assertNotIn(token, html)
        self.assertIn("Летнее чтение", html)
        self.assertEqual(info["records"], 1)

    def test_contacts(self):
        self.rows[-2]["public"]["text"] = "Ветрова помнила"
        with self.assertRaises(ValueError):
            selection(self.data, "public", self.ids)
        self.rows[-2]["public"]["text"] = "user@example.org"
        write(self.file, self.data)
        with self.assertRaises(ValueError):
            edition(self.root, "public", self.ids)

    def test_old(self):
        info = edition(self.root, "family", self.ids)
        self.rows[0]["revoked"] = True
        write(self.file, self.data)
        with self.assertRaises(ValueError):
            edition(
                self.root,
                "family",
                self.ids,
                approval=info["digest"],
                dest=self.base / "out",
            )

    def test_share(self):
        for mode in ("public", "family"):
            dest = self.base / mode
            info = edition(self.root, mode, self.ids)
            edition(self.root, mode, self.ids, self.browser, info["digest"], dest)
            pdf = PdfReader(dest / "book.pdf")
            self.assertEqual(len(pdf.attachments), int(mode == "family"))
            self.assertEqual(len(list(dest.iterdir())), 2)
            self.assertEqual(
                (dest / "book.htm").read_bytes(), Path(info["preview"]).read_bytes()
            )

    def test_interaction(self):
        path = self.root / "test.htm"
        path.write_text(self.page())
        with sync_playwright() as api:
            b = api.chromium.launch(executable_path=self.browser)
            page = b.new_page(offline=True)
            page.goto(path.as_uri())
            self.assertEqual(page.locator(".pin").count(), 3)
            page.locator(".pin").first.click()
            self.assertIn("#pin-Mem4-1", page.url)
            page.locator(".memVoice button").last.click()
            page.wait_for_function(
                "document.querySelector('.memVoice audio').currentTime >= 1.84",
                timeout=5000,
            )
            page.locator(".memVoice button.speaking").wait_for(timeout=3000)
            page.emulate_media(media="print")
            self.assertFalse(page.evaluate("audit()"))
            b.close()
