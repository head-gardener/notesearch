import os
import yaml
import logging
from pathlib import Path
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

# Default configuration values
DEFAULT_CONFIG: Dict[str, Any] = {
    # Directories
    "notes_dir": "~/notes",
    "config_dir": None,  # Will be set to XDG_CONFIG_HOME/notesearch or ~/.config/notesearch
    "cache_dir": None,  # Will be set to XDG_CACHE_HOME/notesearch or ~/.cache/notesearch
    # File ingestion
    "file_globs": ["*.md", "*.norg"],
    "hash_algorithm": "sha1",
    # Chunking
    "chunk_include_subheaders": True,
    "chunk_id_method": "uuid",  # or 'file_path#header_id' or line numbers
    # Embedding
    "embedding": {
        "model_path": None,  # required, no default
        "n_ctx": 512,
        "n_threads": 0,  # 0 means use all available
        "batch_size": 32,
    },
    # Database
    "db": {
        "sqlite_vec_path": None,  # will be set to cache_dir/notesearch.sqlite
        "table_name": "note_chunks",
        "sqlite_vec_extension_path": None,  # Path to the sqlite-vec extension (.so/.dylib file)
        # Table schema (as SQLAlchemy-like definition, but we'll use raw SQL)
        # id: TEXT PRIMARY KEY (UUID)
        # file_path: TEXT NOT NULL
        # header_path: TEXT NOT NULL  # e.g., "Introduction##Subsection"
        # line_start: INTEGER NOT NULL
        # line_end: INTEGER NOT NULL
        # header_level: INTEGER NOT NULL
        # chunk_hash: TEXT NOT NULL  # hash of the chunk text
        # embedding: BLOB NOT NULL  # stored as raw bytes (float32 vector)
        # created_at: TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        # updated_at: TIMESTAMP DEFAULT CURRENT_TIMESTAMP
    },
    # Search
    "search": {
        "fuzzy_search_threshold": 20,  # min query length to trigger embedding search
        "embedding_search_limit": 10,  # max NN results to return
        "fzf_path": "fzf",  # assumed in PATH
        "editor": None,  # will be set from $EDITOR or default to vim
        "editor_cmd": {  # mapping from editor name to command template
            "vim": "vim {file} +{line}",
            "nvim": "nvim {file} +{line}",
            "code": "code --goto {file}:{line}",
            # default: just {file}:{line} (for editors that support it)
        },
        "throttle_min_chars": 4,  # min query length change to trigger search reload
        "throttle_min_words": 1,  # min word count change to trigger search reload
        "preview_command": "bat --style=numbers --color=always --line-range {2}:{3} {1}",  # fzf preview cmd; {1}=file, {2}=start line, {3}=end line
        "preview_delimiter": ":",  # delimiter for extracting {1} {2} from fzf lines
        "preview_window": "right:60%",  # fzf preview window position/size
        "search_mode": "fuzzy",  # default search mode: "fuzzy", "vector", or "all"
    },
}


def get_xdg_dir(env_var: str, default: str) -> Path:
    """Return an XDG directory path, following the base directory specification."""
    env_val = os.getenv(env_var)
    if env_val:
        return Path(env_val)
    return Path.home() / default


def load_config(config_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Load configuration from file, environment, and defaults.

    Priority: CLI argument (config_path) > XDG config > default > environment variables.
    """
    config = DEFAULT_CONFIG.copy()

    # Determine config directory
    config_dir_env = os.getenv("XDG_CONFIG_HOME")
    if config_dir_env:
        config_dir = Path(config_dir_env) / "notesearch"
    else:
        config_dir = Path.home() / ".config" / "notesearch"

    # Determine cache directory
    cache_dir_env = os.getenv("XDG_CACHE_HOME")
    if cache_dir_env:
        cache_dir = Path(cache_dir_env) / "notesearch"
    else:
        cache_dir = Path.home() / ".cache" / "notesearch"

    config["config_dir"] = str(config_dir)
    config["cache_dir"] = str(cache_dir)

    # Set database path if not provided
    if config["db"]["sqlite_vec_path"] is None:
        config["db"]["sqlite_vec_path"] = str(Path(cache_dir) / "notesearch.sqlite")

    # Load from file if specified
    file_to_load = None
    if config_path:
        file_to_load = Path(config_path)
    else:
        # Look for default config file
        default_config_file = config_dir / "config.yaml"
        if default_config_file.is_file():
            file_to_load = default_config_file

    if file_to_load and file_to_load.is_file():
        logger.info("Loading config from %s", file_to_load)
        with open(file_to_load, "r") as f:
            user_config = yaml.safe_load(f) or {}
            for key, value in user_config.items():
                if (
                    key in config
                    and isinstance(config[key], dict)
                    and isinstance(value, dict)
                ):
                    config[key].update(value)
                else:
                    config[key] = value
    else:
        logger.info("No config file found, using defaults")

    # Override with environment variables (if any)
    # Map environment variables to config keys
    env_mapping = {
        "NOTESERACH_NOTES_DIR": ("notes_dir", str),
        "NOTESERACH_CONFIG_DIR": ("config_dir", str),
        "NOTESERACH_CACHE_DIR": ("cache_dir", str),
        "NOTESERACH_HASH_ALGORITHM": ("hash_algorithm", str),
        "NOTESERACH_EMBEDDING_MODEL_PATH": ("embedding.model_path", str),
        "NOTESERACH_EMBEDDING_N_CTX": ("embedding.n_ctx", int),
        "NOTESERACH_EMBEDDING_N_THREADS": ("embedding.n_threads", int),
        "NOTESERACH_EMBEDDING_BATCH_SIZE": ("embedding.batch_size", int),
        "NOTESERACH_DB_SQLITE_VEC_PATH": ("db.sqlite_vec_path", str),
        "NOTESERACH_DB_SQLITE_VEC_EXTENSION_PATH": (
            "db.sqlite_vec_extension_path",
            str,
        ),
        "NOTESERACH_SEARCH_FUZZY_SEARCH_THRESHOLD": (
            "search.fuzzy_search_threshold",
            int,
        ),
        "NOTESERACH_SEARCH_EMBEDDING_SEARCH_LIMIT": (
            "search.embedding_search_limit",
            int,
        ),
        "NOTESERACH_SEARCH_FZF_PATH": ("search.fzf_path", str),
        "NOTESERACH_SEARCH_EDITOR": ("search.editor", str),
        "NOTESERACH_SEARCH_EDITOR_CMD_VIM": ("search.editor_cmd.vim", str),
        "NOTESERACH_SEARCH_EDITOR_CMD_NVIM": ("search.editor_cmd.nvim", str),
        "NOTESERACH_SEARCH_EDITOR_CMD_CODE": ("search.editor_cmd.code", str),
        "NOTESERACH_SEARCH_THROTTLE_MIN_CHARS": ("search.throttle_min_chars", int),
        "NOTESERACH_SEARCH_THROTTLE_MIN_WORDS": ("search.throttle_min_words", int),
        "NOTESERACH_SEARCH_PREVIEW_COMMAND": ("search.preview_command", str),
        "NOTESERACH_SEARCH_PREVIEW_WINDOW": ("search.preview_window", str),
        "NOTESERACH_SEARCH_MODE": ("search.search_mode", str),
    }

    applied_env = []
    for env_var, (config_key, convert_func) in env_mapping.items():
        env_val = os.getenv(env_var)
        if env_val is not None:
            if "." in config_key:
                section, key = config_key.split(".", 1)
                try:
                    config[section][key] = convert_func(env_val)
                    applied_env.append(env_var)
                except (ValueError, KeyError) as e:
                    logger.warning(
                        f"Failed to convert environment variable {env_var}={env_val} for {config_key}: {e}"
                    )
            else:
                try:
                    config[config_key] = convert_func(env_val)
                    applied_env.append(env_var)
                except (ValueError, KeyError) as e:
                    logger.warning(
                        f"Failed to convert environment variable {env_var}={env_val} for {config_key}: {e}"
                    )

    if applied_env:
        logger.info("Config overrides from env: %s", ", ".join(applied_env))

    # Expand user paths
    config["notes_dir"] = os.path.expanduser(config["notes_dir"])
    config["config_dir"] = os.path.expanduser(config["config_dir"])
    config["cache_dir"] = os.path.expanduser(config["cache_dir"])
    config["db"]["sqlite_vec_path"] = os.path.expanduser(
        config["db"]["sqlite_vec_path"]
    )
    if config["db"]["sqlite_vec_extension_path"]:
        config["db"]["sqlite_vec_extension_path"] = os.path.expanduser(
            config["db"]["sqlite_vec_extension_path"]
        )

    # Set editor from environment if not in config
    if config["search"]["editor"] is None:
        config["search"]["editor"] = os.getenv("EDITOR", "vim")

    return config
