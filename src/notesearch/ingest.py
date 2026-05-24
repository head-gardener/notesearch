"""Ingest notes into the vector database."""

import hashlib
import logging
from pathlib import Path

from . import parse, db, embed

logger = logging.getLogger(__name__)


def ingest_notes(config: dict, full_reindex: bool = False) -> None:
    """
    Ingest notes from the configured notes directory into the vector database.

    Args:
        config: Configuration dictionary.
        full_reindex: If True, reindex all notes ignoring stored hashes.
    """
    notes_dir = Path(config["notes_dir"])
    if not notes_dir.is_dir():
        logger.error(f"Notes directory does not exist: {notes_dir}")
        return

    hash_algo = config.get("hash_algorithm", "sha1")
    hash_func = getattr(hashlib, hash_algo, None)
    if hash_func is None:
        logger.error(f"Unsupported hash algorithm: {hash_algo}")
        return

    file_globs = config.get("file_globs", ["*.md", "*.norg"])
    files_to_process = []
    for pattern in file_globs:
        files_to_process.extend(notes_dir.rglob(pattern))

    logger.info(f"Found {len(files_to_process)} files to process.")

    db_path = config["db"]["sqlite_vec_path"]
    db_exists_before = Path(db_path).exists()

    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    extension_path = config.get("db", {}).get("sqlite_vec_extension_path")
    conn = db.get_connection(db_path, extension_path=extension_path)

    db.initialize_database(conn)

    if full_reindex:
        logger.info("Full reindex requested: deleting all existing chunks.")
        cursor = conn.cursor()
        cursor.execute("DELETE FROM note_chunks")
        conn.commit()

    embedding_config = config.get("embedding", {})
    model_path = embedding_config.get("model_path", "")
    embedder = embed.Embedder(
        model_path=model_path,
        n_ctx=embedding_config.get("n_ctx", 512),
        n_threads=embedding_config.get("n_threads", 0),
        n_batch=embedding_config.get("batch_size", 32),
        verbose=config.get("verbose", False),
    )

    for file_path in files_to_process:
        file_path_str = str(file_path)
        logger.debug(f"Processing file: {file_path_str}")

        try:
            chunks = parse.parse_file(file_path_str)
        except Exception as e:
            logger.error(f"Failed to parse file {file_path_str}: {e}")
            continue

        if not chunks:
            logger.debug(f"No chunks found in {file_path_str}")
            continue

        if not full_reindex and db_exists_before:
            unchanged_chunks = 0
            for chunk in chunks:
                chunk_hash = hash_func(chunk["chunk_text"].encode("utf-8")).hexdigest()
                header_path = chunk["header_breadcrumbs"]
                stored_hash = db.get_chunk_hash_by_file_and_header(
                    conn, file_path_str, header_path
                )
                if stored_hash is not None and stored_hash == chunk_hash:
                    unchanged_chunks += 1
                    logger.debug(
                        f"Chunk '{chunk['header_text']}' in {file_path_str} unchanged"
                    )
                else:
                    logger.debug(
                        f"Chunk '{chunk['header_text']}' in {file_path_str} changed or new"
                    )

            if unchanged_chunks == len(chunks):
                logger.debug(f"File {file_path_str} has no changed chunks. Skipping.")
                continue
            else:
                logger.info(
                    f"File {file_path_str} has {len(chunks) - unchanged_chunks} changed/new chunks (out of {len(chunks)} total)"
                )
        elif not full_reindex and not db_exists_before:
            logger.debug(
                f"Database does not exist yet, will process all chunks in {file_path_str}"
            )

        logger.info(f"Ingesting file: {file_path_str} ({len(chunks)} chunks)")

        import uuid

        chunk_texts = [chunk["chunk_text"] for chunk in chunks]
        try:
            embeddings = embedder.embed(chunk_texts)
        except Exception as e:
            logger.error(f"Failed to generate embeddings for {file_path_str}: {e}")
            continue

        for chunk, embedding in zip(chunks, embeddings):
            chunk_id = str(uuid.uuid4())
            chunk_text = chunk["chunk_text"]
            chunk_hash = hash_func(chunk_text.encode("utf-8")).hexdigest()
            header_path = chunk["header_breadcrumbs"]

            try:
                db.upsert_chunk(
                    conn=conn,
                    chunk_id=chunk_id,
                    file_path=chunk["file_path"],
                    header_path=header_path,
                    line_start=chunk["header_line"],
                    line_end=chunk["header_line"] + len(chunk_text.splitlines()) - 1,
                    header_level=chunk["header_level"],
                    chunk_hash=chunk_hash,
                    embedding=embedding,
                )
            except Exception as e:
                logger.error(f"Failed to upsert chunk for {file_path_str}: {e}")
                continue

        logger.debug(f"Finished ingesting {file_path_str}")

    try:
        db_paths = db.get_all_file_paths(conn)
        orphaned = [p for p in db_paths if not Path(p).exists()]
        if orphaned:
            logger.info(f"Found {len(orphaned)} orphaned file(s) to clean up")
            for p in orphaned:
                db.delete_chunks_for_file(conn, p)
                logger.info(f"Deleted orphaned chunks for: {p}")
        else:
            logger.debug("No orphaned files found")
    except Exception as e:
        logger.error(f"Failed to clean up orphaned files: {e}")

    conn.close()
    logger.info("Ingestion complete.")
