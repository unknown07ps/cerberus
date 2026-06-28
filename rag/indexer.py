import chromadb
from chromadb.utils import embedding_functions
from typing import List, Optional
import hashlib
import logging
import time

from core.config import settings
from metrics.prometheus import rag_retrievals_total, rag_retrieval_latency

logger = logging.getLogger(__name__)


class CodeRAG:
    """
    Indexes code conventions, past review findings, and project-specific
    patterns into ChromaDB. Retrieved context is injected into agent prompts
    so feedback is codebase-aware, not generic.
    """

    def __init__(self):
        self.client = chromadb.PersistentClient(path=settings.chroma_persist_dir)
        self.ef = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=settings.embedding_model
        )
        self.conventions_col = self._get_or_create("conventions")
        self.past_reviews_col = self._get_or_create("past_reviews")

    def _get_or_create(self, name: str):
        return self.client.get_or_create_collection(
            name=name,
            embedding_function=self.ef,
            metadata={"hnsw:space": "cosine"},
        )

    def _doc_id(self, text: str) -> str:
        return hashlib.sha256(text.encode()).hexdigest()[:16]

    def index_convention(self, convention: str, metadata: Optional[dict] = None):
        doc_id = self._doc_id(convention)
        self.conventions_col.upsert(
            ids=[doc_id],
            documents=[convention],
            metadatas=[metadata or {}],
        )
        logger.info("Indexed convention: %s", doc_id)

    def index_past_finding(self, finding_text: str, metadata: Optional[dict] = None):
        doc_id = self._doc_id(finding_text)
        self.past_reviews_col.upsert(
            ids=[doc_id],
            documents=[finding_text],
            metadatas=[metadata or {}],
        )

    def retrieve_context(self, code_snippet: str, n_results: int = 5) -> str:
        start = time.time()
        rag_retrievals_total.inc()

        results = []
        try:
            conv = self.conventions_col.query(
                query_texts=[code_snippet], n_results=min(n_results, 3)
            )
            if conv["documents"]:
                results.extend(conv["documents"][0])
        except Exception as e:
            logger.warning("Convention retrieval failed: %s", e)

        try:
            past = self.past_reviews_col.query(
                query_texts=[code_snippet], n_results=min(n_results, 3)
            )
            if past["documents"]:
                results.extend(past["documents"][0])
        except Exception as e:
            logger.warning("Past review retrieval failed: %s", e)

        elapsed = time.time() - start
        rag_retrieval_latency.observe(elapsed)

        if not results:
            return ""

        return "\n\n".join(f"- {r}" for r in results)

    def seed_python_conventions(self):
        """Seed sensible Python defaults so RAG has something useful from day one."""
        conventions = [
            "Use type hints for all function signatures in Python.",
            "Avoid bare except clauses; always catch specific exception types.",
            "SQL queries must use parameterized statements, never string formatting.",
            "Secrets and API keys must never be hardcoded; use environment variables.",
            "Functions longer than 40 lines should be considered for refactoring.",
            "All public functions and classes must have docstrings.",
            "Use pathlib.Path instead of os.path for filesystem operations.",
            "Avoid mutable default arguments in function signatures.",
            "Use dataclasses or Pydantic models instead of raw dicts for structured data.",
            "Log exceptions with logger.exception(), not print statements.",
        ]
        for c in conventions:
            self.index_convention(c, metadata={"source": "default", "lang": "python"})
        logger.info("Seeded %d Python conventions", len(conventions))
