import unittest
from pathlib import Path
from unittest.mock import patch

from app.services.chroma_service import ChromaService
from app.services.retrieval_service import RetrievalService


class FakeCollection:
    def get(self, where=None, include=None):
        records = [
            ("a", "The renewal clause requires written notice.", {
                "document_id": "doc-a", "filename": "A.txt", "chunk_index": 0,
                "page_refs": "[2]", "section_title": "Renewal",
            }),
            ("b", "The customer may cancel the agreement.", {
                "document_id": "doc-b", "filename": "B.txt", "chunk_index": 1,
                "page_refs": "[]", "section_title": "Cancellation",
            }),
            ("c", "Unrelated material about weather.", {
                "document_id": "doc-a", "filename": "A.txt", "chunk_index": 2,
                "page_refs": "[]", "section_title": "",
            }),
        ]
        if where:
            records = [record for record in records if record[2]["document_id"] == where["document_id"]]
        return {
            "ids": [record[0] for record in records],
            "documents": [record[1] for record in records],
            "metadatas": [record[2] for record in records],
        }


class FakeChroma:
    def __init__(self):
        self.document_filter = None
        self.adjacent_candidates = []

    def adjacent_chunks(self, matches):
        return self.adjacent_candidates

    def search(self, query_vector, query, document_id, top_k):
        self.document_filter = document_id
        return {"matches": [
            {"chunk_id": "a", "document_id": "doc-a", "filename": "A.txt",
             "file_type": "TXT", "chunk_index": 0, "chunk_text": "renewal clause",
             "source_pages": [2], "section_title": "Renewal",
             "cosine_distance": 0.2, "similarity": 0.8},
            {"chunk_id": "b", "document_id": "doc-b", "filename": "B.txt",
             "file_type": "TXT", "chunk_index": 1, "chunk_text": "cancel agreement",
             "source_pages": [], "section_title": "Cancellation",
             "cosine_distance": 0.4, "similarity": 0.6},
        ]}

    def keyword_search(self, query, document_id, top_k):
        self.document_filter = document_id
        return {"matches": [
            {"chunk_id": "b", "document_id": "doc-b", "filename": "B.txt",
             "file_type": "TXT", "chunk_index": 1, "chunk_text": "cancel agreement",
             "source_pages": [], "section_title": "Cancellation",
             "cosine_distance": None, "similarity": None, "keyword_score": 8.0},
            {"chunk_id": "c", "document_id": "doc-a", "filename": "A.txt",
             "file_type": "TXT", "chunk_index": 2, "chunk_text": "exact renewal clause",
             "source_pages": [], "section_title": "",
             "cosine_distance": None, "similarity": None, "keyword_score": 2.0},
        ]}


class RetrievalPhase9Tests(unittest.TestCase):
    def test_keyword_search_matches_exact_terms_and_applies_document_filter(self):
        service = ChromaService.__new__(ChromaService)
        service.chroma_dir = Path(".")
        with patch.object(ChromaService, "get_client_and_collection", return_value=(None, FakeCollection())):
            results = service.keyword_search("renewal notice", "doc-a", 5)
            natural_language_results = service.keyword_search(
                "What is the written notice period?",
                "doc-a",
                5,
            )
            global_results = service.keyword_search("cancel agreement", None, 5)

        self.assertEqual(results["result_count"], 1)
        self.assertEqual(results["matches"][0]["chunk_id"], "a")
        self.assertEqual(results["matches"][0]["source_pages"], [2])
        self.assertIsNone(results["matches"][0]["cosine_distance"])
        self.assertEqual(natural_language_results["matches"][0]["chunk_id"], "a")
        self.assertEqual(global_results["matches"][0]["chunk_id"], "b")

    def test_adjacent_chunk_lookup_requires_real_text_overlap(self):
        seed_text = "A relevant chunk ending in shared text " + ("evidence " * 8)
        shared_text = seed_text[-60:]

        class AdjacentCollection:
            def get(self, where, include):
                self.where = where
                return {
                    "ids": ["neighbor", "unrelated-neighbor"],
                    "documents": [
                        shared_text + " continues with the supporting detail.",
                        "A separate chunk with no matching boundary.",
                    ],
                    "metadatas": [
                        {
                            "document_id": "doc-a", "filename": "A.txt",
                            "file_type": "TXT", "chunk_index": 1,
                            "page_refs": "[4]", "section_title": "Details",
                        },
                        {
                            "document_id": "doc-a", "filename": "A.txt",
                            "file_type": "TXT", "chunk_index": 1,
                            "page_refs": "[]", "section_title": "",
                        },
                    ],
                }

        service = ChromaService.__new__(ChromaService)
        service.chroma_dir = Path(".")
        seed = {
            "chunk_id": "seed",
            "document_id": "doc-a",
            "chunk_index": 0,
            "chunk_text": seed_text,
            "hybrid_score": 0.8,
        }
        collection = AdjacentCollection()
        with patch.object(
            ChromaService,
            "get_client_and_collection",
            return_value=(None, collection),
        ):
            matches = service.adjacent_chunks([seed])

        self.assertEqual([match["chunk_id"] for match in matches], ["neighbor"])
        self.assertEqual(matches[0]["adjacent_to_chunk_id"], "seed")
        self.assertEqual(matches[0]["chunk_overlap_chars"], 60)
        self.assertEqual(matches[0]["source_pages"], [4])
        self.assertEqual(
            collection.where["$and"][0],
            {"document_id": "doc-a"},
        )

    def test_hybrid_search_merges_duplicates_and_preserves_similarity_metadata(self):
        chroma = FakeChroma()
        retrieval = RetrievalService(
            chroma,
            semantic_weight=0.25,
            keyword_weight=0.75,
            rerank_enabled=False,
        )
        results = retrieval.search([0.0], "cancel agreement", None, 3)

        self.assertEqual(len(results["matches"]), 3)
        self.assertEqual(len({match["chunk_id"] for match in results["matches"]}), 3)
        keyword_match = next(match for match in results["matches"] if match["chunk_id"] == "b")
        self.assertEqual(keyword_match["cosine_distance"], 0.4)
        self.assertEqual(keyword_match["keyword_score"], 8.0)

    def test_single_channel_candidates_are_not_penalized_for_missing_scores(self):
        fused = RetrievalService.fuse_candidates(
            [
                {"chunk_id": "semantic-only", "similarity": 0.9},
                {"chunk_id": "shared", "similarity": 0.6},
            ],
            [
                {"chunk_id": "keyword-only", "keyword_score": 8.0},
                {"chunk_id": "shared", "keyword_score": 4.0},
            ],
            semantic_weight=0.65,
            keyword_weight=0.35,
        )
        scores = {match["chunk_id"]: match["hybrid_score"] for match in fused}

        self.assertEqual(scores["semantic-only"], 1.0)
        self.assertEqual(scores["keyword-only"], 1.0)
        self.assertEqual(scores["shared"], 0.0)

    def test_adjacent_evidence_is_added_without_fabricating_similarity(self):
        chroma = FakeChroma()
        chroma.adjacent_candidates = [{
            "chunk_id": "neighbor",
            "document_id": "doc-a",
            "filename": "A.txt",
            "file_type": "TXT",
            "chunk_index": 1,
            "chunk_text": "The renewal clause continues in this adjacent text.",
            "source_pages": [2],
            "section_title": "Renewal",
            "cosine_distance": None,
            "similarity": None,
            "adjacent_to_chunk_id": "a",
            "chunk_overlap_chars": 60,
        }]
        retrieval = RetrievalService(chroma, rerank_enabled=False)

        result = retrieval.search([0.0], "renewal clause", "doc-a", 4)
        neighbor = next(item for item in result["matches"] if item["chunk_id"] == "neighbor")

        self.assertEqual(neighbor["adjacent_to_chunk_id"], "a")
        self.assertEqual(neighbor["chunk_overlap_chars"], 60)
        self.assertEqual(neighbor["source_pages"], [2])
        self.assertIsNone(neighbor["cosine_distance"])
        self.assertIsNone(neighbor["similarity"])

    def test_document_filter_is_forwarded_to_both_retrieval_methods(self):
        chroma = FakeChroma()
        RetrievalService(chroma).search([0.0], "renewal", "doc-a", 2)

        self.assertEqual(chroma.document_filter, "doc-a")

    def test_reranker_prefers_a_chunk_with_direct_question_terms(self):
        candidates = [
            {"chunk_id": "b", "chunk_text": "General contract terms.", "section_title": "",
             "hybrid_score": 0.8},
            {"chunk_id": "a", "chunk_text": "The renewal notice must be written.",
             "section_title": "Renewal", "hybrid_score": 0.7},
        ]

        ranked = RetrievalService._rerank("renewal notice", candidates)

        self.assertEqual(ranked[0]["chunk_id"], "a")

    def test_empty_results_and_reranker_failure_fall_back_to_hybrid_order(self):
        class EmptyChroma:
            def search(self, *args):
                return {"matches": []}

            def keyword_search(self, *args):
                return {"matches": []}

            def adjacent_chunks(self, *args):
                return []

        empty = RetrievalService(EmptyChroma()).search([0.0], "missing", None, 3)
        self.assertEqual(empty["matches"], [])

        class BrokenReranker(RetrievalService):
            @staticmethod
            def _rerank(query, candidates):
                raise RuntimeError("local reranking failure")

        with patch("app.services.retrieval_service.logger.exception"):
            fallback = BrokenReranker(FakeChroma()).search([0.0], "cancel agreement", None, 3)
        expected = RetrievalService(
            FakeChroma(),
            rerank_enabled=False,
        ).search([0.0], "cancel agreement", None, 3)["matches"]
        self.assertEqual(
            [match["chunk_id"] for match in fallback["matches"]],
            [match["chunk_id"] for match in expected],
        )
        self.assertEqual(fallback["matches"][0]["cosine_distance"], expected[0]["cosine_distance"])

if __name__ == "__main__":
    unittest.main()
