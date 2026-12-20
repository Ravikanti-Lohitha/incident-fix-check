import re
from collections.abc import Iterable
from typing import Optional

import numpy as np
from rank_bm25 import BM25Okapi
from sklearn.feature_extraction.text import TfidfVectorizer

from backend.src.database import get_all_incidents

VERSION_TAG_RE = re.compile(r"\[app=v\d+\.\d+(?:\.\d+)?\]")
TOKEN_RE = re.compile(r"[a-z0-9_]+")


def _clean_text(text: str) -> str:
    """Strip version tags so v2.0 queries match v1.0 historical symptoms cleanly."""
    return VERSION_TAG_RE.sub("", text).strip().lower()


def _tokenize(text: str) -> list[str]:
    return TOKEN_RE.findall(_clean_text(text))


class TfidfEmbedder:
    """Lightweight offline embedder using TF-IDF vectors."""

    def __init__(self) -> None:
        self.vectorizer = TfidfVectorizer(token_pattern=r"[a-z0-9_]+")

    def fit_transform(self, texts: list[str]) -> np.ndarray:
        cleaned = [_clean_text(t) for t in texts]
        return self.vectorizer.fit_transform(cleaned).toarray().astype(np.float32)

    def encode(self, texts: list[str]) -> np.ndarray:
        cleaned = [_clean_text(t) for t in texts]
        return self.vectorizer.transform(cleaned).toarray().astype(np.float32)


class SentenceEmbedder:
    """Optional dense embedder using sentence-transformers (requires model download)."""

    def __init__(self, model_name: str = "all-MiniLM-L6-v2") -> None:
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(model_name)

    def fit_transform(self, texts: list[str]) -> np.ndarray:
        cleaned = [_clean_text(t) for t in texts]
        return np.asarray(self.model.encode(cleaned, normalize_embeddings=True), dtype=np.float32)

    def encode(self, texts: list[str]) -> np.ndarray:
        cleaned = [_clean_text(t) for t in texts]
        return np.asarray(self.model.encode(cleaned, normalize_embeddings=True), dtype=np.float32)


def _cosine_similarities(query_vec: np.ndarray, doc_matrix: np.ndarray) -> np.ndarray:
    q_norm = np.linalg.norm(query_vec)
    d_norms = np.linalg.norm(doc_matrix, axis=1)
    denom = q_norm * d_norms
    with np.errstate(divide="ignore", invalid="ignore"):
        sims = np.where(denom > 0, (doc_matrix @ query_vec) / denom, 0.0)
    return sims


class HybridRetriever:
    """
    Hybrid retriever over historical incidents:
    BM25 + NumPy cosine vector search fused with Reciprocal Rank Fusion (RRF).
    Searches all versions by default; `only_version` is reserved for baseline B1.
    """

    def __init__(
        self,
        incidents: Optional[list[dict]] = None,
        embedder=None,
        rrf_k: int = 60,
    ) -> None:
        self.incidents = incidents if incidents is not None else get_all_incidents()
        self.embedder = embedder if embedder is not None else TfidfEmbedder()
        self.rrf_k = rrf_k

        self.corpus_texts = [
            f"{inc['symptom']} {inc.get('root_cause', '')}" for inc in self.incidents
        ]
        self.tokenized_corpus = [_tokenize(t) for t in self.corpus_texts]

        if self.incidents:
            self.bm25 = BM25Okapi(self.tokenized_corpus)
            self.doc_vectors = self.embedder.fit_transform(self.corpus_texts)
        else:
            self.bm25 = None
            self.doc_vectors = np.zeros((0, 1), dtype=np.float32)

    def search(
        self,
        query: str,
        top_k: int = 3,
        mode: str = "hybrid",
        only_version: Optional[str] = None,
        exclude_incident_ids: Optional[Iterable[str]] = None,
    ) -> list[dict]:
        """
        mode: 'hybrid' (default), 'bm25', or 'vector'
        only_version: filter to a single app_version (for baseline B1 only)
        exclude_incident_ids: incident IDs removed from the candidate pool before ranking
        """
        if not self.incidents or not query.strip():
            return []

        excluded = set(exclude_incident_ids) if exclude_incident_ids else set()
        valid_indices = [
            i
            for i, inc in enumerate(self.incidents)
            if (only_version is None or inc.get("app_version") == only_version)
            and inc.get("incident_id") not in excluded
        ]
        if not valid_indices:
            return []

        q_tokens = _tokenize(query)
        bm25_scores = self.bm25.get_scores(q_tokens) if q_tokens else np.zeros(len(self.incidents))
        q_vec = self.embedder.encode([query])[0]
        vec_scores = _cosine_similarities(q_vec, self.doc_vectors)

        if mode == "bm25":
            ranked = sorted(valid_indices, key=lambda i: (-bm25_scores[i], self.incidents[i]["incident_id"]))
            scores = {i: float(bm25_scores[i]) for i in valid_indices}
        elif mode == "vector":
            ranked = sorted(valid_indices, key=lambda i: (-vec_scores[i], self.incidents[i]["incident_id"]))
            scores = {i: float(vec_scores[i]) for i in valid_indices}
        elif mode == "hybrid":
            bm25_order = sorted(valid_indices, key=lambda i: (-bm25_scores[i], self.incidents[i]["incident_id"]))
            vec_order = sorted(valid_indices, key=lambda i: (-vec_scores[i], self.incidents[i]["incident_id"]))

            bm25_rank = {idx: rank for rank, idx in enumerate(bm25_order, start=1)}
            vec_rank = {idx: rank for rank, idx in enumerate(vec_order, start=1)}

            scores = {}
            for i in valid_indices:
                scores[i] = (1.0 / (self.rrf_k + bm25_rank[i])) + (1.0 / (self.rrf_k + vec_rank[i]))
            ranked = sorted(valid_indices, key=lambda i: (-scores[i], self.incidents[i]["incident_id"]))
        else:
            raise ValueError(f"Unsupported mode: {mode}. Use 'hybrid', 'bm25', or 'vector'.")

        results = []
        for idx in ranked[:top_k]:
            item = dict(self.incidents[idx])
            item["score"] = round(scores[idx], 6)
            item["bm25_score"] = round(float(bm25_scores[idx]), 4)
            item["vector_score"] = round(float(vec_scores[idx]), 4)
            item["retrieval_mode"] = mode
            results.append(item)
        return results


if __name__ == "__main__":
    retriever = HybridRetriever()
    sample_query = (
        "ERROR [app=v2.0] Payment failed user_id=u1: "
        "Database connection timed out after 0.2s (in_use=5 of pool_size=5)"
    )
    print("Query:", sample_query)
    for mode in ("bm25", "vector", "hybrid"):
        hits = retriever.search(sample_query, top_k=3, mode=mode)
        print(f"\nTop-3 ({mode}):")
        for h in hits:
            print(f"  {h['incident_id']} ({h['app_version']}) score={h['score']} | {h['root_cause']}")