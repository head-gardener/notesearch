check:
    ruff check src/notesearch/
    ruff format --check src/notesearch/
    black --check src/notesearch/
    pyright src/notesearch/
    python test/test_unit.py
    nix flake check && echo "flake check ok"

fmt:
    ruff format src/notesearch/
    black src/notesearch/

build:
    nix build .#notesearch --no-link --print-build-logs
