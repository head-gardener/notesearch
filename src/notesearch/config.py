import copy
import os
import yaml
import logging
from pathlib import Path
from typing import Dict, Any, Optional

logger = logging.getLogger(__name__)

# Configuration spec: each key maps to (default_value, comment)
# Nested sections use a dict of the same shape under "keys".
CONFIG_SPEC = {
    "notes_dir": ("~/notes", "Directory containing your notes"),
    "hash_algorithm": ("sha1", "Hash algorithm for change detection"),
    "file_globs": (["*.md", "*.norg"], "File patterns to index"),
    "embedding": (
        {
            "model_path": (None, "Path to GGUF embedding model (required)"),
            "n_ctx": (512, "Context size for the model"),
            "n_threads": (0, "Number of threads (0 = all available)"),
            "batch_size": (32, "Batch size for embedding generation"),
        },
        "",
    ),
    "db": (
        {
            "sqlite_vec_path": (
                None,
                "Path to sqlite database (defaults to cache dir)",
            ),
            "sqlite_vec_extension_path": (
                None,
                "Path to vec0.so or sqlite_vec extension",
            ),
        },
        "",
    ),
    "search": (
        {
            "search_mode": ("fuzzy", 'Search mode: "fuzzy", "vector", or "all"'),
            "fuzzy_search_threshold": (20, ""),
            "embedding_search_limit": (10, "Max nearest-neighbor results"),
            "fzf_path": ("fzf", "Path to fzf binary"),
            "editor": (None, "Editor to open files (defaults to $EDITOR or vim)"),
            "editor_cmd": (
                {
                    "vim": ("vim {file} +{line}", ""),
                    "nvim": ("nvim {file} +{line}", ""),
                    "code": ("code --goto {file}:{line}", ""),
                },
                "Editor command templates",
            ),
            "throttle_min_chars": (4, "Min query length change to trigger reload"),
            "throttle_min_words": (1, "Min word count change to trigger reload"),
            "preview_command": (
                "bat --style=numbers --color=always --line-range {2}:{3} {1}",
                "fzf preview; {1}=file, {2}=start, {3}=end",
            ),
            "preview_delimiter": (":", ""),
            "preview_window": ("right:60%", "fzf preview window size/position"),
        },
        "",
    ),
}


def _extract_defaults(spec: dict) -> dict:
    """Recursively extract default values from a config spec."""
    result = {}
    for key, entry in spec.items():
        if isinstance(entry, tuple) and len(entry) == 2:
            value, _comment = entry
            if isinstance(value, dict):
                result[key] = _extract_defaults(value)
            else:
                result[key] = value
    return result


DEFAULT_CONFIG: Dict[str, Any] = _extract_defaults(CONFIG_SPEC)


def get_xdg_dir(env_var: str, default: str) -> Path:
    """Return an XDG directory path, following the base directory specification."""
    env_val = os.getenv(env_var)
    if env_val:
        return Path(env_val)
    return Path.home() / default


def default_config_dir() -> Path:
    env = os.getenv("XDG_CONFIG_HOME")
    return Path(env) / "notesearch" if env else Path.home() / ".config" / "notesearch"


def default_cache_dir() -> Path:
    env = os.getenv("XDG_CACHE_HOME")
    return Path(env) / "notesearch" if env else Path.home() / ".cache" / "notesearch"


def dump_config(config: dict) -> str:
    """Serialize a resolved config dict to YAML with comments from CONFIG_SPEC."""

    def _render_section(spec: dict, data: dict, indent: int = 0) -> list[str]:
        lines = []
        for key, entry in spec.items():
            if not isinstance(entry, tuple) or len(entry) != 2:
                continue
            _default, comment = entry
            if isinstance(_default, dict):
                lines.append(" " * indent + key + ":")
                if comment:
                    lines[-1] += "  # " + comment
                lines.extend(_render_section(_default, data.get(key, {}), indent + 2))
            else:
                value = data.get(key)
                if comment:
                    lines.append(" " * indent + "# " + comment)
                lines.append(
                    " " * indent
                    + yaml.dump(
                        {key: value},
                        default_flow_style=False,
                        sort_keys=False,
                        allow_unicode=True,
                    ).rstrip()
                )
        return lines

    config_dir = config.get("config_dir", "~/.config/notesearch")

    header = [
        "# notesearch configuration",
        f"# Default location: {config_dir}/config.yaml",
        "# Override any key with NOTESEARCH_<SECTION>_<KEY> env vars.",
        "",
    ]

    body = _render_section(CONFIG_SPEC, config)
    return "\n".join(header + body) + "\n"


def load_config(config_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Load configuration from file, environment, and defaults.

    Priority: CLI argument (config_path) > XDG config > default > environment variables.
    """
    config = copy.deepcopy(DEFAULT_CONFIG)

    config_dir = default_config_dir()
    cache_dir = default_cache_dir()

    config["config_dir"] = str(config_dir)
    config["cache_dir"] = str(cache_dir)

    if config["db"]["sqlite_vec_path"] is None:
        config["db"]["sqlite_vec_path"] = str(Path(cache_dir) / "notesearch.sqlite")

    file_to_load = None
    if config_path:
        file_to_load = Path(config_path)
    else:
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

    env_mapping = {
        "NOTESEARCH_NOTES_DIR": ("notes_dir", str),
        "NOTESEARCH_CONFIG_DIR": ("config_dir", str),
        "NOTESEARCH_CACHE_DIR": ("cache_dir", str),
        "NOTESEARCH_HASH_ALGORITHM": ("hash_algorithm", str),
        "NOTESEARCH_EMBEDDING_MODEL_PATH": ("embedding.model_path", str),
        "NOTESEARCH_EMBEDDING_N_CTX": ("embedding.n_ctx", int),
        "NOTESEARCH_EMBEDDING_N_THREADS": ("embedding.n_threads", int),
        "NOTESEARCH_EMBEDDING_BATCH_SIZE": ("embedding.batch_size", int),
        "NOTESEARCH_DB_SQLITE_VEC_PATH": ("db.sqlite_vec_path", str),
        "NOTESEARCH_DB_SQLITE_VEC_EXTENSION_PATH": (
            "db.sqlite_vec_extension_path",
            str,
        ),
        "NOTESEARCH_SEARCH_FUZZY_SEARCH_THRESHOLD": (
            "search.fuzzy_search_threshold",
            int,
        ),
        "NOTESEARCH_SEARCH_EMBEDDING_SEARCH_LIMIT": (
            "search.embedding_search_limit",
            int,
        ),
        "NOTESEARCH_SEARCH_FZF_PATH": ("search.fzf_path", str),
        "NOTESEARCH_SEARCH_EDITOR": ("search.editor", str),
        "NOTESEARCH_SEARCH_EDITOR_CMD_VIM": ("search.editor_cmd.vim", str),
        "NOTESEARCH_SEARCH_EDITOR_CMD_NVIM": ("search.editor_cmd.nvim", str),
        "NOTESEARCH_SEARCH_EDITOR_CMD_CODE": ("search.editor_cmd.code", str),
        "NOTESEARCH_SEARCH_THROTTLE_MIN_CHARS": ("search.throttle_min_chars", int),
        "NOTESEARCH_SEARCH_THROTTLE_MIN_WORDS": ("search.throttle_min_words", int),
        "NOTESEARCH_SEARCH_PREVIEW_COMMAND": ("search.preview_command", str),
        "NOTESEARCH_SEARCH_PREVIEW_WINDOW": ("search.preview_window", str),
        "NOTESEARCH_SEARCH_MODE": ("search.search_mode", str),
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

    if config["search"]["editor"] is None:
        config["search"]["editor"] = os.getenv("EDITOR", "vim")

    return config
