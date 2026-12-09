import re
from functools import lru_cache
from pathlib import Path

from langchain_core.documents import Document
from rank_bm25 import BM25Okapi

try:
    from .config import RERANK_CANDIDATES, RERANK_ENABLED, RETRIEVE_K
    from .embeddings import get_reranker, get_vector_store
    from .retrieval_metadata import (
        chroma_where_filter,
        metadata_matches_filters,
        query_metadata_filters,
    )
except ImportError:  # pragma: no cover - script execution support
    from config import RERANK_CANDIDATES, RERANK_ENABLED, RETRIEVE_K
    from embeddings import get_reranker, get_vector_store
    from retrieval_metadata import (
        chroma_where_filter,
        metadata_matches_filters,
        query_metadata_filters,
    )


def _is_boilerplate(text: str) -> bool:
    lowered = text.lower()
    if len(text.strip()) < 80:
        return True
    cover_markers = (
        "published by",
        "prepared by",
        "training manual",
        "central agricultural research institute",
        "central island agricultural research institute",
    )
    if sum(marker in lowered for marker in cover_markers) >= 2:
        return True
    if "package of practices" in lowered and len(text) < 350:
        return True
    return False


def _tokenize(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold(), flags=re.UNICODE)


@lru_cache(maxsize=1)
def _load_sparse_index() -> tuple[list[Document], BM25Okapi | None]:
    raw = get_vector_store().get(include=["documents", "metadatas"])
    texts = raw.get("documents") or []
    metadatas = raw.get("metadatas") or []
    documents = [
        Document(page_content=text, metadata=metadata or {})
        for text, metadata in zip(texts, metadatas)
        if text and _tokenize(text)
    ]
    tokenized = [_tokenize(document.page_content) for document in documents]
    return documents, BM25Okapi(tokenized) if tokenized else None


def _document_key(document: Document) -> tuple[str, str, str]:
    source = str(document.metadata.get("source", "")).casefold()
    page = str(document.metadata.get("page", ""))
    return source, page, document.page_content[:200].casefold()


def _rank_sparse(
    query: str,
    filters: dict[str, list[str]],
    candidate_k: int,
) -> list[Document]:
    documents, index = _load_sparse_index()
    tokens = _tokenize(query)
    if index is None or not tokens:
        return []

    scores = index.get_scores(tokens)
    eligible = [
        idx
        for idx, document in enumerate(documents)
        if not _is_boilerplate(document.page_content)
        and metadata_matches_filters(document.metadata, filters)
                if not _is_boilerplate(document.page_content)
        and metadata_matches_filters(document.metadata, filters)
        and scores[idx] > 0
    ]
    
    ranked_indices = sorted(eligible, key=lambda idx: float(scores[idx]), reverse=True)
    return [documents[idx] for idx in ranked_indices[:candidate_k]]


def reciprocal_rank_fusion(
    rankings: list[list[Document]],
    rrf_k: int = 60,
) -> list[tuple[Document, float]]:
    scores: dict[tuple[str, str, str], float] = {}
    documents: dict[tuple[str, str, str], Document] = {}
    for ranking in rankings:
        seen = set()
        for rank, document in enumerate(ranking, start=1):
            key = _document_key(document)
            if key in seen:
                continue
            seen.add(key)
            documents[key] = document
            scores[key] = scores.get(key, 0.0) + 1.0 / (rrf_k + rank)
    return sorted(
        ((documents[key], score) for key, score in scores.items()),
        key=lambda item: item[1],
        reverse=True,
    )


def _rerank(query: str, documents: list[Document]) -> list[Document]:
    if not RERANK_ENABLED or len(documents) < 2:
        return documents
    pairs = [(query, document.page_content) for document in documents]
    scores = get_reranker().predict(pairs, batch_size=8)
    return [
        document
        for document, _ in sorted(
            zip(documents, scores),
            key=lambda item: float(item[1]),
            reverse=True,
        )
    ]


def retrieve_documents(
    query: str,
    k: int = RETRIEVE_K,
    additional_queries: list[str] | None = None,
) -> list[dict]:
    if not query.strip() or k <= 0:
        return []

    queries = list(dict.fromkeys(
        candidate.strip()
        for candidate in [query, *(additional_queries or [])]
        if candidate and candidate.strip()
    ))
    filters = query_metadata_filters(" ".join(queries))
    where = chroma_where_filter(filters)
    candidate_k = max(k * 8, 40)
    rankings = []
    documents_by_key = {}
    vector_db = get_vector_store()

    for candidate_query in queries:
        dense_docs = [
            document
            for document, _ in vector_db.similarity_search_with_score(
                candidate_query,
                k=candidate_k,
                filter=where,
            )
            if not _is_boilerplate(document.page_content)
            and metadata_matches_filters(document.metadata, filters)
        ]
        sparse_docs = _rank_sparse(candidate_query, filters, candidate_k)
        for document in [*dense_docs, *sparse_docs]:
            documents_by_key[_document_key(document)] = document
        rankings.extend([dense_docs, sparse_docs])

    fused = reciprocal_rank_fusion(rankings)
    candidates = [
        documents_by_key[_document_key(document)]
        for document, _ in fused[:max(k, RERANK_CANDIDATES)]
    ]
    reranked = _rerank(query, candidates)

    results = []
    seen = set()
    for document in reranked:
        snippet = document.page_content.strip()
        fingerprint = snippet[:160].casefold()
        if fingerprint in seen:
            continue
        seen.add(fingerprint)

        source = Path(str(document.metadata.get("source", "Unknown"))).name
        page = document.metadata.get("page", "Unknown")
        if isinstance(page, int):
            page += 1
        results.append({"file": source, "page": page, "snippet": snippet})
        if len(results) >= k:
            break
    return results


def build_context(sources: list[dict]) -> str:
    parts = []
    for idx, src in enumerate(sources, start=1):
        parts.append(
            f"--- Source {idx}: {src['file']} (page {src['page']}) ---\n{src['snippet']}"
        )
    return "\n\n".join(parts)
