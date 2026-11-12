import logging
from typing import List, Optional

try:
    from knowledge.config import CANDIDATES, RERANK_ENABLED, RERANK_MODEL, TOP_N
    from knowledge.contracts import Chunk
except ImportError:
    from .config import CANDIDATES, RERANK_ENABLED, RERANK_MODEL, TOP_N
    from .contracts import Chunk

logger = logging.getLogger("knowledge.rerank")


class Reranker:
    def __init__(self, model_name: Optional[str] = None):
        self.model_name = model_name or RERANK_MODEL
        self._model = None

    @property
    def model(self):
        if self._model is None:
            from sentence_transformers import CrossEncoder
            self._model = CrossEncoder(self.model_name)
        return self._model

    def rerank(
        self,
        query: str,
        chunks: List[Chunk],
        top_n: Optional[int] = None,
    ) -> List[Chunk]:
        n = top_n if top_n is not None else TOP_N
        if not chunks:
            return []
        if not RERANK_ENABLED:
            return chunks[:n]

        target_chunks = chunks[:CANDIDATES]

        try:
            pairs = [(query, c["content"]) for c in target_chunks]
            scores = self.model.predict(pairs)
            for c, s in zip(target_chunks, scores):
                c["score"] = float(s)
            sorted_chunks = sorted(
                target_chunks,
                key=lambda c: c.get("score", float("-inf")),
                reverse=True,
            )
            return sorted_chunks[:n]
        except Exception as exc:
            logger.warning("Reranking failed (%s); returning input order", exc)
            return chunks[:n]


_default_reranker = Reranker()


def rerank(
    query: str,
    chunks: List[Chunk],
    top_n: Optional[int] = None,
) -> List[Chunk]:
    return _default_reranker.rerank(query, chunks, top_n=top_n)
