"""Unit tests for notesearch. Uses stdlib unittest — no extra dependencies."""

import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SRC = REPO / "src"
sys.path.insert(0, str(SRC))

from notesearch import parse, db, embed


class ParseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        import shutil

        shutil.rmtree(self.tmp)

    def _write(self, name: str, content: str) -> str:
        p = Path(self.tmp) / name
        p.write_text(content)
        return str(p)

    def test_markdown_headers(self):
        path = self._write(
            "test.md",
            "# Top\nTop content.\n## Sub\nSub content.\n### Deep\nDeep.\n# Other\nOther.\n",
        )
        chunks = parse.parse_file(path)
        self.assertEqual(len(chunks), 4)
        breadcrumbs = [c["header_breadcrumbs"] for c in chunks]
        self.assertEqual(
            breadcrumbs,
            ["Top", "Top##Sub", "Top##Sub##Deep", "Other"],
        )

    def test_norg_headers(self):
        path = self._write(
            "test.norg",
            "* Top\nContent.\n** Sub\nSub content.\n*** Deep\nDeep.\n",
        )
        chunks = parse.parse_file(path)
        self.assertEqual(len(chunks), 3)
        self.assertEqual(
            [c["header_breadcrumbs"] for c in chunks],
            ["Top", "Top##Sub", "Top##Sub##Deep"],
        )

    def test_chunk_fields(self):
        path = self._write("test.md", "# Hello\nWorld\n")
        chunks = parse.parse_file(path)
        c = chunks[0]
        for field in ["file_path", "header_line", "header_text", "header_level",
                      "header_breadcrumbs", "chunk_text"]:
            self.assertIn(field, c)
        self.assertEqual(c["header_text"], "Hello")
        self.assertEqual(c["header_level"], 1)
        self.assertIn("World", c["chunk_text"])

    def test_no_headers(self):
        path = self._write("test.md", "Just text, no headers.\n")
        chunks = parse.parse_file(path)
        self.assertEqual(len(chunks), 0)

    def test_chunk_boundaries(self):
        path = self._write("test.md", "# A\nA text\n## B\nB text\n# C\nC text\n")
        chunks = parse.parse_file(path)
        self.assertIn("A text", chunks[0]["chunk_text"])
        self.assertIn("B text", chunks[0]["chunk_text"])  # ## B is level > # A
        self.assertNotIn("C text", chunks[0]["chunk_text"])  # # C is level == # A
        self.assertIn("C text", chunks[2]["chunk_text"])
        self.assertEqual(chunks[1]["header_text"], "B")  # ## B still gets its own chunk


class DBTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.db_path = str(Path(self.tmp) / "test.db")
        # Try to load vec extension from env, fall back gracefully
        ext = os.environ.get("NOTESEARCH_DB_SQLITE_VEC_EXTENSION_PATH")
        self.conn = db.get_connection(self.db_path, ext)
        db.initialize_database(self.conn)

    def tearDown(self):
        self.conn.close()
        import shutil

        shutil.rmtree(self.tmp)

    def test_table_exists(self):
        cur = self.conn.cursor()
        cur.execute("SELECT name FROM sqlite_master WHERE name='note_chunks'")
        self.assertIsNotNone(cur.fetchone())

    def test_upsert_and_retrieve(self):
        db.upsert_chunk(
            self.conn,
            "id1",
            "/tmp/f.md",
            "Header",
            1, 5, 1,
            "abc123",
            [0.1, 0.2, 0.3],
        )
        cur = self.conn.cursor()
        cur.execute("SELECT COUNT(*) FROM note_chunks")
        self.assertEqual(cur.fetchone()[0], 1)

        # Upsert again with same id
        db.upsert_chunk(
            self.conn,
            "id1",
            "/tmp/f.md",
            "Header",
            1, 8, 1,
            "def456",
            [0.4, 0.5, 0.6],
        )
        cur.execute("SELECT COUNT(*), chunk_hash FROM note_chunks")
        row = cur.fetchone()
        self.assertEqual(row[0], 1)
        self.assertEqual(row[1], "def456")

    def test_delete_and_orphan_cleanup(self):
        db.upsert_chunk(self.conn, "a", "/tmp/a.md", "A", 1, 2, 1, "h1", [1.0])
        db.upsert_chunk(self.conn, "b", "/tmp/b.md", "B", 1, 2, 1, "h2", [2.0])
        self.assertEqual(len(db.get_all_file_paths(self.conn)), 2)

        db.delete_chunks_for_file(self.conn, "/tmp/a.md")
        self.assertEqual(len(db.get_all_file_paths(self.conn)), 1)

        orphaned = [p for p in db.get_all_file_paths(self.conn) if not Path(p).exists()]
        self.assertEqual(len(orphaned), 1)  # /tmp/b.md doesn't exist on disk



class ConfigTest(unittest.TestCase):
    def test_spec_extraction(self):
        from notesearch.config import _extract_defaults, CONFIG_SPEC

        defaults = _extract_defaults(CONFIG_SPEC)
        self.assertEqual(defaults["notes_dir"], "~/notes")
        self.assertEqual(defaults["embedding"]["n_threads"], 0)
        self.assertEqual(defaults["search"]["search_mode"], "fuzzy")

    def test_default_config_load(self):
        from notesearch.config import load_config

        config = load_config()
        self.assertIn("notes_dir", config)
        self.assertIn("config_dir", config)
        self.assertIn("cache_dir", config)
        self.assertIsInstance(config["file_globs"], list)
        self.assertIsInstance(config["embedding"], dict)

    def test_env_override(self):
        from notesearch.config import load_config

        os.environ["NOTESEARCH_HASH_ALGORITHM"] = "sha256"
        config = load_config()
        self.assertEqual(config["hash_algorithm"], "sha256")
        del os.environ["NOTESEARCH_HASH_ALGORITHM"]


class EmbedTest(unittest.TestCase):
    def test_dummy_embedder(self):
        e = embed.Embedder(model_path="")
        self.assertIsNone(e.model)
        self.assertEqual(e.dimension, 768)
        vecs = e.embed(["hello", "world"])
        self.assertEqual(len(vecs), 2)
        self.assertEqual(len(vecs[0]), 768)
        self.assertTrue(all(v == 0.0 for v in vecs[0]))

    def test_empty_input(self):
        e = embed.Embedder(model_path="")
        self.assertEqual(e.embed([]), [])


if __name__ == "__main__":
    unittest.main()
