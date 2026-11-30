"""Ranking papers for a query: semantic (embedding), keyword (BM25) and hybrid search.

The Retriever agent gets candidate papers from Semantic Scholar and arXiv and
uses a ranker to pick the abstracts most relevant to each sub-question.
scripts/eval_retrieval.py compares the rankers on SciFact.

All rankers work the same way:
    ranker = make_ranker("semantic")          # or "bm25", or "hybrid"
    ranker.fit(list_of_abstracts)
    hits = ranker.search(["query 1", "query 2"], k=5)
    # hits[i] = [(doc_index, score), ...], best first, for query i
"""

from __future__ import annotations

import re

import numpy as np
from rank_bm25 import BM25Okapi
from sklearn.feature_extraction.text import ENGLISH_STOP_WORDS

DEFAULT_EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
# BGE v1.5 models expect this prefix on short queries that search longer passages.
BGE_QUERY_PREFIX = "Represent this sentence for searching relevant passages: "

Hits = list[list[tuple[int, float]]]


def tokenize(text: str) -> list[str]:
    """Lowercase words and numbers, without common English stop words."""
    return [t for t in re.findall(r"[a-z0-9]+", text.lower()) if t not in ENGLISH_STOP_WORDS]


def _top_k(scores: np.ndarray, k: int) -> list[tuple[int, float]]:
    k = min(k, len(scores))
    idx = np.argpartition(-scores, k - 1)[:k]
    idx = idx[np.argsort(-scores[idx])]
    return [(int(i), float(scores[i])) for i in idx]


class BM25Ranker:
    """Keyword search (Okapi BM25): the baseline the proposal compares against."""

    name = "bm25"

    def __init__(self):
        self._bm25: BM25Okapi | None = None

    def fit(self, docs: list[str]) -> "BM25Ranker":
        self._bm25 = BM25Okapi([tokenize(d) or ["_"] for d in docs])
        return self

    def search(self, queries: list[str], k: int) -> Hits:
        if self._bm25 is None:
            raise RuntimeError("call fit() first")
        return [_top_k(np.asarray(self._bm25.get_scores(tokenize(q))), k) for q in queries]


class SemanticRanker:
    """Embedding search: cosine similarity between query and abstract embeddings."""

    name = "semantic"

    def __init__(self, model_name: str = DEFAULT_EMBEDDING_MODEL, device: str | None = None, batch_size: int = 32):
        from sentence_transformers import SentenceTransformer  # slow import; only when used

        self.model = SentenceTransformer(model_name, device=device)
        self.batch_size = batch_size
        self.query_prefix = BGE_QUERY_PREFIX if "bge-" in model_name.lower() else ""
        self._doc_emb: np.ndarray | None = None

    def encode(self, texts: list[str], is_query: bool, show_progress: bool = False) -> np.ndarray:
        prompt = self.query_prefix if is_query and self.query_prefix else None
        return self.model.encode(
            texts,
            prompt=prompt,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=show_progress,
        )

    def fit(self, docs: list[str], show_progress: bool = False) -> "SemanticRanker":
        self._doc_emb = self.encode(docs, is_query=False, show_progress=show_progress)
        return self

    def search(self, queries: list[str], k: int) -> Hits:
        if self._doc_emb is None:
            raise RuntimeError("call fit() first")
        scores = self.encode(queries, is_query=True) @ self._doc_emb.T
        return [_top_k(row, k) for row in scores]


class HybridRanker:
    """Semantic and BM25 rankings combined with reciprocal rank fusion (RRF).

    Each document scores sum(1 / (rrf_k + rank)) over the two rankings (rank 1 = best),
    so a paper that both rankers place high wins, and exact keyword matches (model or
    dataset names) can lift a paper the embedding alone ranks lower. rrf_k = 60 is the
    usual constant (Cormack et al., 2009); `depth` is how far down each ranking is read.
    """

    name = "hybrid"

    def __init__(self, semantic: SemanticRanker | None = None, rrf_k: int = 60, depth: int = 100, **kwargs):
        self.semantic = semantic or SemanticRanker(**kwargs)
        self.bm25 = BM25Ranker()
        self.rrf_k = rrf_k
        self.depth = depth
        self._n = 0

    def fit(self, docs: list[str], show_progress: bool = False) -> "HybridRanker":
        self.semantic.fit(docs, show_progress=show_progress)
        self.bm25.fit(docs)
        self._n = len(docs)
        return self

    def search(self, queries: list[str], k: int) -> Hits:
        depth = min(self._n, max(self.depth, k))
        out = []
        for sem, kw in zip(self.semantic.search(queries, depth), self.bm25.search(queries, depth)):
            fused: dict[int, float] = {}
            for ranking in (sem, kw):
                for rank, (i, _) in enumerate(ranking, start=1):
                    fused[i] = fused.get(i, 0.0) + 1.0 / (self.rrf_k + rank)
            out.append(sorted(fused.items(), key=lambda x: -x[1])[:k])
        return out


def make_ranker(method: str, **kwargs) -> BM25Ranker | SemanticRanker | HybridRanker:
    if method == "bm25":
        return BM25Ranker()
    if method == "semantic":
        return SemanticRanker(**kwargs)
    if method == "hybrid":
        return HybridRanker(**kwargs)
    raise ValueError(f"unknown retrieval method {method!r}; use 'semantic', 'bm25' or 'hybrid'")
