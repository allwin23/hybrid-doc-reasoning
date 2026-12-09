"""Common retrieval utilities, adapter interface, and naive baseline chunk retriever."""

from __future__ import annotations

import hashlib
import math
import re
from abc import ABC, abstractmethod
from collections import Counter
from collections.abc import Iterable

import numpy as np

from retrieval_engine.models import DocumentRecord, EvidenceItem

_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "how",
        "in", "is", "it", "of", "on", "or", "that", "the", "this", "to", "was",
        "what", "when", "where", "which", "who", "why", "with", "does", "do",
        "did", "can", "could", "would", "should", "into", "about", "between",
    }
)

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-_./][a-z0-9]+)*")


def tokenize(text: str, keep_stopwords: bool = False) -> list[str]:
    """Tokenize text preserving hyphenated identifiers like `svc-auth` or `q3-2026`."""
    raw = _TOKEN_RE.findall(text.lower())
    tokens: list[str] = []
    for tok in raw:
        if not keep_stopwords and tok in _STOPWORDS:
            continue
        tokens.append(tok)
        if "-" in tok or "_" in tok or "." in tok:
            for part in re.split(r"[-_./]+", tok):
                if part and (keep_stopwords or part not in _STOPWORDS):
                    tokens.append(part)
    return tokens


def hashed_embedding(text: str, dim: int = 256) -> np.ndarray:
    """Deterministic feature-hashed embedding vector (char 3-grams + word unigrams)."""
    vec = np.zeros(dim, dtype=np.float32)
    tokens = tokenize(text)
    if not tokens:
        return vec
    for tok in tokens:
        digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
        idx = int.from_bytes(digest[:4], "little") % dim
        sign = 1.0 if (digest[4] & 1) == 0 else -1.0
        vec[idx] += sign * 1.5
        if len(tok) >= 4:
            for i in range(len(tok) - 2):
                gram = tok[i : i + 3]
                gd = hashlib.blake2b(gram.encode("utf-8"), digest_size=8).digest()
                gidx = int.from_bytes(gd[:4], "little") % dim
                gsign = 1.0 if (gd[4] & 1) == 0 else -1.0
                vec[gidx] += gsign * 0.4
    norm = float(np.linalg.norm(vec))
    if norm > 0:
        vec /= norm
    return vec


def cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    denom = float(np.linalg.norm(a) * np.linalg.norm(b))
    if denom <= 1e-12:
        return 0.0
    return float(np.dot(a, b) / denom)


def lexical_overlap_score(query_tokens: list[str], doc_tokens: list[str], idf: dict[str, float] | None = None) -> float:
    """BM25-inspired saturated term-frequency overlap normalized to [0, 1]."""
    if not query_tokens or not doc_tokens:
        return 0.0
    q_counts = Counter(query_tokens)
    d_counts = Counter(doc_tokens)
    doc_len = len(doc_tokens)
    k1 = 1.4
    b = 0.65
    avg_len = 80.0
    raw = 0.0
    max_possible = 0.0
    for term, q_freq in q_counts.items():
        w = idf.get(term, 1.0) if idf else 1.0
        max_possible += w * q_freq
        tf = d_counts.get(term, 0)
        if tf > 0:
            denom = tf + k1 * (1.0 - b + b * (doc_len / avg_len))
            raw += w * q_freq * ((tf * (k1 + 1.0)) / denom) / 2.2
    if max_possible <= 0:
        return 0.0
    return min(1.0, raw / max_possible)


def compute_idf(token_lists: Iterable[list[str]]) -> dict[str, float]:
    """Compute smoothed IDF weights across a collection of tokenized items."""
    docs = list(token_lists)
    n_docs = len(docs)
    if n_docs == 0:
        return {}
    df: Counter[str] = Counter()
    for toks in docs:
        df.update(set(toks))
    return {term: math.log((n_docs + 1.0) / (freq + 0.5)) + 0.5 for term, freq in df.items()}


class BaseRetrieverAdapter(ABC):
    """Common interface implemented by Tree, Graph, Visual, and Baseline retrievers."""

    strategy_name: str

    @abstractmethod
    def index(self, documents: list[DocumentRecord]) -> None:
        """Build or refresh internal index structures from ingested documents."""

    @abstractmethod
    def retrieve(self, query: str, top_k: int = 5) -> list[EvidenceItem]:
        """Return up to top_k EvidenceItems ranked by relevance."""


class BaselineChunkRetriever(BaseRetrieverAdapter):
    """
    Standard flat chunk-and-embed baseline RAG retriever.

    Splits flattened document page text into fixed character windows (losing heading
    breadcrumbs, cross-document graph hops, and table/chart layout boundaries) and
    ranks chunks with hashed cosine + lexical similarity.
    """

    strategy_name = "baseline"

    def __init__(self, chunk_size: int = 260, overlap: int = 35) -> None:
        self.chunk_size = chunk_size
        self.overlap = overlap
        self._chunks: list[dict] = []
        self._idf: dict[str, float] = {}

    def index(self, documents: list[DocumentRecord]) -> None:
        self._chunks = []
        for doc in documents:
            for page in doc.pages:
                # Simulate standard OCR/text flattening that strips Markdown structure & table alignment
                flat_text = re.sub(r"[|#`*>\-]+", " ", page.raw_text)
                flat_text = re.sub(r"\s+", " ", flat_text).strip()
                if not flat_text:
                    continue
                step = max(50, self.chunk_size - self.overlap)
                idx = 0
                chunk_num = 0
                while idx < len(flat_text):
                    segment = flat_text[idx : idx + self.chunk_size].strip()
                    if segment:
                        toks = tokenize(segment)
                        self._chunks.append(
                            {
                                "chunk_id": f"{doc.doc_id}:p{page.page_number}:c{chunk_num}",
                                "doc_id": doc.doc_id,
                                "doc_title": doc.title,
                                "page_number": page.page_number,
                                "text": segment,
                                "tokens": toks,
                                "vec": hashed_embedding(segment),
                            }
                        )
                        chunk_num += 1
                    idx += step
        self._idf = compute_idf(c["tokens"] for c in self._chunks)

    def retrieve(self, query: str, top_k: int = 5) -> list[EvidenceItem]:
        if not self._chunks:
            return []
        q_tokens = tokenize(query)
        q_vec = hashed_embedding(query)
        scored: list[tuple[float, dict]] = []
        for chunk in self._chunks:
            lex = lexical_overlap_score(q_tokens, chunk["tokens"], self._idf)
            sem = max(0.0, cosine_similarity(q_vec, chunk["vec"]))
            score = 0.65 * lex + 0.35 * sem
            scored.append((score, chunk))
        scored.sort(key=lambda item: item[0], reverse=True)

        results: list[EvidenceItem] = []
        for rank, (score, chunk) in enumerate(scored[:top_k], start=1):
            results.append(
                EvidenceItem(
                    evidence_id=f"base-{rank}-{chunk['chunk_id']}",
                    strategy="baseline",
                    doc_id=chunk["doc_id"],
                    doc_title=chunk["doc_title"],
                    page_number=chunk["page_number"],
                    section_id="",
                    section_breadcrumb="(flat chunk — hierarchy stripped)",
                    score=round(float(score), 4),
                    raw_score=round(float(score), 4),
                    snippet=chunk["text"],
                    metadata={"chunk_id": chunk["chunk_id"]},
                )
            )
        return results
