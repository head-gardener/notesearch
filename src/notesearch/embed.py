"""Generate embeddings using llama-cpp-python."""

import os
import sys
import logging
from contextlib import contextmanager
from typing import List

logger = logging.getLogger(__name__)

try:
    from llama_cpp import Llama

    LLAMA_CPP_AVAILABLE = True
except ImportError:
    LLAMA_CPP_AVAILABLE = False
    Llama = None  # type: ignore
    logger.warning(
        "llama_cpp package is not installed. Embedding functionality will be unavailable. "
        "Install it with: pip install llama-cpp-python"
    )


@contextmanager
def _suppress_output():
    """Redirect stdout/stderr at the OS fd level to suppress C-level output."""
    sys.stdout.flush()
    sys.stderr.flush()
    old_out = os.dup(1)
    old_err = os.dup(2)
    null = os.open(os.devnull, os.O_WRONLY)
    os.dup2(null, 1)
    os.dup2(null, 2)
    try:
        yield
    finally:
        os.dup2(old_out, 1)
        os.dup2(old_err, 2)
        os.close(null)
        os.close(old_out)
        os.close(old_err)


class Embedder:
    """
    A wrapper around llama_cpp.Llama for generating embeddings.
    The model is loaded once and reused for multiple embedding calls.
    If the model is not available, a dummy embedder is used that returns zero vectors.
    """

    def __init__(
        self,
        model_path: str,
        n_ctx: int = 512,
        n_threads: int = 0,
        n_batch: int = 32,
        verbose: bool = False,
    ):
        """
        Initialize the embedder.

        Args:
            model_path: Path to the GGML model file.
            n_ctx: Context size for the model.
            n_threads: Number of threads to use (0 means use all available).
            n_batch: Batch size for processing.
            verbose: If True, show llama C-level output.
        """
        self.model_path = model_path
        self.n_ctx = n_ctx
        self.n_threads = n_threads
        self.n_batch = n_batch
        self.verbose = verbose
        self.dimension = 768  # Default embedding dimension, assuming a common size

        if LLAMA_CPP_AVAILABLE and Llama is not None and os.path.isfile(model_path):
            logger.info(f"Loading model from {model_path}")
            if verbose:
                self.model = Llama(
                    model_path=model_path,
                    n_ctx=n_ctx,
                    n_threads=n_threads,
                    n_batch=n_batch,
                    logits_all=False,
                    embedding=True,
                    verbose=True,
                )
            else:
                with _suppress_output():
                    self.model = Llama(
                        model_path=model_path,
                        n_ctx=n_ctx,
                        n_threads=n_threads,
                        n_batch=n_batch,
                        logits_all=False,
                        embedding=True,
                        verbose=False,
                    )
            # Determine embedding dimension dynamically from the model
            try:
                if verbose:
                    sample = self.model.embed("test")
                else:
                    with _suppress_output():
                        sample = self.model.embed("test")
                if sample:
                    self.dimension = len(sample)
                    logger.info(f"Detected embedding dimension: {self.dimension}")
                else:
                    logger.warning(
                        "Could not determine embedding dimension, using default 768"
                    )
            except Exception as e:
                logger.warning(
                    f"Failed to detect embedding dimension: {e}, using default 768"
                )
        else:
            if not LLAMA_CPP_AVAILABLE:
                logger.warning(
                    "llama_cpp package is not available. Using dummy embedder that returns zero vectors."
                )
            else:
                if Llama is None:
                    logger.error(
                        "Llama class is None despite LLAMA_CPP_AVAILABLE being True. This should not happen."
                    )
                else:
                    logger.warning(
                        f"Model file not found at {model_path}. Using dummy embedder that returns zero vectors."
                    )
            self.model = None

    def embed(self, texts: List[str]) -> List[List[float]]:
        """
        Generate embeddings for a list of texts.

        Args:
            texts: List of strings to embed.

        Returns:
            List of embeddings, each embedding is a list of floats (length equals the model's embedding dimension).
        """
        if not texts:
            return []

        if self.model is None:
            return [[0.0] * self.dimension for _ in texts]

        embeddings = []
        for text in texts:
            if self.verbose:
                result = self.model.embed(text)
            else:
                with _suppress_output():
                    result = self.model.embed(text)
            embeddings.append(result)
        return embeddings
