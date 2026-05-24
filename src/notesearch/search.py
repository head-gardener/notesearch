"""Search notes via fzf interface."""

import subprocess
import logging
import os
from typing import List, Dict, Any, Optional, Callable
from pathlib import Path

from . import db, embed

logger = logging.getLogger(__name__)


def search_notes(
    config: dict, query: str, use_vector: bool = False, use_both: bool = False
) -> None:
    """
    Search notes and launch fzf interface.

    Args:
        config: Configuration dictionary.
        query: The search query string.
        use_vector: If True, use vector search only.
        use_both: If True, use both ripgrep and vector search.
    """
    logger.info(
        "Searching for query: %s (vector=%s, both=%s)", query, use_vector, use_both
    )

    # Get search configuration
    search_config = config.get("search", {})
    fuzzy_threshold = search_config.get("fuzzy_search_threshold", 20)
    embedding_limit = search_config.get("embedding_search_limit", 10)
    fzf_path = search_config.get("fzf_path", "fzf")
    editor = search_config.get("editor", os.getenv("EDITOR", "vim"))
    throttle_min_chars = search_config.get("throttle_min_chars", 4)
    throttle_min_words = search_config.get("throttle_min_words", 1)
    preview_command = search_config.get(
        "preview_command", "bat --style=numbers --color=always --line-range {2}:{3} {1}"
    )
    preview_delimiter = search_config.get("preview_delimiter", ":")
    preview_window = search_config.get("preview_window", "right:60%")
    editor_cmd_map = search_config.get(
        "editor_cmd",
        {
            "vim": "vim {file} +{line}",
            "nvim": "nvim {file} +{line}",
            "code": "code --goto {file}:{line}",
        },
    )

    # Get database configuration
    db_config = config.get("db", {})
    db_path = db_config.get("sqlite_vec_path")
    extension_path = db_config.get("sqlite_vec_extension_path")

    # Get notes directory
    notes_dir = Path(config.get("notes_dir", "~/notes")).expanduser()

    # Get file globs
    file_globs = config.get("file_globs", ["*.md", "*.norg"])

    # Build initial results
    logger.info("Building initial results...")
    initial_results = _run_search(
        query,
        config,
        notes_dir,
        file_globs,
        db_path,
        extension_path,
        fuzzy_threshold,
        embedding_limit,
        use_vector,
        use_both,
    )
    if not initial_results:
        print("No results found")
        return
    initial_lines = _format_results(initial_results)

    # Define the search callback for dynamic reloading
    # Suppress INFO logging during callback to avoid output leaking into fzf's TUI
    def search_callback(current_query: str) -> List[str]:
        old_level = logging.getLogger().getEffectiveLevel()
        logging.getLogger().setLevel(logging.WARNING)
        try:
            results = _run_search(
                current_query,
                config,
                notes_dir,
                file_globs,
                db_path,
                extension_path,
                fuzzy_threshold,
                embedding_limit,
                use_vector,
                use_both,
            )
            if not results:
                return []
            return _format_results(results)
        finally:
            logging.getLogger().setLevel(old_level)

    # Launch fzf
    logger.info("Launching fzf...")
    try:
        selected_line = _run_fzf(
            initial_lines,
            fzf_path,
            query,
            search_callback,
            throttle_min_chars,
            throttle_min_words,
            preview_command,
            preview_delimiter,
            preview_window,
        )
        if selected_line is None:
            logger.info("No selection made")
            return

        # Parse the selected line
        parts = selected_line.split(":", 3)  # Split into max 4 parts
        if len(parts) < 3:
            logger.error(f"Could not parse fzf selection: {selected_line}")
            return

        selected_file = parts[0]
        try:
            selected_line_num = int(parts[1])
        except ValueError:
            logger.error(f"Invalid line number in selection: {parts[1]}")
            return

        # Open the file in the editor
        logger.info(f"Opening {selected_file}:{selected_line_num} in {editor}")
        _open_in_editor(selected_file, selected_line_num, editor, editor_cmd_map)

    except Exception as e:
        logger.error(f"Failed to run fzf: {e}")


def _run_search(
    query: str,
    config: dict,
    notes_dir: Path,
    file_globs: List[str],
    db_path: str,
    extension_path: Optional[str],
    fuzzy_threshold: int,
    embedding_limit: int,
    use_vector: bool = False,
    use_both: bool = False,
) -> List[Dict[str, Any]]:
    """Run fuzzy and/or vector search based on flags, return deduplicated results."""

    # Vector-only with no query: list all indexed chunks
    if use_vector and not use_both and not query:
        logger.info("No query provided, listing all indexed chunks...")
        try:
            conn = db.get_connection(db_path, extension_path)
            all_chunks = db.get_all_chunks(conn)
            conn.close()
            results = []
            for chunk in all_chunks:
                chunk_text = _get_chunk_text_by_id(
                    Path(chunk["file_path"]), chunk["header_path"]
                )
                results.append(
                    {
                        "file_path": chunk["file_path"],
                        "line_start": chunk["line_start"],
                        "line_end": chunk["line_end"],
                        "header_path": chunk["header_path"],
                        "header_level": chunk["header_level"],
                        "preview": chunk_text[:200]
                        + ("..." if len(chunk_text) > 200 else ""),
                        "search_type": "vector",
                        "score": 0,
                    }
                )
            return results
        except Exception as e:
            logger.error(f"Failed to list all chunks: {e}")
            return []

    do_fuzzy = not use_vector or use_both
    do_vector = (use_vector or use_both) and bool(query)

    logger.info(f"Fuzzy search: {do_fuzzy}, Vector search: {do_vector}")

    results: List[Dict[str, Any]] = []

    if do_fuzzy:
        if query:
            logger.info("Performing fuzzy search with ripgrep...")
            fuzzy_results = _fuzzy_search(query, notes_dir, file_globs)
            results.extend(fuzzy_results)
            logger.info(f"Fuzzy search found {len(fuzzy_results)} results")
        else:
            logger.info("No query provided, listing all notes...")
            fuzzy_results = _fuzzy_search("", notes_dir, file_globs)
            results.extend(fuzzy_results)
            logger.info(f"Found {len(fuzzy_results)} note lines")

    if do_vector:
        logger.info("Performing vector search...")
        try:
            vector_results = _vector_search(
                query, config, db_path, extension_path, embedding_limit
            )
            results.extend(vector_results)
            logger.info(f"Vector search found {len(vector_results)} results")
        except Exception as e:
            logger.error(f"Vector search failed: {e}")

    # Deduplicate
    seen = set()
    deduped = []
    for r in results:
        key = (r["file_path"], r["header_path"])
        if key not in seen:
            seen.add(key)
            deduped.append(r)

    logger.info(f"After deduplication: {len(deduped)} results")
    return deduped


def _format_results(results: List[Dict[str, Any]]) -> List[str]:
    """Format search results into fzf lines."""
    lines = []
    for r in results:
        preview = r.get("preview", "").replace("\n", " ")[:100]
        line_start = r.get("line_start", 1)
        line_end = r.get("line_end", line_start)
        lines.append(
            f"{r['file_path']}:{line_start}:{line_end}:{r['header_path']}:{preview}"
        )
    return lines


def _fuzzy_search(
    query: str, notes_dir: Path, file_globs: List[str]
) -> List[Dict[str, Any]]:
    """
    Perform fuzzy search using ripgrep on the raw files.

    Returns a list of result dictionaries.
    """
    import subprocess

    results = []

    # Build the rg command
    cmd = [
        "rg",
        "--line-number",
        "--no-heading",
        "--color=never",
        "--with-filename",
        "-i",
    ]

    # Add file globs
    for pattern in file_globs:
        cmd.extend(["-g", pattern])

    # Add the query
    cmd.append(query)

    # Run in the notes directory
    cmd.append(".")

    logger.debug(f"Running ripgrep command: {' '.join(cmd)}")

    try:
        # Change to notes directory
        result = subprocess.run(
            cmd,
            cwd=notes_dir,
            capture_output=True,
            text=True,
            timeout=30,  # 30 second timeout
        )

        if result.returncode not in (0, 1):  # rg returns 1 when no matches found
            if result.returncode == 1:
                logger.info("Ripgrep found no matches")
                return []
            else:
                logger.error(
                    f"Ripgrep failed with return code {result.returncode}: {result.stderr}"
                )
                return []

        # Parse output: each line is "file:line:match_text"
        for line in result.stdout.strip().split("\n"):
            if not line:
                continue

            parts = line.split(":", 2)  # Split into max 3 parts
            if len(parts) < 3:
                continue

            file_path = parts[0]
            try:
                line_num = int(parts[1])
            except ValueError:
                continue

            resolved_path_obj = Path(notes_dir / file_path).resolve()

            # Get the header breadcrumbs for this line
            header_breadcrumbs = _get_header_breadcrumbs_for_line(
                resolved_path_obj, line_num
            )

            # Get some context around the match for preview
            preview = _get_context_around_line(
                resolved_path_obj, line_num, context_lines=2
            )

            resolved_path = str(resolved_path_obj)

            results.append(
                {
                    "file_path": resolved_path,
                    "line_start": line_num,
                    "line_end": line_num,  # For fuzzy search, we just have a single line
                    "header_path": header_breadcrumbs,
                    "header_level": 0,  # Not applicable for fuzzy search
                    "preview": preview,
                    "search_type": "fuzzy",
                    "score": 0,  # Placeholder score
                }
            )

    except subprocess.TimeoutExpired:
        logger.error("Ripgrep command timed out")
    except Exception as e:
        logger.error(f"Error running ripgrep: {e}")

    return results


def _get_header_breadcrumbs_for_line(file_path: Path, line_num: int) -> str:
    """
    Get the header breadcrumbs for a specific line in a file.

    Returns a string like "Introduction##Subsection##Subsubsection"
    """
    if not file_path.exists():
        return ""

    try:
        from . import parse

        chunks = parse.parse_file(str(file_path))

        # Find which chunk contains this line
        for chunk in chunks:
            chunk_start = chunk.get("header_line", 1)
            chunk_end = (
                chunk.get("header_line", 1)
                + len(chunk.get("chunk_text", "").splitlines())
                - 1
            )

            if chunk_start <= line_num <= chunk_end:
                return chunk.get("header_breadcrumbs", "")

        # If not found in any chunk, return empty string
        return ""
    except Exception as e:
        logger.debug(f"Could not parse file {file_path} for header breadcrumbs: {e}")
        return ""


def _get_context_around_line(
    file_path: Path, line_num: int, context_lines: int = 2
) -> str:
    """
    Get context around a specific line in a file.

    Returns a string with the context.
    """
    if not file_path.exists():
        return ""

    try:
        lines = file_path.read_text(encoding="utf-8").splitlines()

        # Convert to 0-indexed
        zero_based_line = line_num - 1

        start_line = max(0, zero_based_line - context_lines)
        end_line = min(len(lines), zero_based_line + context_lines + 1)

        context_lines_list = lines[start_line:end_line]
        return "\n".join(context_lines_list)
    except Exception as e:
        logger.debug(f"Could not get context for line {line_num} in {file_path}: {e}")
        return ""


def _vector_search(
    query: str, config: dict, db_path: str, extension_path: Optional[str], limit: int
) -> List[Dict[str, Any]]:
    """
    Perform vector search using the embedder and database.

    Returns a list of result dictionaries.
    """
    from . import db

    results = []

    # Initialize embedder
    try:
        embedding_config = config.get("embedding", {})
        embedder = embed.Embedder(
            model_path=embedding_config.get("model_path", ""),
            n_ctx=embedding_config.get("n_ctx", 512),
            n_threads=embedding_config.get("n_threads", 0),
            n_batch=embedding_config.get("batch_size", 32),
            verbose=config.get("verbose", False),
        )
    except Exception as e:
        logger.error(f"Failed to initialize embedder: {e}")
        return results

    # Generate query embedding
    try:
        query_embedding = embedder.embed([query])[
            0
        ]  # embed returns a list of embeddings
    except Exception as e:
        logger.error(f"Failed to generate query embedding: {e}")
        return results

    # Search the database
    try:
        conn = db.get_connection(db_path, extension_path)
        vector_results = db.search_vectors(conn, query_embedding, limit=limit)
        conn.close()

        # Convert to our result format
        for result in vector_results:
            # Get the chunk text for preview
            chunk_text = _get_chunk_text_by_id(
                Path(result["file_path"]), result["header_path"]
            )

            results.append(
                {
                    "file_path": result["file_path"],
                    "line_start": result["line_start"],
                    "line_end": result["line_end"],
                    "header_path": result["header_path"],
                    "header_level": result["header_level"],
                    "preview": chunk_text[:200]
                    + ("..." if len(chunk_text) > 200 else ""),
                    "search_type": "vector",
                    "score": result.get("distance", 0),  # Lower distance is better
                }
            )

    except Exception as e:
        logger.error(f"Error during vector search: {e}")

    return results


def _get_chunk_text_by_id(file_path: Path, header_path: str) -> str:
    """
    Get the chunk text for a specific file and header path.
    """
    if not file_path.exists():
        return ""

    try:
        from . import parse

        chunks = parse.parse_file(str(file_path))

        # Find the chunk with matching header path
        for chunk in chunks:
            if chunk.get("header_breadcrumbs") == header_path:
                return chunk.get("chunk_text", "")

        return ""
    except Exception as e:
        logger.debug(
            f"Could not get chunk text for {file_path} header {header_path}: {e}"
        )
        return ""


def _run_fzf(
    lines: List[str],
    fzf_path: str,
    query: str,
    search_fn: Callable[[str], List[str]],
    throttle_min_chars: int = 4,
    throttle_min_words: int = 1,
    preview_command: str = "cat {1}",
    preview_delimiter: str = ":",
    preview_window: str = "right:60%",
) -> Optional[str]:
    """
    Run fzf with dynamic search via --listen API.

    Uses fzf's HTTP listen server to poll the query and reload results
    with throttled search (configurable via throttle_min_chars / throttle_min_words).
    """
    import tempfile
    import time
    import json
    import urllib.request
    import urllib.parse

    if not lines:
        return None

    # Create a temp file for the port
    port_file = tempfile.NamedTemporaryFile(mode="w", delete=False, suffix=".port")
    port_file.close()

    # Prepare fzf command
    cmd = [
        fzf_path,
        "--listen",
        "0",
        "--bind",
        f"start:execute-silent:echo $FZF_PORT > {port_file.name}",
        "--query",
        query,
        "--phony",
        "--no-select-1",
        "--no-exit-0",
        "--height",
        "40%",
        "--reverse",
        "--delimiter",
        preview_delimiter,
        "--preview-window",
        "right:60%",
        "--preview",
        preview_command,
    ]

    logger.debug(f"Running fzf command: {' '.join(cmd)}")

    temp_files: List[str] = []

    try:
        # Start fzf as a subprocess
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        # Send initial lines to stdin
        assert proc.stdin is not None
        proc.stdin.write("\n".join(lines))
        proc.stdin.close()

        # Wait for the port file (up to 5 seconds)
        port = None
        for _ in range(50):
            try:
                with open(port_file.name) as f:
                    port = int(f.read().strip())
                    break
            except (ValueError, IOError):
                pass
            time.sleep(0.1)

        try:
            os.unlink(port_file.name)
        except OSError:
            pass

        if port is None:
            logger.error("Failed to get fzf listen port")
            proc.kill()
            return None

        base_url = f"http://localhost:{port}"

        # Watcher loop: poll query, throttle, reload
        trigger_query_len = len(query) if query else 0
        trigger_word_count = len(query.split()) if query else 0
        search_busy = False

        while proc.poll() is None:
            time.sleep(0.15)

            try:
                resp = urllib.request.urlopen(f"{base_url}/", timeout=1)
                state = json.loads(resp.read())
            except Exception:
                continue

            current_query = state.get("query", "")
            current_len = len(current_query)
            current_words = len(current_query.split()) if current_query else 0

            if search_busy or not current_query:
                continue

            delta_chars = abs(current_len - trigger_query_len)
            delta_words = current_words - trigger_word_count

            if delta_chars >= throttle_min_chars or delta_words >= throttle_min_words:
                search_busy = True
                new_lines = search_fn(current_query)
                search_busy = False

                if new_lines:
                    results_file = tempfile.NamedTemporaryFile(
                        mode="w", delete=False, suffix=".fzf"
                    )
                    temp_files.append(results_file.name)
                    for line in new_lines:
                        results_file.write(line + "\n")
                    results_file.close()

                    action = f"reload(cat {results_file.name})"
                    req = urllib.request.Request(
                        f"{base_url}/",
                        data=action.encode(),
                        method="POST",
                    )
                    resp = urllib.request.urlopen(req, timeout=2)
                    resp.read()  # consume body to prevent output leaking

                trigger_query_len = current_len
                trigger_word_count = current_words

        # fzf has exited, get the selection
        stdout, _ = proc.communicate()
        selected = stdout.strip()

        return selected if selected else None

    except Exception as e:
        logger.error(f"Error running fzf: {e}")
        return None
    finally:
        for f in temp_files:
            try:
                os.unlink(f)
            except OSError:
                pass


def _open_in_editor(
    file_path: str, line_num: int, editor: str, editor_cmd_map: dict
) -> None:
    """
    Open the specified file at the given line in the editor.
    """
    import subprocess

    # Get the appropriate command template
    cmd_template = editor_cmd_map.get(
        editor, editor_cmd_map.get("vim", "vim {file} +{line}")
    )

    # Format the command
    try:
        cmd = cmd_template.format(file=file_path, line=line_num)
    except KeyError as e:
        logger.error(f"Missing placeholder in editor command template: {e}")
        # Fallback to simple format
        cmd = f"{editor} {file_path} +{line_num}"

    # Split into list for subprocess
    cmd_parts = cmd.split()

    logger.debug(f"Running editor command: {' '.join(cmd_parts)}")

    try:
        # Run the editor (this will block until the editor is closed)
        subprocess.run(cmd_parts, check=True)
        logger.info("Editor closed")
    except subprocess.CalledProcessError as e:
        logger.error(f"Editor exited with error code {e.returncode}")
    except FileNotFoundError:
        logger.error(f"Editor not found: {editor}")
    except Exception as e:
        logger.error(f"Error running editor: {e}")
