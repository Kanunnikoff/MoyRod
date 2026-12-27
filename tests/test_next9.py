import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/moyrod/scripts"))
import unittest
import tempfile, json, hashlib
from firststeps import install, inventory


class Install(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.d = Path(t.name).resolve()
        self.root = self.d / "src"
        (self.root / "scripts").mkdir(parents=True)
        files = {}
        for name in ("SKILL.md", "scripts/studio.py", "LICENSE"):
            (self.root / name).write_bytes(b"hello")
            files[name] = hashlib.sha256(b"hello").hexdigest()
        (self.root / "contents.json").write_text(json.dumps(files))

    def test_copy(self):
        dest = self.d / "installation"
        self.assertEqual(3, install(self.root, dest))
        with self.assertRaises(ValueError):
            install(self.root, dest)

    def test_mutation(self):
        (self.root / "LICENSE").write_bytes(b"changed")
        with self.assertRaises(ValueError):
            inventory(self.root)

    def test_escape(self):
        p = self.root / "contents.json"
        p.write_text(json.dumps({**inventory(self.root), "../other": "bad"}))
        with self.assertRaises(ValueError):
            inventory(self.root)
