#!/usr/bin/env python3
"""
Note-search tool: Ingest personal notes and search via embeddings and fuzzy matching.
"""

import argparse
import sys
import logging
from .config import load_config, default_config_dir, dump_config
from .ingest import ingest_notes
from .search import search_notes
from .mcp_server import run_stdio

logger = logging.getLogger(__name__)


def main():
    parser = argparse.ArgumentParser(description="Search through personal notes.")
    parser.add_argument(
        "--config", "-c", help="Path to configuration file", default=None
    )
    parser.add_argument(
        "--verbose",
        "-v",
        action="store_true",
        help="Enable verbose output (show llama model logs)",
    )
    subparsers = parser.add_subparsers(dest="mode", required=True)

    # Ingest subcommand
    ingest_parser = subparsers.add_parser(
        "ingest", help="Ingest notes into the vector database."
    )
    ingest_parser.add_argument(
        "--full", "-f", action="store_true", help="Force full reindex"
    )

    # Search subcommand
    search_parser = subparsers.add_parser(
        "search", help="Search notes via fzf interface."
    )
    search_parser.add_argument(
        "query", nargs="?", help="Search query (if not provided, will run interactive)"
    )
    search_parser.add_argument(
        "--fuzzy", "-F", action="store_true", help="Use ripgrep fuzzy search only"
    )
    search_parser.add_argument(
        "--vector", "-V", action="store_true", help="Use vector search only"
    )
    search_parser.add_argument(
        "--all", "-a", action="store_true", help="Use both ripgrep and vector search"
    )

    # Config subcommand
    config_parser = subparsers.add_parser(
        "config", help="Show the current resolved configuration."
    )
    config_parser.add_argument(
        "--write",
        "-w",
        action="store_true",
        help="Write to default config location instead of stdout",
    )

    # MCP subcommand
    subparsers.add_parser("mcp", help="Run the MCP server (JSON-RPC over stdio).")

    args = parser.parse_args()

    # Configure logging level
    log_level = logging.DEBUG if args.verbose else logging.WARNING
    logging.basicConfig(level=log_level, format="%(levelname)s: %(message)s")

    config = load_config(args.config)
    config["verbose"] = args.verbose

    if args.mode == "ingest":
        ingest_notes(config, full_reindex=args.full)
    elif args.mode == "config":
        yaml_text = dump_config(config)
        if args.write:
            target_dir = default_config_dir()
            target_dir.mkdir(parents=True, exist_ok=True)
            target_file = target_dir / "config.yaml"
            if target_file.exists():
                print(f"Config already exists at {target_file}")
            else:
                target_file.write_text(yaml_text)
                print(f"Written to {target_file}")
        else:
            sys.stdout.write(yaml_text)
    elif args.mode == "search":
        # Get query from argument or stdin
        query = args.query
        if query is None:
            if not sys.stdin.isatty():
                query = sys.stdin.read().strip()
            else:
                query = ""
        if not args.fuzzy and not args.vector and not args.all:
            mode = config.get("search", {}).get("search_mode", "fuzzy")
            fuzzy = mode == "fuzzy" or mode == "all"
            vector = mode == "vector" or mode == "all"
        else:
            fuzzy = args.fuzzy or args.all
            vector = args.vector or args.all
        search_notes(config, query=query, fuzzy=fuzzy, vector=vector)
    elif args.mode == "mcp":
        run_stdio(config)


if __name__ == "__main__":
    main()
