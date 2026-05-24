# notesearch

> [!CAUTION]
> This project is entirely AI-generated.

Semantic and fuzzy search for personal notes. Uses [fzf](https://github.com/junegunn/fzf) as the interactive frontend, [ripgrep](https://github.com/BurntSushi/ripgrep) for fuzzy matching, and [sqlite-vec](https://github.com/asg017/sqlite-vec) with an embedding model for vector search.

## Setup

1. Place an embedding model somewhere on disk (e.g. `nomic-embed-text-v1.5.Q8_0.gguf` from HuggingFace).
2. Create `~/.config/notesearch/config.yaml`:

```yaml
notes_dir: ~/notes
embedding:
  model_path: /path/to/model.gguf
```

3. Run with nix: `nix run github:head-gardener/notesearch#default` (or run directly from cloned repo: `python -m notesearch ...`)

## Usage

```sh
# Ingest notes into the vector database
notesearch ingest
notesearch ingest --full    # force full reindex

# Search (launches fzf)
notesearch search "query"
notesearch search --vector  # vector search only
notesearch search --both    # ripgrep + vector

# Verbose logging
notesearch --verbose search "query"
```

All config keys can be overridden via environment variables with the `NOTESERACH_` prefix (e.g. `NOTESERACH_EMBEDDING_MODEL_PATH`).

## Desktop entry

```sh
nix build .#notesearch-desktop
```

The `.desktop` file launches `notesearch search` in a terminal. Install with your desktop environment's usual method, or symlink into `~/.local/share/applications/`.
