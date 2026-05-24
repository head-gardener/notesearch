"""Database operations for note-search using SQLite and sqlite-vec extension."""

import sqlite3
import logging
import os
from typing import List, Dict, Any, Optional

logger = logging.getLogger(__name__)

# We'll try to load the sqlite-vec extension. The extension name might vary.
# On some systems, it's called 'vec0', on others it might be 'sqlite_vec'.
# We'll try a few common names.
EXTENSION_NAMES = ["vec0", "sqlite_vec"]


def get_connection(
    db_path: str, extension_path: Optional[str] = None
) -> sqlite3.Connection:
    """
    Create a connection to the SQLite database and load the sqlite-vec extension.

    Args:
        db_path: Path to the SQLite database file.
        extension_path: Optional absolute path to the sqlite-vec extension file.
                       If provided, this will be used instead of searching for the extension.

    Returns:
        A sqlite3.Connection object with the sqlite-vec extension loaded.
    """
    conn = sqlite3.connect(db_path)
    # Enable loading extensions
    conn.enable_load_extension(True)

    # Try to load the sqlite-vec extension
    loaded = False

    # If an explicit extension path is provided, try to load it first
    if extension_path:
        if os.path.isfile(extension_path):
            try:
                # Load the extension by providing the full path
                conn.load_extension(extension_path)
                logger.info(
                    f"Loaded sqlite-vec extension from explicit path: {extension_path}"
                )
                loaded = True
            except sqlite3.OperationalError as e:
                logger.debug(
                    f"Failed to load extension from explicit path {extension_path}: {e}"
                )
        else:
            logger.warning(
                f"Explicit sqlite-vec extension path does not exist: {extension_path}"
            )

    # If not loaded yet, try the common extension names
    if not loaded:
        for ext_name in EXTENSION_NAMES:
            try:
                conn.load_extension(ext_name)
                logger.info(f"Loaded sqlite-vec extension: {ext_name}")
                loaded = True
                break
            except sqlite3.OperationalError as e:
                logger.debug(f"Failed to load extension {ext_name}: {e}")

    if not loaded:
        logger.warning(
            "Could not load sqlite-vec extension. Vector search will not be available. "
            "Please ensure the sqlite-vec extension is installed and accessible."
        )
    # Always turn off extension loading for security after loading what we need
    conn.enable_load_extension(False)
    return conn


def initialize_database(conn: sqlite3.Connection) -> None:
    """
    Create the note_chunks table if it doesn't exist.

    Args:
        conn: An active SQLite connection.
    """
    cursor = conn.cursor()
    # Check if the table already exists
    cursor.execute(
        """
        SELECT name FROM sqlite_master WHERE type='table' AND name='note_chunks'
        """
    )
    if cursor.fetchone():
        logger.debug("Table note_chunks already exists.")
        return

    # Create the table
    cursor.execute(
        """
        CREATE TABLE note_chunks (
            id TEXT PRIMARY KEY,
            file_path TEXT NOT NULL,
            header_path TEXT NOT NULL,
            line_start INTEGER NOT NULL,
            line_end INTEGER NOT NULL,
            header_level INTEGER NOT NULL,
            chunk_hash TEXT NOT NULL,
            embedding BLOB NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
        """
    )
    # Create an index on file_path for faster lookups by file
    cursor.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_note_chunks_file_path ON note_chunks(file_path)
        """
    )
    # Create an index on chunk_hash for deduplication (if we want to avoid same content in different places)
    cursor.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_note_chunks_chunk_hash ON note_chunks(chunk_hash)
        """
    )
    conn.commit()
    logger.info("Database table 'note_chunks' initialized.")


def upsert_chunk(
    conn: sqlite3.Connection,
    chunk_id: str,
    file_path: str,
    header_path: str,
    line_start: int,
    line_end: int,
    header_level: int,
    chunk_hash: str,
    embedding: List[float],
) -> None:
    """
    Insert or update a chunk in the database.

    Args:
        conn: An active SQLite connection.
        chunk_id: Unique identifier for the chunk (UUID).
        file_path: Path to the note file.
        header_path: Breadcrumbs of the header (e.g., "Introduction##Subsection").
        line_start: Starting line number (1-indexed) of the chunk.
        line_end: Ending line number (1-indexed) of the chunk.
        header_level: The level of the header (1 for top-level, 2 for subheader, etc.).
        chunk_hash: Hash of the chunk text (using the configured hash algorithm).
        embedding: The embedding vector as a list of floats.
    """
    # Convert the list of floats to a bytes object (assuming float32)
    import struct

    embedding_blob = struct.pack(f"{len(embedding)}f", *embedding)

    cursor = conn.cursor()
    cursor.execute(
        """
        INSERT INTO note_chunks (
            id, file_path, header_path, line_start, line_end, header_level,
            chunk_hash, embedding, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
        ON CONFLICT(id) DO UPDATE SET
            file_path=excluded.file_path,
            header_path=excluded.header_path,
            line_start=excluded.line_start,
            line_end=excluded.line_end,
            header_level=excluded.header_level,
            chunk_hash=excluded.chunk_hash,
            embedding=excluded.embedding,
            updated_at=CURRENT_TIMESTAMP
        """,
        (
            chunk_id,
            file_path,
            header_path,
            line_start,
            line_end,
            header_level,
            chunk_hash,
            embedding_blob,
        ),
    )
    conn.commit()
    logger.debug(f"Upserted chunk {chunk_id} for file {file_path}")


def delete_chunks_for_file(conn: sqlite3.Connection, file_path: str) -> None:
    """
    Delete all chunks associated with a given file path.

    Args:
        conn: An active SQLite connection.
        file_path: Path to the note file whose chunks should be deleted.
    """
    cursor = conn.cursor()
    cursor.execute(
        """
        DELETE FROM note_chunks WHERE file_path = ?
        """,
        (file_path,),
    )
    conn.commit()
    logger.debug(f"Deleted chunks for file {file_path}")


def get_chunk_hashes_for_file(
    conn: sqlite3.Connection, file_path: str
) -> Dict[str, str]:
    """
    Get a mapping of chunk_id to chunk_hash for all chunks of a given file.

    Args:
        conn: An active SQLite connection.
        file_path: Path to the note file.

    Returns:
        A dictionary mapping chunk_id to chunk_hash.
    """
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT id, chunk_hash FROM note_chunks WHERE file_path = ?
        """,
        (file_path,),
    )
    return {row[0]: row[1] for row in cursor.fetchall()}


def get_chunk_hash_by_file_and_header(
    conn: sqlite3.Connection, file_path: str, header_path: str
) -> Optional[str]:
    """
    Get the chunk hash for a specific file and header path.

    Args:
        conn: An active SQLite connection.
        file_path: Path to the note file.
        header_path: Header breadcrumbs (e.g., "Introduction##Subsection").

    Returns:
        The chunk hash if found, None otherwise.
    """
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT chunk_hash FROM note_chunks WHERE file_path = ? AND header_path = ?
        """,
        (file_path, header_path),
    )
    row = cursor.fetchone()
    return row[0] if row else None


def get_all_chunk_ids(conn: sqlite3.Connection) -> List[str]:
    """
    Get all chunk IDs in the database.

    Args:
        conn: An active SQLite connection.

    Returns:
        A list of chunk IDs.
    """
    cursor = conn.cursor()
    cursor.execute("SELECT id FROM note_chunks")
    return [row[0] for row in cursor.fetchall()]


def search_vectors(
    conn: sqlite3.Connection,
    embedding: List[float],
    limit: int = 10,
) -> List[Dict[str, Any]]:
    """
    Search for the nearest neighbor vectors using the sqlite-vec extension.

    Args:
        conn: An active SQLite connection with the sqlite-vec extension loaded.
        embedding: The query embedding as a list of floats.
        limit: The maximum number of results to return.

    Returns:
        A list of dictionaries, each representing a chunk with its metadata and distance.
    """
    # Convert the embedding to a blob of float32
    import struct

    query_blob = struct.pack(f"{len(embedding)}f", *embedding)

    cursor = conn.cursor()
    # Use vec_distance_cosine (cosine similarity distance) from sqlite-vec.
    # Other options: vec_distance_l2 (Euclidean), vec_distance_l1 (Manhattan).
    try:
        cursor.execute(
            """
            SELECT
                id, file_path, header_path, line_start, line_end, header_level,
                chunk_hash,
                vec_distance_cosine(embedding, ?) AS distance
            FROM note_chunks
            ORDER BY distance
            LIMIT ?
            """,
            (query_blob, limit),
        )
    except sqlite3.OperationalError as e:
        logger.error(f"Failed to execute vector search: {e}")
        raise

    results = []
    for row in cursor.fetchall():
        results.append(
            {
                "id": row[0],
                "file_path": row[1],
                "header_path": row[2],
                "line_start": row[3],
                "line_end": row[4],
                "header_level": row[5],
                "chunk_hash": row[6],
                "distance": row[7],
            }
        )
    return results


def get_all_chunks(conn: sqlite3.Connection, limit: int = 500) -> List[Dict[str, Any]]:
    """
    Retrieve all chunks from the database (for listing when no query is given).

    Args:
        conn: An active SQLite connection.
        limit: Maximum number of chunks to return.

    Returns:
        A list of chunk dictionaries with the same keys as search_vectors.
    """
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT id, file_path, header_path, line_start, line_end, header_level, chunk_hash
        FROM note_chunks
        ORDER BY file_path, line_start
        LIMIT ?
        """,
        (limit,),
    )
    results = []
    for row in cursor.fetchall():
        results.append(
            {
                "id": row[0],
                "file_path": row[1],
                "header_path": row[2],
                "line_start": row[3],
                "line_end": row[4],
                "header_level": row[5],
                "chunk_hash": row[6],
                "distance": 0,
            }
        )
    return results


def get_all_file_paths(conn: sqlite3.Connection) -> List[str]:
    """
    Get all unique file paths stored in the database.

    Args:
        conn: An active SQLite connection.

    Returns:
        A list of unique file path strings.
    """
    cursor = conn.cursor()
    cursor.execute("SELECT DISTINCT file_path FROM note_chunks")
    return [row[0] for row in cursor.fetchall()]


def get_chunk_by_id(
    conn: sqlite3.Connection, chunk_id: str
) -> Optional[Dict[str, Any]]:
    """
    Retrieve a chunk by its ID.

    Args:
        conn: An active SQLite connection.
        chunk_id: The ID of the chunk to retrieve.

    Returns:
        A dictionary with the chunk's metadata, or None if not found.
    """
    cursor = conn.cursor()
    cursor.execute(
        """
        SELECT
            id, file_path, header_path, line_start, line_end, header_level,
            chunk_hash
        FROM note_chunks
        WHERE id = ?
        """,
        (chunk_id,),
    )
    row = cursor.fetchone()
    if row is None:
        return None
    return {
        "id": row[0],
        "file_path": row[1],
        "header_path": row[2],
        "line_start": row[3],
        "line_end": row[4],
        "header_level": row[5],
        "chunk_hash": row[6],
    }
