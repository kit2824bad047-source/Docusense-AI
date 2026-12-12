import unittest
import tempfile
from pathlib import Path
from unittest.mock import Mock

from app.core.config import Settings
from app.schemas.chat import ChatQuestion
from app.services.prompt_service import build_user_prompt
from app.services.rag_service import NO_CONTEXT_ANSWER, RAGService


def source(source_id, document_id="doc-a", chunk_id="chunk-a", filename="A.pdf"):
    return {
        "source_id": source_id,
        "document_id": document_id,
        "filename": filename,
        "chunk_id": chunk_id,
        "chunk_index": 0,
        "source_pages": [3],
        "page_references": [3],
        "chunk_text": "Evidence from the document.",
        "relevant_text": "Evidence from the document.",
        "section_title": "Overview",
        "cosine_distance": 0.2,
        "similarity": 0.8,
        "relevance_score": 0.9,
    }


class RAGPhase9Tests(unittest.TestCase):
    def test_accepts_citations_only_for_retrieved_source_ids(self):
        answer = "The notice period is 30 days [S1]. [S9]"

        result = RAGService.validate_citations(answer, [source("S1")])

        self.assertEqual(result, "The notice period is 30 days [S1].")

    def test_final_citation_metadata_maps_only_valid_sources_and_available_pages(self):
        source_without_pages = source("S2", "doc-b", "chunk-b", "B.pdf")
        source_without_pages["page_references"] = []

        result = RAGService.citation_verification(
            "Claim [S1]. Another claim [S2]. Invalid [S9].",
            [source("S1"), source_without_pages],
        )

        self.assertEqual(result["status"], "invalid_source_mapping")
        self.assertEqual(result["invalid_source_ids"], ["S9"])
        self.assertEqual(
            result["verified_citations"],
            [
                {
                    "source_id": "S1",
                    "document_id": "doc-a",
                    "filename": "A.pdf",
                    "chunk_id": "chunk-a",
                    "page_references": [3],
                },
                {
                    "source_id": "S2",
                    "document_id": "doc-b",
                    "filename": "B.pdf",
                    "chunk_id": "chunk-b",
                },
            ],
        )
        self.assertFalse(result["semantic_entailment_verified"])

    def test_missing_or_invalid_citations_use_no_context_fallback(self):
        self.assertEqual(
            RAGService.validate_citations("The answer is 30 days.", [source("S1")]),
            NO_CONTEXT_ANSWER,
        )
        self.assertEqual(
            RAGService.validate_citations("The answer is 30 days [S2].", [source("S1")]),
            NO_CONTEXT_ANSWER,
        )

    def test_removes_combined_invalid_citation_format_before_returning_answer(self):
        answer = "The results are conclusive [S1, S2]. A detail is supported [S1]."

        validated = RAGService.validate_citations(answer, [source("S1"), source("S2")])

        self.assertEqual(validated, "The results are conclusive. A detail is supported [S1].")

    def test_claim_audit_identifies_uncited_unsupported_and_invalid_claims(self):
        answer = (
            "The notice requires 30 days [S1]. "
            "The policy also guarantees a refund. "
            "The refund is unlimited [S9]."
        )

        audit = RAGService.audit_citations(answer, [source("S1")])

        self.assertEqual(
            [item["status"] for item in audit],
            ["unsupported_by_lexical_proxy", "uncited_claim", "invalid_source_id"],
        )
        self.assertEqual(audit[0]["sources"][0]["document_id"], "doc-a")
        self.assertEqual(audit[0]["sources"][0]["chunk_id"], "chunk-a")

    def test_claim_audit_marks_retrieved_evidence_overlap_as_proxy_only(self):
        evidence = source("S1")
        evidence["relevant_text"] = "The notice requires written notification."

        audit = RAGService.audit_citations("The notice requires written notification. [S1]", [evidence])

        self.assertEqual(audit[0]["status"], "lexically_supported")
        self.assertEqual(audit[0]["sources"][0]["page_references"], [3])

    def test_claim_audit_distinguishes_uncited_abstention_from_factual_claim(self):
        audit = RAGService.audit_citations(
            "The information was not found in the uploaded documents.",
            [source("S1")],
        )

        self.assertEqual(audit[0]["status"], "abstention")

    def test_claim_audit_flags_combined_citation_ids_as_invalid_format(self):
        audit = RAGService.audit_citations(
            "The results are conclusive [S1, S2].",
            [source("S1"), source("S2", "doc-b", "chunk-b", "B.pdf")],
        )

        self.assertEqual(audit[0]["status"], "invalid_citation_format")

    def test_multiple_document_sources_keep_their_document_and_page_mapping(self):
        matches = [
            {
                "chunk_id": "chunk-a", "document_id": "doc-a", "filename": "A.pdf",
                "chunk_index": 1, "chunk_text": "Evidence from A.", "source_pages": [2],
                "cosine_distance": 0.1, "relevance_score": 0.9,
            },
            {
                "chunk_id": "chunk-b", "document_id": "doc-b", "filename": "B.pdf",
                "chunk_index": 4, "chunk_text": "Evidence from B.", "source_pages": [7],
                "cosine_distance": None, "relevance_score": 0.8,
            },
        ]

        sources = RAGService._assemble_sources(matches, 200)

        self.assertEqual([item["source_id"] for item in sources], ["S1", "S2"])
        self.assertEqual(sources[0]["document_id"], "doc-a")
        self.assertEqual(sources[0]["page_references"], [2])
        self.assertEqual(sources[1]["document_id"], "doc-b")
        self.assertEqual(sources[1]["page_references"], [7])
        self.assertIsNone(sources[1]["cosine_distance"])
        self.assertEqual(RAGService.validate_citations("Compare [S1] with [S2].", sources), "Compare [S1] with [S2].")

    def test_context_is_bounded_deduplicated_and_keeps_source_metadata(self):
        duplicate = {
            "chunk_id": "chunk-a-copy", "document_id": "doc-a", "filename": "A.pdf",
            "chunk_index": 1, "chunk_text": "Evidence from the document.",
            "source_pages": [3], "cosine_distance": 0.3,
        }
        sources = RAGService._assemble_sources(
            [source("S1"), duplicate, source("S2", "doc-b", "chunk-b", "B.pdf")],
            45,
        )

        self.assertEqual(len(sources), 2)
        self.assertLessEqual(sum(len(item["relevant_text"]) for item in sources), 45)
        self.assertEqual(sources[0]["chunk_id"], "chunk-a")
        self.assertEqual(sources[0]["page_references"], [3])
        self.assertEqual(sources[0]["section_title"], "Overview")
        self.assertEqual(sources[0]["similarity"], 0.8)
        self.assertEqual(sources[1]["document_id"], "doc-b")

    def test_prompt_groups_evidence_by_document_and_includes_citation_identity(self):
        prompt = build_user_prompt(
            "Compare these documents.",
            [source("S1"), source("S2", "doc-b", "chunk-b", "B.pdf")],
            [],
        )

        self.assertIn("Evidence from document: A.pdf", prompt)
        self.assertIn("Evidence from document: B.pdf", prompt)
        self.assertIn("[S1] Filename: A.pdf", prompt)
        self.assertIn("Section: Overview", prompt)

    def test_prompt_does_not_invent_page_references(self):
        evidence = source("S1")
        evidence["page_references"] = []

        prompt = build_user_prompt("What is stated?", [evidence], [])

        self.assertIn("No reliable page metadata", prompt)
        self.assertNotIn("Pages ", prompt)

    def test_prepare_and_generate_use_hybrid_multi_document_evidence(self):
        class FakeChroma:
            def __init__(self):
                self.document_filter = None

            def get_metadata(self, document_id):
                return {"id": document_id}

            def search(self, query_vector, query, document_id, top_k):
                self.document_filter = document_id
                return {"matches": [
                    {
                        "chunk_id": "chunk-a", "document_id": "doc-a", "filename": "A.pdf",
                        "chunk_index": 0, "chunk_text": "The renewal period is 30 days.",
                        "source_pages": [2], "section_title": "Renewal",
                        "cosine_distance": 0.1, "similarity": 0.9,
                    },
                    {
                        "chunk_id": "chunk-b", "document_id": "doc-b", "filename": "B.pdf",
                        "chunk_index": 1, "chunk_text": "Maintenance requires isolation.",
                        "source_pages": [5], "section_title": "Safety",
                        "cosine_distance": 0.2, "similarity": 0.8,
                    },
                    {
                        "chunk_id": "chunk-c", "document_id": "doc-c", "filename": "C.pdf",
                        "chunk_index": 2, "chunk_text": "An unrelated fact.",
                        "source_pages": [1], "section_title": "",
                        "cosine_distance": 0.95, "similarity": 0.05,
                    },
                ]}

            def keyword_search(self, query, document_id, top_k):
                return {"matches": [
                    {
                        "chunk_id": "chunk-b", "document_id": "doc-b", "filename": "B.pdf",
                        "chunk_index": 1, "chunk_text": "Maintenance requires isolation.",
                        "source_pages": [5], "section_title": "Safety",
                        "cosine_distance": None, "similarity": None, "keyword_score": 4.0,
                    },
                ]}

            def adjacent_chunks(self, matches):
                return []

        class FakeEmbeddings:
            def generate_individual(self, chunk, document_id):
                return {"vector": [1.0, 0.0]}

        with tempfile.TemporaryDirectory() as temporary_directory:
            settings = Settings(
                _env_file=None,
                UPLOAD_DIR=str(Path(temporary_directory) / "uploads"),
                CHROMA_PERSIST_DIR=str(Path(temporary_directory) / "chroma"),
                GEMINI_API_KEY="test-key",
                RAG_DEFAULT_TOP_K=5,
                RAG_MAX_CONTEXT_CHARS=12000,
                RAG_MAX_COSINE_DISTANCE=0.85,
            )
            chroma = FakeChroma()
            rag = RAGService(settings, chroma, FakeEmbeddings())
            rag.llm.generate = Mock(return_value="A 30-day renewal period [S1]; isolation is required [S2].")
            request = ChatQuestion(
                question="Compare the requirements in both documents.",
                top_k=3,
                max_context_chars=1000,
            )

            prepared = rag.prepare_turn(request)
            result = rag.generate_answer(prepared)

        self.assertIsNone(chroma.document_filter)
        self.assertEqual([item["document_id"] for item in prepared["sources"]], ["doc-a", "doc-b"])
        self.assertEqual([item["source_id"] for item in prepared["sources"]], ["S1", "S2"])
        self.assertIn("Evidence from document: A.pdf", prepared["prompt"])
        self.assertIn("Evidence from document: B.pdf", prepared["prompt"])
        self.assertEqual(result["answer"], "A 30-day renewal period [S1]; isolation is required [S2].")
        self.assertEqual(result["sources"][1]["page_references"], [5])
        self.assertEqual(result["sources"][1]["cosine_distance"], 0.2)

    def test_unanswerable_question_uses_fallback_without_calling_generation(self):
        class EmptyChroma:
            def get_metadata(self, document_id):
                return {"id": document_id}

            def search(self, *args):
                return {"matches": []}

            def keyword_search(self, *args):
                return {"matches": []}

            def adjacent_chunks(self, *args):
                return []

        class FakeEmbeddings:
            def generate_individual(self, chunk, document_id):
                return {"vector": [1.0, 0.0]}

        with tempfile.TemporaryDirectory() as temporary_directory:
            settings = Settings(
                _env_file=None,
                UPLOAD_DIR=str(Path(temporary_directory) / "uploads"),
                CHROMA_PERSIST_DIR=str(Path(temporary_directory) / "chroma"),
                GEMINI_API_KEY="test-key",
            )
            rag = RAGService(settings, EmptyChroma(), FakeEmbeddings())
            rag.llm.generate = Mock()
            prepared = rag.prepare_turn(ChatQuestion(question="What is not in the documents?"))
            result = rag.generate_answer(prepared)

        self.assertFalse(prepared["has_context"])
        self.assertEqual(result["answer"], NO_CONTEXT_ANSWER)
        rag.llm.generate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
