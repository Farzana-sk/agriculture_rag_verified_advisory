import unittest
from unittest.mock import patch

from langchain_core.documents import Document
from rank_bm25 import BM25Okapi

try:
    from .evaluate_retrieval import retrieval_metrics
    from .retrieval_metadata import (
        chroma_where_filter,
        infer_document_metadata,
        metadata_matches_filters,
        query_metadata_filters,
    )
    from .retrieve import _rank_sparse, reciprocal_rank_fusion, retrieve_documents
except ImportError:  # pragma: no cover - script execution support
    from evaluate_retrieval import retrieval_metrics
    from retrieval_metadata import chroma_where_filter, infer_document_metadata, metadata_matches_filters, query_metadata_filters
    from retrieve import _rank_sparse, reciprocal_rank_fusion, retrieve_documents


class RetrievalMetadataTests(unittest.TestCase):
    def test_ingestion_tags_source_crop_and_specific_region(self):
        metadata = infer_document_metadata(
            "Paddy.pdf",
            "Sona Mahsuri is suitable for the North coastal zone of Andhra Pradesh.",
        )
        self.assertEqual(metadata, {"crop": "paddy", "region": "north_coastal_andhra"})

    def test_query_metadata_filters_allow_general_evidence(self):
        filters = query_metadata_filters("paddy varieties in Andhra Pradesh")
        self.assertIn("paddy", filters["crop"])
        self.assertIn("rayalaseema", filters["region"])
        self.assertTrue(metadata_matches_filters({"crop": "paddy", "region": "general"}, filters))
        self.assertFalse(metadata_matches_filters({"crop": "cotton", "region": "general"}, filters))

    def test_chroma_filter_combines_crop_and_region(self):
        where = chroma_where_filter({"crop": ["paddy"], "region": ["rayalaseema"]})
        self.assertEqual(len(where["$and"]), 2)


class HybridRankingTests(unittest.TestCase):
    def test_rank_fusion_prefers_evidence_found_by_both_retrievers(self):
        shared = Document(page_content="shared passage", metadata={"source": "Paddy.pdf", "page": 1})
        dense_only = Document(page_content="dense passage", metadata={"source": "Paddy.pdf", "page": 2})
        sparse_only = Document(page_content="sparse passage", metadata={"source": "Cotton.pdf", "page": 1})

        fused = reciprocal_rank_fusion([[shared, dense_only], [shared, sparse_only]])

        self.assertEqual(fused[0][0].page_content, "shared passage")

    def test_sparse_ranker_scores_only_documents_matching_metadata_filters(self):
        matching = Document(
            page_content=(
                "Groundnut crop duration is approximately one hundred days according to "
                "the agricultural guide for farmers in this region."
            ),
            metadata={"crop": "groundnut", "region": "general"},
        )
        excluded = Document(
            page_content=(
                "Paddy crop duration is approximately one hundred days according to "
                "the agricultural guide for farmers in this region."
            ),
            metadata={"crop": "paddy", "region": "general"},
        )
        # BM25 needs a corpus larger than two documents; otherwise common words get a
        # non-positive IDF and every score is <= 0.
        fillers = [
            Document(page_content=text, metadata={"crop": "cotton", "region": "general"})
            for text in (
                "Cotton spacing and sowing season for the region are described here.",
                "Sugarcane planting material and ratoon management guidance.",
                "Redgram varieties tolerant to wilt and sterility mosaic disease.",
            )
        ]
        documents = [matching, excluded, *fillers]
        index = BM25Okapi([document.page_content.casefold().split() for document in documents])

        with patch("src.retrieve._load_sparse_index", return_value=(documents, index)):
            ranked = _rank_sparse("groundnut crop duration", {"crop": ["groundnut"]}, 5)

        self.assertEqual([document.metadata["crop"] for document in ranked], ["groundnut"])

    def test_sparse_ranker_drops_documents_with_no_query_word_match(self):
        documents = [
            Document(page_content="Paddy nursery management in the kharif season.", metadata={"crop": "paddy", "region": "general"}),
            Document(page_content="Cotton spacing and sowing season for the region.", metadata={"crop": "paddy", "region": "general"}),
            Document(page_content="Sugarcane planting material and ratoon management.", metadata={"crop": "paddy", "region": "general"}),
            Document(page_content="Redgram varieties tolerant to wilt disease.", metadata={"crop": "paddy", "region": "general"}),
        ]
        index = BM25Okapi([document.page_content.casefold().split() for document in documents])

        with patch("src.retrieve._load_sparse_index", return_value=(documents, index)):
            ranked = _rank_sparse("zzzz unmatched words", {}, 5)

        self.assertEqual(ranked, [])

    def test_retrieval_searches_original_language_and_keeps_api_source_shape(self):
        passage = Document(
            page_content="Paddy variety details from the official crop guidance. " * 4,
            metadata={"source": "Paddy.pdf", "page": 0, "crop": "paddy", "region": "general"},
        )

        class FakeVectorStore:
            def __init__(self):
                self.queries = []

            def similarity_search_with_score(self, query, k, filter):
                self.queries.append((query, filter))
                return [(passage, 0.1)]

        store = FakeVectorStore()
        with (
            patch("src.retrieve.get_vector_store", return_value=store),
            patch("src.retrieve._rank_sparse", return_value=[]),
            patch("src.retrieve.RERANK_ENABLED", False),
        ):
            results = retrieve_documents(
                "recommended paddy varieties",
                k=1,
                additional_queries=["వరి రకాలు"],
            )

        self.assertEqual([query for query, _ in store.queries], ["recommended paddy varieties", "వరి రకాలు"])
        self.assertEqual(
            results,
            [{"file": "Paddy.pdf", "page": 1, "snippet": passage.page_content.strip()}],
        )

    def test_recall_at_k_and_mrr_use_gold_source_citations(self):
        metrics = retrieval_metrics(
            [{"paddy"}],
            [["Cotton.pdf", "Paddy.pdf"]],
            [1, 3],
        )

        self.assertEqual(metrics["recall@1"], 0.0)
        self.assertEqual(metrics["recall@3"], 1.0)
        self.assertEqual(metrics["mrr"], 0.5)

    def test_source_labels_match_short_gold_filename(self):
        metrics = retrieval_metrics(
            [{"popvegculti"}],
            [["pop_veg_culti (1).pdf"]],
            [1],
        )

        self.assertEqual(metrics["recall@1"], 1.0)


if __name__ == "__main__":
    unittest.main()