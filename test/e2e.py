"""End-to-end test for notesearch.

Runs on testdata/ fixtures using a temporary config, DB, and notes directory.
Tests parsing, ingestion, fuzzy search, and vector search.
"""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC = REPO_ROOT / "src"
TESTDATA = REPO_ROOT / "testdata"

sys.path.insert(0, str(SRC))


def green(s: str) -> str:
    return f"\033[32m{s}\033[0m"


def red(s: str) -> str:
    return f"\033[31m{s}\033[0m"


def bold(s: str) -> str:
    return f"\033[1m{s}\033[0m"


passed = 0
failed = 0


def check(name: str, condition: bool, detail: str = "") -> None:
    global passed, failed
    if condition:
        passed += 1
        print(f"  {green('PASS')} {name}")
    else:
        failed += 1
        msg = f"  {red('FAIL')} {name}"
        if detail:
            msg += f"  -> {detail}"
        print(msg)


def section(title: str) -> None:
    print(f"\n{bold(title)}")


# ── Setup ────────────────────────────────────────────────────────────────────

section("Setup")

tmpdir = Path(tempfile.mkdtemp(prefix="notesearch_e2e_"))
notes_dir = tmpdir / "notes"
shutil.copytree(TESTDATA, notes_dir)
db_path = tmpdir / "notesearch.sqlite"

config = {
    "notes_dir": str(notes_dir),
    "db": {
        "sqlite_vec_path": str(db_path),
        "sqlite_vec_extension_path": os.environ.get(
            "NOTESEARCH_DB_SQLITE_VEC_EXTENSION_PATH", None
        ),
    },
    "embedding": {
        "model_path": os.environ.get("NOTESEARCH_EMBEDDING_MODEL_PATH", ""),
        "n_ctx": 512,
        "n_threads": 0,
        "batch_size": 32,
    },
    "file_globs": ["*.md", "*.norg"],
    "hash_algorithm": "sha1",
    "search": {
        "fuzzy_search_threshold": 20,
        "embedding_search_limit": 10,
    },
}

check("temp directory created", tmpdir.is_dir())
check("test data copied", (notes_dir / "programming-languages.md").is_file())
check("test data copied (norg)", (notes_dir / "italian-recipes.norg").is_file())


# ── Parsing ──────────────────────────────────────────────────────────────────

section("Parsing")

from notesearch import parse

md_chunks = parse.parse_file(str(notes_dir / "programming-languages.md"))
norg_chunks = parse.parse_file(str(notes_dir / "italian-recipes.norg"))

check("markdown file produces chunks", len(md_chunks) > 0)
check("norg file produces chunks", len(norg_chunks) > 0)

all_chunks = md_chunks + norg_chunks + parse.parse_file(str(notes_dir / "system-admin.md"))
check("3 files produce chunks", len(all_chunks) >= 10)

breadcrumbs = {c["header_breadcrumbs"] for c in all_chunks}
check("breadcrumbs are unique", len(breadcrumbs) == len(all_chunks))

# Check hierarchical breadcrumbs
python_chunks = [c for c in md_chunks if "Python" in c["header_breadcrumbs"]]
check("nested headers create breadcrumbs", all("##" in c["header_breadcrumbs"] for c in python_chunks if c["header_level"] > 1))

# Verify each chunk has required fields
required = {"file_path", "header_line", "header_text", "header_level", "header_breadcrumbs", "chunk_text"}
for c in all_chunks:
    check(f"chunk has all fields ({c['header_text'][:30]})", required.issubset(c.keys()))


# ── Ingestion ────────────────────────────────────────────────────────────────

section("Ingestion")

from notesearch import db, ingest

ingest.ingest_notes(config, full_reindex=False)

conn = db.get_connection(str(db_path), config["db"]["sqlite_vec_extension_path"])
cur = conn.cursor()
cur.execute("SELECT COUNT(*) FROM note_chunks")
chunk_count = cur.fetchone()[0]
conn.close()

check("database has chunks after ingest", chunk_count > 0)
check("chunk count matches parsed", chunk_count == len(all_chunks))


# ── Fuzzy search ─────────────────────────────────────────────────────────────

section("Fuzzy search")

from notesearch import search as search_mod

def fuzzy(query: str):
    return search_mod._fuzzy_search(query, notes_dir, config["file_globs"])

# Search for words that exist in specific files
py_results = fuzzy("asyncio")
check("asyncio found in Python section", len(py_results) > 0)
check("asyncio hits correct file", any("programming-languages.md" in r["file_path"] for r in py_results))

rust_results = fuzzy("ownership")
check("ownership found in Rust section", len(rust_results) > 0)

go_results = fuzzy("goroutines")
check("goroutines found in Go section", len(go_results) > 0)

# Case insensitivity
case_results = fuzzy("PYTHON")
check("case-insensitive search works", len(case_results) > 0)

# No results for nonsense
nonsense = fuzzy("xyznonexistent12345")
check("nonsense query returns empty", len(nonsense) == 0)

# Search across .norg files
recipe_results = fuzzy("guanciale")
check("guanciale found in norg file", len(recipe_results) > 0)
check("norg result has correct file", any("italian-recipes" in r["file_path"] for r in recipe_results))


# ── Vector search ────────────────────────────────────────────────────────────

section("Vector search")

model_path = config["embedding"]["model_path"]
if model_path and Path(model_path).is_file():
    from notesearch import embed as embed_mod

    embedder = embed_mod.Embedder(
        model_path=model_path,
        n_ctx=512,
        n_threads=0,
        n_batch=32,
        verbose=False,
    )
    check("embedder initialised", embedder.model is not None, f"dimension={embedder.dimension}")

    query_vec = embedder.embed(["pasta carbonara recipe"])[0]
    conn = db.get_connection(str(db_path), config["db"]["sqlite_vec_extension_path"])
    results = db.search_vectors(conn, query_vec, limit=5)
    conn.close()

    check("vector search returns results", len(results) > 0)

    top_headers = [r["header_path"] for r in results]
    recipes_hit = any("Carbonara" in h or "Pizza" in h or "Recipe" in h for h in top_headers)
    check("vector search finds recipe-relevant chunks", recipes_hit)
else:
    print("  SKIP  No embedding model available (set NOTESEARCH_EMBEDDING_MODEL_PATH)")


# ── Re-ingest idempotency ───────────────────────────────────────────────────

section("Re-ingest (idempotent)")

ingest.ingest_notes(config, full_reindex=False)
conn = db.get_connection(str(db_path), config["db"]["sqlite_vec_extension_path"])
cur = conn.cursor()
cur.execute("SELECT COUNT(*) FROM note_chunks")
recount = cur.fetchone()[0]
conn.close()
check("re-ingest is idempotent", recount == chunk_count)


# ── Full reindex ────────────────────────────────────────────────────────────

section("Full reindex")

ingest.ingest_notes(config, full_reindex=True)
conn = db.get_connection(str(db_path), config["db"]["sqlite_vec_extension_path"])
cur = conn.cursor()
cur.execute("SELECT COUNT(*) FROM note_chunks")
full_count = cur.fetchone()[0]
conn.close()
check("full reindex preserves chunk count", full_count == chunk_count)


# ── Orphan cleanup ──────────────────────────────────────────────────────────

section("Orphan cleanup")

orphan_file = notes_dir / "temporary-orphan.md"
orphan_file.write_text("# Temp\nTemporary content.\n")
config_for_orphan = {**config, "file_globs": [*config["file_globs"], "temporary-orphan.md"]}

ingest.ingest_notes(config_for_orphan, full_reindex=False)
conn = db.get_connection(str(db_path), config_for_orphan["db"]["sqlite_vec_extension_path"])
cur = conn.cursor()
cur.execute("SELECT COUNT(*) FROM note_chunks WHERE file_path LIKE '%temporary-orphan%'")
orphan_count_before = cur.fetchone()[0]
conn.close()
check("orphan file ingested", orphan_count_before > 0)

orphan_file.unlink()
ingest.ingest_notes(config_for_orphan, full_reindex=False)
conn = db.get_connection(str(db_path), config_for_orphan["db"]["sqlite_vec_extension_path"])
cur = conn.cursor()
cur.execute("SELECT COUNT(*) FROM note_chunks WHERE file_path LIKE '%temporary-orphan%'")
orphan_count_after = cur.fetchone()[0]
conn.close()
check("orphan chunks cleaned up after file deletion", orphan_count_after == 0)


# ── Teardown ─────────────────────────────────────────────────────────────────

section("Teardown")
shutil.rmtree(tmpdir)
check("temp directory cleaned", not tmpdir.exists())


# ── Summary ──────────────────────────────────────────────────────────────────

print(f"\n{bold('Results:')} {green(str(passed) + ' passed')}, {red(str(failed) + ' failed')}")
sys.exit(0 if failed == 0 else 1)
