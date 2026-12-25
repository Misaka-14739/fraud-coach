import tempfile
import unittest
from pathlib import Path

import knowledge as kb
from rag_review import SOURCES


class PublicLibraryTests(unittest.TestCase):
    def test_packaged_materials(self):
        rows = [
            (p, chunk) for p in (kb.ROOT / "public").glob("*.md")
            for _, body in kb.sections(p) for chunk in kb.split(body)]
        self.assertEqual(len(rows), 149)
        for p, _ in rows:
            self.assertEqual(SOURCES["public/" + p.name], SOURCES["local/" + p.name])

    def test_upgrade(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            for name in ("public", "local"):
                (root/name).mkdir()
            (root/"public/a.md").write_bytes(b"# topic\ntext\n")
            copy = root/"local/a.md"
            copy.write_bytes(b"# topic\r\ntext\r\n")
            (root/"local/new.txt").write_text("extra")
            db = root/"index.sqlite3"
            self.assertEqual(kb.build(root, db), 2)
            self.assertEqual(kb.search("text",db)[0]["source"], "public/a.md")
            copy.write_text("changed")
            with self.assertRaisesRegex(ValueError, "同名"):
                kb.build(root, db)
            self.assertEqual(kb.index_status(db), (2, 0))
