When compacting this session, preserve the TL;DR section and the full list of modified files.

# CRITICAL RULES (read first)

1. YOU MUST use `NOTESERACH_` (not `NOTESEARCH_`) as the env var prefix. The missing "R" is intentional throughout `config.py`. Using `NOTESEARCH_` will silently fail to override any config value.

2. YOU MUST manage dependencies through `flake.nix`, not pip. There is no `requirements.txt`, `pyproject.toml`, or `setup.py`. Pip-installed packages will be untracked by the build system.

3. YOU MUST suppress llama-cpp-python C-level output using `os.dup2` fd redirection (see `embed.py:_suppress_output`). Standard Python logging or stderr suppression will NOT silence the underlying C library; the terminal will be flooded during embedding.

4. E2E tests exist at `test/e2e.py` with test data in `testdata/`. Run via `just test`. Do not create test infrastructure beyond `test/e2e.py` without explicit direction.

5. YOU MUST use the fzf `--listen` HTTP API pattern for dynamic search reloads (see `search.py:_run_fzf`). The watcher loop polls the fzf query endpoint, calls `search_fn`, writes results to a temp file, and POSTs `reload()`. Do not replace with stdin re-writes — they will not update fzf's display.

---

## Project Overview

A personal notes search tool. Uses ripgrep for fuzzy text search, sqlite-vec with an embedding model for semantic vector search, and fzf as the interactive TUI. Build system is Nix.

## Setup & Commands

- Run: `python -m src.notesearch ingest` or `python -m src.notesearch search [query]`
- Dev shell: Nix flake (`.envrc` does `use flake`; `shellHook` activates `.venv/bin/activate`)
- Type check / lint / test: `just check`, `just fmt`, `just test`, `just build`, `just all`
- Flags: `--verbose` for DEBUG logging (default is WARNING); search takes `--fuzzy`, `--vector`, `--all`

## Architecture Notes

- **Flat package** under `src/notesearch/` — no `pyproject.toml` or `setup.py`
- **Entrypoint**: `src/notesearch/__main__.py` with `ingest` and `search` subcommands
- **Config** (`config.py`): Loads YAML from `~/.config/notesearch/config.yaml`, overridable via env vars with `NOTESERACH_` prefix. Uses `DEFAULT_CONFIG` dict as base; merges user config shallowly for nested keys. Logs config source and env overrides in verbose mode.
- **DB** (`db.py`): SQLite with sqlite-vec extension. Tries loading `vec0` or `sqlite_vec` by name. Falls back silently if extension unavailable — vector search will return empty results with no error.
- **Embedding** (`embed.py`): `llama-cpp-python` wrapper. Uses `os.dup2` fd redirection to suppress C-level output. Detects embedding dimension dynamically (default 768). Falls back to zero-vector dummy if model file is missing.
- **Search** (`search.py`): ripgrep (fuzzy) + sqlite-vec (vector). Two independent booleans `fuzzy` and `vector` control which searches run. Resolved from: CLI flags (`--fuzzy`/`--vector`/`--all`) > config `search.search_mode` (`"fuzzy"`/`"vector"`/`"all"`). fzf `--listen` API for dynamic reload. Throttled on `delta_chars >= 4` or `delta_words >= 1`. Logging is suppressed to WARNING during fzf callback to prevent TUI pollution.
- **Ingest** (`ingest.py`): Incremental reindex — checks stored chunk hashes per-file, only re-embeds changed chunks. Cleans up orphaned DB entries for files that no longer exist on disk. Always creates an embedder (falls back to dummy zero-vectors if no model).
- **Parse** (`parse.py`): Supports `.md` (markdown `#` headers) and `.norg` (neorg `*` headers). Produces header-breadcrumbed chunks like `"Introduction##Subsection"`.

## Common Pitfalls

### Pitfall 1: Env var prefix spelling
An agent will naturally write `NOTESEARCH_` (with the R after "SEARCH"). The config loader silently ignores any env var not matching the `NOTESERACH_` prefix.

**Fix:** Always use `NOTESERACH_` prefix. When referencing it in docs or code, use the exact string `NOTESERACH_`.

### Pitfall 2: Adding dependencies via pip
An agent may try `pip install <package>` when a library is unavailable. The dev shell (`flake.nix`) provides all runtime dependencies. Pip operations won't persist across `nix develop` sessions and may conflict with flake-managed packages.

**Fix:** Add packages to `flake.nix` under `devShells.default.packages`. Then update `.venv` if needed via the `shellHook`.

### Pitfall 3: fzf preview delimiter mismatch
The preview command uses `{1}` (file), `{2}` (line_start), `{3}` (line_end) extracted from colon-delimited fzf lines. If the fzf input format changes or the delimiter is misconfigured, the preview will show the wrong content and opening files in the editor will jump to the wrong line.

**Fix:** The fzf line format is `file:line_start:line_end:header_path:preview`. The `preview_delimiter` config must be `":"`. The `preview_command` must reference `{2}` and `{3}` as the line range. Both are set to defaults in `DEFAULT_CONFIG`.

### Pitfall 4: Not suppressing llama.cpp output
Calling `model.embed(text)` outside of `_suppress_output()` (or with `verbose=True`) will dump C-level log output directly to stderr via fd 2. This corrupts the terminal display, especially during fzf search reloads.

**Fix:** Always wrap embedding calls with `with _suppress_output():` as done in `embed.py`. Pass `verbose=False` to the `Llama` constructor.

---

## REMINDER: Critical Rules

1. YOU MUST use `NOTESERACH_` (not `NOTESEARCH_`) as the env var prefix. The missing "R" is intentional throughout `config.py`. Using `NOTESEARCH_` will silently fail to override any config value.

2. YOU MUST manage dependencies through `flake.nix`, not pip. There is no `requirements.txt`, `pyproject.toml`, or `setup.py`. Pip-installed packages will be untracked by the build system.

3. YOU MUST suppress llama-cpp-python C-level output using `os.dup2` fd redirection (see `embed.py:_suppress_output`). Standard Python logging or stderr suppression will NOT silence the underlying C library; the terminal will be flooded during embedding.

4. E2E tests exist at `test/e2e.py` with test data in `testdata/`. Run via `just test`. Do not create test infrastructure beyond `test/e2e.py` without explicit direction.

5. YOU MUST use the fzf `--listen` HTTP API pattern for dynamic search reloads (see `search.py:_run_fzf`). The watcher loop polls the fzf query endpoint, calls `search_fn`, writes results to a temp file, and POSTs `reload()`. Do not replace with stdin re-writes — they will not update fzf's display.
