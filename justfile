check:
    ruff check src/notesearch/
    ruff format --check src/notesearch/
    black --check src/notesearch/
    pyright src/notesearch/

fmt:
    ruff format src/notesearch/
    black src/notesearch/

build:
    nix build .#notesearch --no-link --print-build-logs

test:
    python test/e2e.py

test-with-model model_path sqlite_vec_ext:
    NOTESERACH_DB_SQLITE_VEC_EXTENSION_PATH={{ sqlite_vec_ext }} NOTESERACH_EMBEDDING_MODEL_PATH={{ model_path }} python test/e2e.py

all: check build test
