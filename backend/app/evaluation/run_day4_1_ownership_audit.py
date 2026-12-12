"""Reproduce Day 4 ownership isolation using disposable SQLite and ChromaDB data."""

from __future__ import annotations

import json
import gc
import tempfile
from pathlib import Path
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import get_auth_store
from app.api.routes.auth import router as auth_router
from app.api.routes.chat import get_rag_service, router as chat_router
from app.api.routes.documents import router as documents_router
from app.api.routes.vectors import (
    get_embedding_service as get_vector_embedding_service,
    router as vectors_router,
)
from app.core.config import Settings, get_settings
from app.services.auth_store import AuthStore
from app.services.chroma_service import ChromaService, VECTOR_DIMENSIONS
from app.services.rag_service import RAGService
from app.services.retrieval_service import RetrievalService


OWNER_A_VECTOR = [1.0] + [0.0] * (VECTOR_DIMENSIONS - 1)
OWNER_B_VECTOR = [0.0, 1.0] + [0.0] * (VECTOR_DIMENSIONS - 2)
OWNER_B_SECRET = "ZQXPRIVATEMARKER733"


class FixedEmbeddings:
    def generate_individual(self, *_args: Any, **_kwargs: Any) -> dict[str, Any]:
        return {"vector": OWNER_A_VECTOR}


class CapturingLLM:
    def __init__(self) -> None:
        self.prompts: list[str] = []

    def stream(self, prompt: str):
        self.prompts.append(prompt)
        yield "Owner A reports 61 percent [S1]."


def _record(
    *,
    case: str,
    user: str,
    scope: str,
    status_code: int | str,
    matches: list[dict[str, Any]] | None = None,
    expected: str,
    actual: str,
) -> dict[str, Any]:
    matches = matches or []
    return {
        "case": case,
        "authenticated_user": user,
        "requested_scope": scope,
        "http_status": status_code,
        "returned_document_ids": sorted({str(match.get("document_id", "")) for match in matches if match.get("document_id")}),
        "returned_filenames": sorted({str(match.get("filename", "")) for match in matches if match.get("filename")}),
        "returned_chunk_ids": sorted({str(match.get("chunk_id", "")) for match in matches if match.get("chunk_id")}),
        "expected_result": expected,
        "actual_result": actual,
    }


def run_audit(root: Path) -> dict[str, Any]:
    ChromaService._client = None
    ChromaService._collection = None

    upload_dir = root / "uploads"
    chroma_dir = root / "chroma"
    settings = Settings(
        _env_file=None,
        UPLOAD_DIR=str(upload_dir),
        CHROMA_PERSIST_DIR=str(chroma_dir),
        GEMINI_API_KEY="",
    )
    auth = AuthStore(str(upload_dir))
    auth.register("owner-a@example.invalid", "disposable-password", "Owner A")
    auth.register("owner-b@example.invalid", "disposable-password", "Owner B")
    owner_a = auth.login("owner-a@example.invalid", "disposable-password")
    owner_b = auth.login("owner-b@example.invalid", "disposable-password")
    owner_a_id = owner_a["user"]["id"]
    owner_b_id = owner_b["user"]["id"]
    owner_a_headers = {"Authorization": f"Bearer {owner_a['access_token']}"}
    owner_b_headers = {"Authorization": f"Bearer {owner_b['access_token']}"}

    metadata_dir = upload_dir / "metadata"
    files_dir = upload_dir / "files"
    metadata_dir.mkdir(parents=True, exist_ok=True)
    files_dir.mkdir(parents=True, exist_ok=True)
    docs = {
        "doc-owner-a": {
            "id": "doc-owner-a",
            "name": "Owner A Notes.txt",
            "file_type": "TXT",
            "owner_id": owner_a_id,
            "stored_name": "owner-a.txt",
            "text": "Owner A reports a result of 61 percent for its own study.",
            "vector": OWNER_A_VECTOR,
            "chunks": [("chunk-owner-a-0", 0, "Owner A reports a result of 61 percent for its own study.")],
        },
        "doc-owner-b": {
            "id": "doc-owner-b",
            "name": "Owner B Private.txt",
            "file_type": "TXT",
            "owner_id": owner_b_id,
            "stored_name": "owner-b.txt",
            "text": f"{OWNER_B_SECRET}: Owner B private result is 73.3 percent.",
            "vector": OWNER_B_VECTOR,
            "chunks": [
                ("chunk-owner-b-0", 0, f"{OWNER_B_SECRET}: Owner B private result is 73.3 percent."),
                ("chunk-owner-b-1", 1, "Owner B adjacent private continuation."),
            ],
        },
    }
    for document_id, document in docs.items():
        (files_dir / document["stored_name"]).write_text(document["text"], encoding="utf-8")
        (metadata_dir / f"{document_id}.json").write_text(
            json.dumps({
                "id": document_id,
                "name": document["name"],
                "file_type": document["file_type"],
                "size": len(document["text"]),
                "uploaded_at": "2026-12-05T00:00:00+00:00",
                "stored_name": document["stored_name"],
                "owner_id": document["owner_id"],
                "processing_status": "indexed",
            }),
            encoding="utf-8",
        )

    chroma = ChromaService(str(upload_dir), str(chroma_dir))
    _, collection = chroma.get_client_and_collection(str(chroma_dir))
    ids: list[str] = []
    texts: list[str] = []
    vectors: list[list[float]] = []
    metadatas: list[dict[str, Any]] = []
    for document_id, document in docs.items():
        for chunk_id, chunk_index, text in document["chunks"]:
            ids.append(chunk_id)
            texts.append(text)
            vectors.append(document["vector"])
            metadatas.append({
                "document_id": document_id,
                "owner_id": document["owner_id"],
                "chunk_id": chunk_id,
                "chunk_index": chunk_index,
                "filename": document["name"],
                "file_type": document["file_type"],
                "page_start": 0,
                "page_end": 0,
                "page_refs": "[]",
                "section_title": "",
            })
    collection.upsert(ids=ids, embeddings=vectors, documents=texts, metadatas=metadatas)
    vector_count_before = collection.count()

    embeddings = FixedEmbeddings()
    retrieval = RetrievalService(chroma)
    rag = RAGService(settings, chroma, embeddings)  # type: ignore[arg-type]
    llm = CapturingLLM()
    rag.llm = llm  # type: ignore[assignment]

    app = FastAPI()
    app.include_router(auth_router, prefix="/api")
    app.include_router(chat_router, prefix="/api")
    app.include_router(documents_router, prefix="/api")
    app.include_router(vectors_router, prefix="/api")
    app.dependency_overrides[get_settings] = lambda: settings
    app.dependency_overrides[get_auth_store] = lambda: auth
    app.dependency_overrides[get_rag_service] = lambda: rag
    app.dependency_overrides[get_vector_embedding_service] = lambda: embeddings

    rows: list[dict[str, Any]] = []
    with TestClient(app) as client:
        semantic = chroma.search(OWNER_B_VECTOR, OWNER_B_SECRET, None, 10, owner_id=owner_a_id)
        rows.append(_record(
            case="semantic retrieval",
            user="Owner A",
            scope="all authorized documents; query targets Owner B's marker",
            status_code="N/A (service-level; no semantic-only route beyond vector API)",
            matches=semantic["matches"],
            expected="No Owner B document or chunk",
            actual="Owner B content absent" if all(item["document_id"] != "doc-owner-b" for item in semantic["matches"]) else "Owner B content returned",
        ))

        keyword = chroma.keyword_search(OWNER_B_SECRET, None, 10, owner_id=owner_a_id)
        rows.append(_record(
            case="BM25 keyword retrieval",
            user="Owner A",
            scope="all authorized documents; exact Owner B-only marker",
            status_code="N/A (service-level; no standalone BM25 HTTP route)",
            matches=keyword["matches"],
            expected="Empty result; no Owner B document or chunk",
            actual="Empty authorized result" if not keyword["matches"] else "One or more matches returned",
        ))

        reranked_ids: list[str] = []
        original_rerank = retrieval._rerank

        def capture_rerank(query: str, matches: list[dict[str, Any]]) -> list[dict[str, Any]]:
            reranked_ids.extend(str(item["document_id"]) for item in matches)
            return original_rerank(query, matches)

        retrieval._rerank = capture_rerank  # type: ignore[method-assign]
        hybrid = retrieval.search(
            OWNER_B_VECTOR,
            OWNER_B_SECRET,
            None,
            10,
            owner_id=owner_a_id,
        )
        rows.append(_record(
            case="hybrid fusion and reranking",
            user="Owner A",
            scope="all authorized documents; semantic + keyword + local reranker",
            status_code="N/A (service-level; no standalone hybrid HTTP route)",
            matches=hybrid["matches"],
            expected="Owner B absent before and after fusion/reranking",
            actual=(
                "Owner B absent at fusion/reranking"
                if "doc-owner-b" not in reranked_ids
                and all(item["document_id"] != "doc-owner-b" for item in hybrid["matches"])
                else "Owner B reached fusion/reranking"
            ),
        ))

        b_seed = {
            "chunk_id": "chunk-owner-b-0",
            "document_id": "doc-owner-b",
            "chunk_index": 0,
            "chunk_text": docs["doc-owner-b"]["chunks"][0][2],
            "hybrid_score": 1.0,
        }
        adjacent = chroma.adjacent_chunks([b_seed], owner_id=owner_a_id)
        rows.append(_record(
            case="adjacent chunk expansion",
            user="Owner A",
            scope="attempt expansion from Owner B seed under Owner A filter",
            status_code="N/A (service-level; no separate HTTP route)",
            matches=adjacent,
            expected="No Owner B adjacent chunk",
            actual="No adjacent private chunk returned" if not adjacent else "Private adjacent chunk returned",
        ))

        api_semantic = client.post(
            "/api/vectors/search",
            headers=owner_a_headers,
            json={"query": OWNER_B_SECRET, "top_k": 10},
        )
        api_matches = api_semantic.json().get("matches", []) if api_semantic.status_code == 200 else []
        rows.append(_record(
            case="authenticated semantic search API",
            user="Owner A",
            scope="all authorized documents",
            status_code=api_semantic.status_code,
            matches=api_matches,
            expected="HTTP 200 with no Owner B document or chunk",
            actual="Owner B absent" if api_semantic.status_code == 200 and all(item["document_id"] != "doc-owner-b" for item in api_matches) else "Unexpected response or private result",
        ))

        selected_b = client.post(
            "/api/chat/stream",
            headers=owner_a_headers,
            json={"question": "What is the private result?", "document_id": "doc-owner-b"},
        )
        rows.append(_record(
            case="selected-document mode (unauthorized document)",
            user="Owner A",
            scope="selected document doc-owner-b",
            status_code=selected_b.status_code,
            expected="HTTP 404; retrieval does not begin",
            actual="Access denied" if selected_b.status_code == 404 else "Unexpected response",
        ))

        selected_a = client.post(
            "/api/chat/stream",
            headers=owner_a_headers,
            json={"question": "What result does Owner A report?", "document_id": "doc-owner-a"},
        )
        selected_a_sources = []
        if selected_a.status_code == 200:
            for block in selected_a.text.split("\n\n"):
                if block.startswith("event: meta"):
                    selected_a_sources = json.loads(block.split("data:", 1)[1])["sources"]
                    break
        rows.append(_record(
            case="selected-document mode (authorized document)",
            user="Owner A",
            scope="selected document doc-owner-a",
            status_code=selected_a.status_code,
            matches=selected_a_sources,
            expected="HTTP 200; only Owner A source metadata/content",
            actual="Only Owner A source returned" if selected_a.status_code == 200 and all(item["document_id"] == "doc-owner-a" for item in selected_a_sources) else "Unexpected response or source",
        ))

        all_documents = client.post(
            "/api/chat/stream",
            headers=owner_a_headers,
            json={"question": "What result does Owner A report?"},
        )
        all_sources = []
        if all_documents.status_code == 200:
            for block in all_documents.text.split("\n\n"):
                if block.startswith("event: meta"):
                    all_sources = json.loads(block.split("data:", 1)[1])["sources"]
                    break
        prompt = llm.prompts[-1] if llm.prompts else ""
        sse_private_leak = OWNER_B_SECRET in all_documents.text
        rows.append(_record(
            case="all-authorized-documents context, prompt, and SSE",
            user="Owner A",
            scope="all documents owned by Owner A",
            status_code=all_documents.status_code,
            matches=all_sources,
            expected="Only Owner A source in context/prompt/SSE; no Owner B marker",
            actual=(
                "Owner B source/content absent from context, captured prompt, and SSE"
                if all_documents.status_code == 200
                and all(item["document_id"] == "doc-owner-a" for item in all_sources)
                and OWNER_B_SECRET not in prompt
                and not sse_private_leak
                else "Unexpected source/content exposure"
            ),
        ))

        b_metadata = client.get("/api/documents/doc-owner-b", headers=owner_a_headers)
        rows.append(_record(
            case="direct document metadata access",
            user="Owner A",
            scope="document doc-owner-b",
            status_code=b_metadata.status_code,
            expected="HTTP 404 with no Owner B metadata",
            actual="Access denied" if b_metadata.status_code == 404 else "Unexpected response",
        ))

        b_delete = client.delete("/api/documents/doc-owner-b", headers=owner_a_headers)
        b_metadata_path = metadata_dir / "doc-owner-b.json"
        b_still_exists = b_metadata_path.is_file() and collection.get(
            where={"document_id": "doc-owner-b"},
            include=[],
        ).get("ids")
        rows.append(_record(
            case="unauthorized document deletion",
            user="Owner A",
            scope="delete document doc-owner-b",
            status_code=b_delete.status_code,
            expected="HTTP 404; Owner B metadata and vectors remain",
            actual="Deletion denied; Owner B record and vectors remain" if b_delete.status_code == 404 and b_still_exists else "Unexpected deletion result",
        ))

        b_metadata_owned = client.get("/api/documents/doc-owner-b", headers=owner_b_headers)
        b_semantic_owned = chroma.search(OWNER_B_VECTOR, OWNER_B_SECRET, None, 10, owner_id=owner_b_id)
        rows.append(_record(
            case="Owner B access to own document",
            user="Owner B",
            scope="document metadata and semantic retrieval for doc-owner-b",
            status_code=b_metadata_owned.status_code,
            matches=b_semantic_owned["matches"],
            expected="HTTP 200; Owner B document/chunks available",
            actual="Own metadata and chunks available" if b_metadata_owned.status_code == 200 and b_semantic_owned["matches"] and all(item["document_id"] == "doc-owner-b" for item in b_semantic_owned["matches"]) else "Unexpected response or missing own document",
        ))

        b_keyword_owned = chroma.keyword_search(OWNER_B_SECRET, None, 10, owner_id=owner_b_id)
        rows.append(_record(
            case="Owner B BM25 access to own document",
            user="Owner B",
            scope="all authorized documents; exact Owner B-only marker",
            status_code="N/A (service-level; no standalone BM25 HTTP route)",
            matches=b_keyword_owned["matches"],
            expected="Owner B chunks available",
            actual="Own chunks available" if b_keyword_owned["matches"] and all(item["document_id"] == "doc-owner-b" for item in b_keyword_owned["matches"]) else "Unexpected result",
        ))

    vector_count_after = collection.count()
    passing_results = {
        "semantic retrieval": "Owner B content absent",
        "BM25 keyword retrieval": "Empty authorized result",
        "hybrid fusion and reranking": "Owner B absent at fusion/reranking",
        "adjacent chunk expansion": "No adjacent private chunk returned",
        "authenticated semantic search API": "Owner B absent",
        "selected-document mode (unauthorized document)": "Access denied",
        "selected-document mode (authorized document)": "Only Owner A source returned",
        "all-authorized-documents context, prompt, and SSE": "Owner B source/content absent from context, captured prompt, and SSE",
        "direct document metadata access": "Access denied",
        "unauthorized document deletion": "Deletion denied; Owner B record and vectors remain",
        "Owner B access to own document": "Own metadata and chunks available",
        "Owner B BM25 access to own document": "Own chunks available",
    }
    failures = [
        row for row in rows
        if row["actual_result"] != passing_results[row["case"]]
    ]
    return {
        "audit": "Day 4.1 ownership isolation",
        "disposable_data_only": True,
        "live_gemini_calls": 0,
        "owner_a": "Owner A (disposable test account)",
        "owner_b": "Owner B (disposable test account)",
        "production_chroma_accessed": False,
        "temporary_chroma_vector_count_before": vector_count_before,
        "temporary_chroma_vector_count_after": vector_count_after,
        "all_checks_passed": not failures and vector_count_before == vector_count_after,
        "checks": rows,
        "failed_cases": [row["case"] for row in failures],
    }


def main() -> None:
    output = Path(__file__).resolve().parent / "reports" / "day4_1_ownership_audit_results.json"
    with tempfile.TemporaryDirectory(prefix="docusense-day4-1-") as temp_dir:
        try:
            result = run_audit(Path(temp_dir))
        finally:
            client = ChromaService._client
            if client is not None:
                client.close()
            ChromaService._client = None
            ChromaService._collection = None
            gc.collect()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    print(json.dumps({
        "output": str(output),
        "checks": len(result["checks"]),
        "all_checks_passed": result["all_checks_passed"],
        "temporary_chroma_vectors_before": result["temporary_chroma_vector_count_before"],
        "temporary_chroma_vectors_after": result["temporary_chroma_vector_count_after"],
    }, indent=2))
    if not result["all_checks_passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
