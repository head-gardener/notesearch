"""MCP server for notesearch. Transport-agnostic tool handlers + stdio transport."""

import json
import os
import sys
import logging
from typing import Any, Callable, Optional
from pathlib import Path

from . import search as ns_search
from . import db as ns_db

logger = logging.getLogger(__name__)

TOOLS: dict[str, dict[str, Any]] = {}


def _register(name: str, description: str, input_schema: dict) -> Callable:
    """Decorator to register a tool handler."""

    def decorator(fn):
        TOOLS[name] = {
            "name": name,
            "description": description,
            "inputSchema": input_schema,
            "handler": fn,
        }
        return fn

    return decorator


@_register(
    "search_notes",
    "Search personal notes using fuzzy text matching (ripgrep) and/or vector search (sqlite-vec). "
    "Returns deduplicated matching chunks with file paths, line numbers, and preview text. "
    "Use fuzzy for exact/substring queries, vector for semantic/conceptual queries.",
    {
        "type": "object",
        "properties": {
            "query": {
                "type": "string",
                "description": "The search query. Supports ripgrep regex syntax for fuzzy. Free-form text for vector.",
            },
            "fuzzy": {
                "type": "boolean",
                "description": "Enable fuzzy (ripgrep) search. Fast and good for exact terms.",
                "default": True,
            },
            "vector": {
                "type": "boolean",
                "description": "Enable vector (semantic) search via the embedding model. Slower but finds conceptually related content.",
                "default": False,
            },
        },
        "required": ["query"],
    },
)
def _search_notes_handler(config: dict, arguments: dict) -> str:
    query = arguments["query"]
    fuzzy = arguments.get("fuzzy", True)
    vector = arguments.get("vector", False)
    notes_dir = Path(config["notes_dir"])
    file_globs = config.get("file_globs", ["*.md", "*.norg"])
    db_config = config.get("db", {})
    db_path = db_config.get("sqlite_vec_path")
    extension_path = db_config.get("sqlite_vec_extension_path")
    search_config = config.get("search", {})
    embedding_limit = search_config.get("embedding_search_limit", 10)

    results: list[dict] = []

    if fuzzy and query:
        results.extend(ns_search._fuzzy_search(query, notes_dir, file_globs))

    if vector and query:
        try:
            from . import embed as ns_embed

            embedding_config = config.get("embedding", {})
            embedder = ns_embed.Embedder(
                model_path=embedding_config.get("model_path", ""),
                n_ctx=embedding_config.get("n_ctx", 512),
                n_threads=embedding_config.get("n_threads", 0),
                n_batch=embedding_config.get("batch_size", 32),
                verbose=config.get("verbose", False),
            )
            query_embedding = embedder.embed([query])[0]

            conn = ns_db.get_connection(db_path, extension_path)
            vector_results = ns_db.search_vectors(
                conn, query_embedding, limit=embedding_limit
            )
            conn.close()

            for vr in vector_results:
                chunk_text = ns_search._get_chunk_text_by_id(
                    Path(vr["file_path"]), vr["header_path"]
                )
                results.append(
                    {
                        "file_path": vr["file_path"],
                        "line_start": vr["line_start"],
                        "line_end": vr["line_end"],
                        "header_path": vr["header_path"],
                        "preview": chunk_text[:200]
                        + ("..." if len(chunk_text) > 200 else ""),
                        "search_type": "vector",
                        "score": vr.get("distance", 0),
                    }
                )
        except Exception as e:
            logger.error("Vector search failed: %s", e)

    if not results:
        return "No results found."

    seen: set[tuple[str, str]] = set()
    deduped = []
    for r in results:
        key = (r["file_path"], r["header_path"])
        if key not in seen:
            seen.add(key)
            deduped.append(r)

    lines = []
    for r in deduped:
        file_path = r["file_path"]
        file_rel = file_path
        try:
            file_rel = str(Path(file_path).relative_to(notes_dir.resolve()))
        except ValueError:
            pass
        header = r.get("header_path", "")
        line_start = r.get("line_start", 1)
        preview = r.get("preview", "").strip()

        heading = f"### {file_rel}"
        if header:
            heading += f" — {header}"
        heading += f" (line {line_start})"

        lines.append(heading)
        lines.append("")
        if preview:
            lines.append("```")
            lines.append(preview)
            lines.append("```")
        lines.append("")

    return "\n".join(lines)


@_register(
    "list_notes",
    "List all indexed note chunks from the database. "
    "Returns each chunk with its file path, header breadcrumbs, and line range. "
    "Use this to discover what notes are available.",
    {
        "type": "object",
        "properties": {},
        "required": [],
    },
)
def _list_notes_handler(config: dict, arguments: dict) -> str:
    db_config = config.get("db", {})
    db_path = db_config.get("sqlite_vec_path")
    extension_path = db_config.get("sqlite_vec_extension_path")

    conn = ns_db.get_connection(db_path, extension_path)
    chunks = ns_db.get_all_chunks(conn, limit=200)
    conn.close()

    if not chunks:
        return "No indexed notes found. Run `notesearch ingest` first."

    lines = []
    notes_dir = Path(config["notes_dir"]).resolve()
    for c in chunks:
        try:
            rel = str(Path(c["file_path"]).resolve().relative_to(notes_dir))
        except ValueError:
            rel = c["file_path"]
        header = c.get("header_path", "")
        line_start = c.get("line_start", 1)
        line_end = c.get("line_end", line_start)

        line = f"- **{rel}**"
        if header:
            line += f" > {header}"
        line += f" (lines {line_start}–{line_end})"
        lines.append(line)

    return "### Indexed notes\n\n" + "\n".join(lines)


@_register(
    "read_file",
    "Read the full contents of a note file. Returns the complete file text.",
    {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "File path relative to notes_dir. E.g. 'programming-languages.md' or 'subdir/file.norg'.",
            }
        },
        "required": ["path"],
    },
)
def _read_file_handler(config: dict, arguments: dict) -> str:
    notes_dir = Path(config["notes_dir"]).resolve()
    rel = arguments["path"]
    full = (notes_dir / rel).resolve()

    if not str(full).startswith(str(notes_dir) + os.sep) and full != notes_dir:
        return f"Error: path escapes notes directory: {rel}"

    if not full.exists():
        return f"Error: file not found: {rel}"

    if not full.is_file():
        return f"Error: not a regular file: {rel}"

    try:
        content = full.read_text()
    except Exception as e:
        return f"Error reading file: {e}"

    return content


@_register(
    "list_files",
    "List all note files tracked by the database (deduplicated by file path). "
    "Returns each unique file path. Useful to see what's been ingested.",
    {
        "type": "object",
        "properties": {},
        "required": [],
    },
)
def _list_files_handler(config: dict, arguments: dict) -> str:
    db_config = config.get("db", {})
    db_path = db_config.get("sqlite_vec_path")
    extension_path = db_config.get("sqlite_vec_extension_path")

    conn = ns_db.get_connection(db_path, extension_path)
    chunks = ns_db.get_all_chunks(conn, limit=500)
    conn.close()

    files: dict[str, int] = {}
    notes_dir = Path(config["notes_dir"]).resolve()
    for c in chunks:
        try:
            rel = str(Path(c["file_path"]).resolve().relative_to(notes_dir))
        except ValueError:
            rel = c["file_path"]
        files[rel] = files.get(rel, 0) + 1

    if not files:
        return "No indexed files found. Run `notesearch ingest` first."

    lines = []
    for fname, count in sorted(files.items()):
        lines.append(f"- **{fname}** ({count} chunks)")

    return "### Tracked note files\n\n" + "\n".join(lines)


def _make_tools_list() -> list[dict[str, Any]]:
    return [
        {
            "name": t["name"],
            "description": t["description"],
            "inputSchema": t["inputSchema"],
        }
        for t in TOOLS.values()
    ]


def _format_response(msg_id: Any, result: dict | str | None) -> str:
    """Format a JSON-RPC response or error."""
    if isinstance(result, dict) and "error" in result:
        return json.dumps({"jsonrpc": "2.0", "id": msg_id, "error": result["error"]})
    return json.dumps({"jsonrpc": "2.0", "id": msg_id, "result": result})


def handle_message(msg: dict[str, Any], config: dict) -> Optional[str]:
    """Handle a single JSON-RPC message. Returns the response JSON string, or None for notifications."""
    method = msg.get("method")
    msg_id = msg.get("id")

    if method == "initialize":
        return _format_response(
            msg_id,
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "notesearch", "version": "1.1.0"},
            },
        )

    if method == "tools/list":
        return _format_response(msg_id, {"tools": _make_tools_list()})

    if method == "tools/call":
        tool_name = msg["params"]["name"]
        arguments = msg["params"].get("arguments", {})

        if tool_name not in TOOLS:
            return _format_response(
                msg_id,
                {"error": {"code": -32601, "message": f"Unknown tool: {tool_name}"}},
            )

        try:
            handler = TOOLS[tool_name]["handler"]
            text = handler(config, arguments)
            return _format_response(
                msg_id,
                {"content": [{"type": "text", "text": text}]},
            )
        except Exception as e:
            logger.error("Tool %s failed: %s", tool_name, e)
            return _format_response(
                msg_id,
                {"error": {"code": -32603, "message": str(e)}},
            )

    if method == "notifications/initialized":
        return None

    return _format_response(
        msg_id,
        {"error": {"code": -32601, "message": f"Unknown method: {method}"}},
    )


def run_stdio(config: dict) -> None:
    """Run the MCP server over stdio (JSON-RPC, one message per line)."""
    logger.info("MCP server starting (stdio transport)")

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue

        try:
            msg = json.loads(line)
        except json.JSONDecodeError:
            logger.warning("Invalid JSON-RPC message received")
            continue

        response = handle_message(msg, config)
        if response is not None:
            sys.stdout.write(response + "\n")
            sys.stdout.flush()

    logger.info("MCP server stopped")
