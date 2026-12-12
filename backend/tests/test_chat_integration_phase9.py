import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.routes.chat import CitationMarkerFilter, get_rag_service, router
from app.api.dependencies import get_current_user
from app.core.config import Settings
from app.services.llm_service import LLMService
from app.services.rag_service import NO_CONTEXT_ANSWER, RAGService


SOURCE = {
    "source_id": "S1",
    "document_id": "doc-1",
    "filename": "guide.pdf",
    "chunk_id": "chunk-1",
    "chunk_index": 0,
    "page_references": [1],
    "relevant_text": "A verified fact.",
    "section_title": "",
    "cosine_distance": 0.2,
    "relevance_score": 0.9,
}


class FakeModels:
    def generate_content(self, **kwargs):
        return type("Response", (), {"text": "A verified fact [S1]."})()

    def generate_content_stream(self, **kwargs):
        return [
            type("Response", (), {"text": "A verified "})(),
            type("Response", (), {"text": "fact [S1]."})(),
        ]


class FakeLLM:
    def __init__(self):
        self.models = FakeModels()

    def stream(self, prompt):
        return (response.text for response in self.models.generate_content_stream())


class FakeRAG:
    def __init__(self):
        self.llm = FakeLLM()

    def prepare_turn(self, request, owner_id=None):
        return {
            "conversation_id": "conversation-1",
            "sources": [SOURCE],
            "prompt": "Only use the supplied evidence.",
            "has_context": True,
            "model_name": "gemini-3.5-flash-lite",
        }

    def generate_answer(self, prepared):
        return {
            "answer": "A verified fact [S1].",
            "conversation_id": prepared["conversation_id"],
            "sources": prepared["sources"],
            "retrieved_chunk_count": 1,
            "model_name": prepared["model_name"],
            "processing_ms": 1,
            "citation_audit": [],
        }

    def finish_stream(self, prepared, streamed_answer):
        return {
            "answer": streamed_answer,
            "conversation_id": prepared["conversation_id"],
            "sources": prepared["sources"],
            "retrieved_chunk_count": 1,
            "model_name": prepared["model_name"],
            "processing_ms": 1,
            "citation_audit": [],
            "citation_verification": RAGService.citation_verification(
                streamed_answer,
                prepared["sources"],
            ),
        }


class InvalidCitationLLM:
    def stream(self, prompt):
        return iter(["Unsupported claim [S9]."])


class CitationValidatingFakeRAG(FakeRAG):
    def __init__(self):
        super().__init__()
        self.llm = InvalidCitationLLM()

    def finish_stream(self, prepared, streamed_answer):
        return {
            "answer": RAGService.validate_citations(streamed_answer, prepared["sources"]),
            "conversation_id": prepared["conversation_id"],
            "sources": prepared["sources"],
            "retrieved_chunk_count": 1,
            "model_name": prepared["model_name"],
            "processing_ms": 1,
            "citation_audit": RAGService.audit_citations(streamed_answer, prepared["sources"]),
        }


class ChatIntegrationPhase9Tests(unittest.TestCase):
    def test_citation_filter_buffers_split_and_combined_citation_markers(self):
        citation_filter = CitationMarkerFilter()

        self.assertEqual(citation_filter.feed("Fact [S"), "Fact ")
        self.assertEqual(citation_filter.feed("1] and [S2, "), " and ")
        self.assertEqual(citation_filter.feed("S3]."), ".")
        self.assertEqual(citation_filter.finish(), "")

    def test_citation_filter_removes_invalid_and_malformed_source_markers(self):
        citation_filter = CitationMarkerFilter()

        visible = citation_filter.feed("Fact [S999], also [S1,S2].")

        self.assertEqual(visible, "Fact , also .")

    def test_streaming_emits_provisional_text_but_not_unverified_citations(self):
        application = FastAPI()
        application.include_router(router, prefix="/api")
        application.dependency_overrides[get_rag_service] = CitationValidatingFakeRAG
        application.dependency_overrides[get_current_user] = lambda: {"id": "test-user", "email": "test@example.com", "display_name": "Test"}

        with TestClient(application) as client:
            response = client.post(
                "/api/chat/stream",
                json={"question": "What is stated?"},
            )

        token_payloads = [
            json.loads(block.split("data:", 1)[1].strip())
            for block in response.text.split("\n\n")
            if block.startswith("event: token")
        ]
        self.assertEqual("".join(item["text"] for item in token_payloads), "Unsupported claim .")
        self.assertTrue(all(item["provisional"] for item in token_payloads))
        self.assertTrue(all(not item["citations_verified"] for item in token_payloads))

    def test_gemini_generation_timeout_maps_to_gateway_timeout(self):
        settings = Settings(_env_file=None, GEMINI_API_KEY="test-key")
        client = Mock()
        client.models.generate_content.side_effect = TimeoutError(
            "Gemini request timed out"
        )
        service = LLMService(settings)

        with patch(
            "app.services.llm_service._get_gemini_client",
            return_value=client,
        ), patch.object(LLMService, "_generation_config", return_value={}):
            with self.assertRaises(HTTPException) as raised:
                service.generate("A question")

        self.assertEqual(raised.exception.status_code, 504)
        self.assertIn("timed out", raised.exception.detail)
    def test_gemini_generation_adapter_uses_existing_model_without_network(self):
        service = LLMService(Settings(GEMINI_API_KEY="test-key"))
        with patch("app.services.llm_service._get_gemini_client", return_value=FakeLLM()):
            answer = service.generate("prompt")
            streamed = list(service.stream("prompt"))

        self.assertEqual(answer, "A verified fact [S1].")
        self.assertEqual("".join(streamed), answer)

    def test_gemini_stream_rejects_empty_or_malformed_provider_responses(self):
        class EmptyModels:
            def generate_content_stream(self, **kwargs):
                return [
                    type("Response", (), {"text": None})(),
                    object(),
                ]

        service = LLMService(Settings(_env_file=None, GEMINI_API_KEY="test-key"))
        with patch(
            "app.services.llm_service._get_gemini_client",
            return_value=type("Client", (), {"models": EmptyModels()})(),
        ), patch.object(LLMService, "_generation_config", return_value={}):
            with self.assertRaises(HTTPException) as raised:
                list(service.stream("prompt"))
        self.assertEqual(raised.exception.status_code, 502)
        self.assertIn("empty streaming", raised.exception.detail)

    def test_chat_ask_and_sse_keep_response_and_event_contracts(self):
        application = FastAPI()
        application.include_router(router, prefix="/api")
        application.dependency_overrides[get_rag_service] = FakeRAG
        application.dependency_overrides[get_current_user] = lambda: {"id": "test-user", "email": "test@example.com", "display_name": "Test"}

        with TestClient(application) as client:
            response = client.post("/api/chat/ask", json={"question": "What is stated?"})
            stream_response = client.post(
                "/api/chat/stream",
                json={"question": "What is stated?"},
            )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["sources"][0]["source_id"], "S1")
        self.assertEqual(stream_response.status_code, 200)
        for event_name in ("event: meta", "event: token", "event: done"):
            self.assertIn(event_name, stream_response.text)
        self.assertIn('"source_id": "S1"', stream_response.text)
        event_blocks = stream_response.text.strip().split("\n\n")
        token_event = next(block for block in event_blocks if block.startswith("event: token"))
        done_event = next(block for block in event_blocks if block.startswith("event: done"))
        token_payload = json.loads(token_event.split("data:", 1)[1].strip())
        done_payload = json.loads(done_event.split("data:", 1)[1].strip())
        self.assertNotIn("[S1]", token_payload["text"])
        self.assertFalse(token_payload["citations_verified"])
        self.assertIn("[S1]", done_payload["answer"])
        citation = done_payload["citation_verification"]["verified_citations"][0]
        self.assertEqual(citation["chunk_id"], "chunk-1")
        self.assertEqual(citation["document_id"], "doc-1")

    def test_sse_done_event_rejects_unsupported_source_ids(self):
        application = FastAPI()
        application.include_router(router, prefix="/api")
        application.dependency_overrides[get_rag_service] = CitationValidatingFakeRAG
        application.dependency_overrides[get_current_user] = lambda: {"id": "test-user", "email": "test@example.com", "display_name": "Test"}

        with TestClient(application) as client:
            response = client.post(
                "/api/chat/stream",
                json={"question": "What is stated?"},
            )

        blocks = response.text.strip().split("\n\n")
        token_payloads = []
        done_payload = None
        for block in blocks:
            event_name = next(
                line.split(":", 1)[1].strip()
                for line in block.splitlines()
                if line.startswith("event:")
            )
            payload_line = next(
                line.split(":", 1)[1].strip()
                for line in block.splitlines()
                if line.startswith("data:")
            )
            if event_name == "token":
                token_payloads.append(json.loads(payload_line)["text"])
            elif event_name == "done":
                done_payload = json.loads(payload_line)

        self.assertEqual(response.status_code, 200)
        self.assertNotIn("[S9]", "".join(token_payloads))
        self.assertEqual(done_payload["answer"], NO_CONTEXT_ANSWER)
        self.assertNotIn("[S9]", done_payload["answer"])

    def test_upstream_failure_has_no_success_answer_and_keeps_user_only_turn(self):
        class FakeChroma:
            def search(self, query_vector, query, document_id, top_k, owner_id=None):
                return {"matches": [{
                    **SOURCE,
                    "file_type": "PDF",
                    "chunk_text": "A verified fact.",
                    "source_pages": [1],
                    "similarity": 0.8,
                }]}

            def keyword_search(self, query, document_id, top_k, owner_id=None):
                return {"matches": []}

            def adjacent_chunks(self, matches, owner_id=None):
                return []

        class FakeEmbeddings:
            def generate_individual(self, chunk, document_id):
                return {"vector": [1.0] * 384}

        def failing_stream(prompt):
            yield "Partial answer [S9]"
            raise HTTPException(status_code=502, detail="Gemini could not complete the request.")

        with tempfile.TemporaryDirectory() as temporary_directory:
            settings = Settings(
                _env_file=None,
                UPLOAD_DIR=str(Path(temporary_directory) / "uploads"),
                CHROMA_PERSIST_DIR=str(Path(temporary_directory) / "chroma"),
                GEMINI_API_KEY="test-key",
            )
            rag = RAGService(settings, FakeChroma(), FakeEmbeddings())
            rag.llm.generate = Mock(
                side_effect=HTTPException(
                    status_code=502,
                    detail="Gemini could not complete the request.",
                )
            )
            rag.llm.stream = failing_stream

            application = FastAPI()
            application.include_router(router, prefix="/api")
            application.dependency_overrides[get_rag_service] = lambda: rag
            application.dependency_overrides[get_current_user] = lambda: {"id": "test-user", "email": "test@example.com", "display_name": "Test"}

            with TestClient(application) as client:
                ask_response = client.post(
                    "/api/chat/ask",
                    json={"question": "What is the verified fact?"},
                )
                ask_conversation = client.get("/api/chat/conversations").json()[0]
                stream_response = client.post(
                    "/api/chat/stream",
                    json={"question": "Stream the verified fact?"},
                )
                events = [
                    block for block in stream_response.text.strip().split("\n\n")
                    if block
                ]
                event_names = [
                    next(
                        line.split(":", 1)[1].strip()
                        for line in block.splitlines()
                        if line.startswith("event:")
                    )
                    for block in events
                ]
                meta = json.loads(next(
                    line.split(":", 1)[1].strip()
                    for line in events[0].splitlines()
                    if line.startswith("data:")
                ))
                ask_persisted = client.get(
                    f"/api/chat/conversations/{ask_conversation['conversation_id']}"
                ).json()
                stream_persisted = client.get(
                    f"/api/chat/conversations/{meta['conversation_id']}"
                ).json()

        self.assertEqual(ask_response.status_code, 502)
        self.assertNotIn("answer", ask_response.json())
        self.assertEqual(event_names, ["meta", "token", "error"])
        self.assertNotIn("done", event_names)
        self.assertNotIn("[S9]", stream_response.text)
        self.assertIn('"provisional": true', stream_response.text)
        self.assertEqual(
            [message["role"] for message in ask_persisted["messages"]],
            ["user"],
        )
        self.assertEqual(
            [message["role"] for message in stream_persisted["messages"]],
            ["user"],
        )


if __name__ == "__main__":
    unittest.main()
