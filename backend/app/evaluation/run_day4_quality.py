"""Day 4 isolated retrieval, live Gemini, citation, and performance validation."""

from __future__ import annotations

import argparse
import json
import statistics
import tempfile
import time
from pathlib import Path
from typing import Any

import pymupdf
from docx import Document as DocxDocument
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app.api.dependencies import get_auth_store, get_current_user
from app.api.routes.auth import router as auth_router
from app.api.routes.chat import get_rag_service, router as chat_router
from app.api.routes.documents import router as documents_router
from app.api.routes.vectors import router as vectors_router
from app.core.config import Settings, get_settings
from app.services.auth_store import AuthStore
from app.services.chroma_service import ChromaService
from app.services.document_extractor import DocumentExtractor
from app.services.document_service import DocumentService
from app.services.embedding_service import EmbeddingService
from app.services.rag_service import RAGService
from app.services.retrieval_service import RetrievalService


def percentile(values: list[float], percentile_value: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, round((percentile_value / 100.0) * (len(ordered) - 1))))
    return ordered[index]


def create_disposable_corpus(root: Path) -> tuple[dict[str, str], Settings, str, str]:
    ChromaService._client = None
    ChromaService._collection = None
    upload_dir = root / "uploads"
    chroma_dir = root / "chroma"
    upload_dir.mkdir(parents=True, exist_ok=True)
    chroma_dir.mkdir(parents=True, exist_ok=True)
    settings = Settings(
        _env_file=None,
        UPLOAD_DIR=str(upload_dir),
        CHROMA_PERSIST_DIR=str(chroma_dir),
        GEMINI_API_KEY=Settings(_env_file=None).GEMINI_API_KEY,
    )

    # Preserve the configured provider key without storing it in reports.
    current = Settings()
    settings.GEMINI_API_KEY = current.GEMINI_API_KEY
    settings.GEMINI_MODEL = current.GEMINI_MODEL

    auth = AuthStore(str(upload_dir))
    try:
        owner_a = auth.register("day4-a@example.invalid", "disposable-password", "Day4A")
        owner_a_id = owner_a["user_id"]
    except HTTPException:
        owner_a_id = auth.login("day4-a@example.invalid", "disposable-password")["user"]["id"]
    try:
        owner_b = auth.register("day4-b@example.invalid", "disposable-password", "Day4B")
        owner_b_id = owner_b["user_id"]
    except HTTPException:
        owner_b_id = auth.login("day4-b@example.invalid", "disposable-password")["user"]["id"]

    service = DocumentService(str(upload_dir))
    pdf_path = upload_dir / "files" / "Report A.pdf"
    docx_path = upload_dir / "files" / "Report B.docx"
    pdf_path.parent.mkdir(parents=True, exist_ok=True)

    pdf = pymupdf.open()
    page = pdf.new_page(width=612, height=792)
    page.insert_text(
        (72, 72),
        "Report A: The framework reports 92.5 percent accuracy. "
        "Table result: soil type is 32.5 percent. "
        "Spatial clustering identifies patterns associated with subsidy fraud.",
    )
    pdf.save(pdf_path)
    pdf.close()

    docx = DocxDocument()
    docx.add_paragraph(
        "Report B: The framework reports 88.0 percent accuracy. "
        "Spatial clustering is used to identify patterns associated with subsidy fraud."
    )
    docx.save(docx_path)

    metadata_dir = upload_dir / "metadata"
    metadata_dir.mkdir(parents=True, exist_ok=True)
    doc_ids: dict[str, str] = {}
    files = [
        ("Report A.pdf", pdf_path, "PDF", owner_a_id),
        ("Report B.docx", docx_path, "DOCX", owner_a_id),
    ]
    for filename, path, file_type, owner_id in files:
        document_id = "doc-a" if filename.startswith("Report A") else "doc-b"
        doc_ids[filename] = document_id
        metadata = {
            "id": document_id,
            "name": filename,
            "file_type": file_type,
            "size": path.stat().st_size,
            "uploaded_at": "2026-12-05T00:00:00+00:00",
            "stored_name": path.name,
            "owner_id": owner_id,
            "processing_status": "uploaded",
            "content_hash": "disposable",
        }
        (metadata_dir / f"{document_id}.json").write_text(json.dumps(metadata), encoding="utf-8")

    # Owner-B isolation fixture: present in metadata but absent from owner-A indexing/retrieval.
    private_path = upload_dir / "files" / "Private Report.txt"
    private_path.write_text("Private Report: User B only accuracy is 73.3 percent.", encoding="utf-8")
    private_id = "doc-b-private"
    (metadata_dir / f"{private_id}.json").write_text(json.dumps({
        "id": private_id,
        "name": "Private Report.txt",
        "file_type": "TXT",
        "size": private_path.stat().st_size,
        "uploaded_at": "2026-12-05T00:00:00+00:00",
        "stored_name": private_path.name,
        "owner_id": owner_b_id,
        "processing_status": "uploaded",
        "content_hash": "disposable-private",
    }), encoding="utf-8")

    extractor = DocumentExtractor(str(upload_dir))
    chunker = __import__("app.services.chunking_service", fromlist=["ChunkingService"]).ChunkingService(str(upload_dir))
    embeddings = EmbeddingService(str(upload_dir))
    chroma = ChromaService(str(upload_dir), str(chroma_dir))

    for filename, path, file_type, owner_id in files:
        document_id = doc_ids[filename]
        metadata = json.loads((metadata_dir / f"{document_id}.json").read_text())
        extracted = extractor.extract(document_id, metadata, path)
        chunker.chunk(document_id, 800, 120)
        embeddings.embed_document(document_id)
        chroma.index_document(document_id)

    private_metadata = json.loads((metadata_dir / f"{private_id}.json").read_text())
    extracted = extractor.extract(private_id, private_metadata, private_path)
    chunker.chunk(private_id, 800, 120)
    embeddings.embed_document(private_id)
    chroma.index_document(private_id)

    return doc_ids, settings, owner_a_id, owner_b_id


def run_isolated_retrieval(root: Path) -> dict[str, Any]:
    doc_ids, settings, owner_a_id, owner_b_id = create_disposable_corpus(root)
    dataset_path = Path(__file__).with_name("day4_multi_document_dataset.json")
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    embeddings = EmbeddingService(settings.UPLOAD_DIR)
    chroma = ChromaService(settings.UPLOAD_DIR, settings.CHROMA_PERSIST_DIR)
    retrieval = RetrievalService(chroma)
    rows = []
    latencies = {"semantic": [], "keyword": [], "hybrid": []}
    for case in dataset["cases"]:
        query = case["question"]
        vector = embeddings.generate_individual(
            {"chunk_id": "day4-query", "chunk_index": 0, "text": query},
            "day4-query",
        )["vector"]
        started = time.perf_counter()
        semantic = chroma.search(vector, query, None, 5, owner_id=owner_a_id)
        latencies["semantic"].append((time.perf_counter() - started) * 1000)
        started = time.perf_counter()
        keyword = chroma.keyword_search(query, None, 5, owner_id=owner_a_id)
        latencies["keyword"].append((time.perf_counter() - started) * 1000)
        started = time.perf_counter()
        hybrid = retrieval.search(
            vector,
            query,
            None,
            5,
            diversify_documents=case["category"] in {"cross_document", "comparison", "conflicting_values", "common_findings"},
            owner_id=owner_a_id,
        )
        latencies["hybrid"].append((time.perf_counter() - started) * 1000)

        actual_filenames = list(dict.fromkeys(match["filename"] for match in hybrid["matches"]))
        actual_chunk_ids = [match["chunk_id"] for match in hybrid["matches"]]
        expected_filenames = case["expected_filenames"]
        evidence_retrieved = (
            not expected_filenames
            or all(filename in actual_filenames for filename in expected_filenames)
        )
        rows.append({
            "case_id": case["case_id"],
            "category": case["category"],
            "query": query,
            "expected_filenames": expected_filenames,
            "actual_filenames": actual_filenames,
            "actual_chunk_ids": actual_chunk_ids,
            "ranking_positions": {
                filename: next(
                    (index + 1 for index, match in enumerate(hybrid["matches"]) if match["filename"] == filename),
                    None,
                )
                for filename in expected_filenames
            },
            "evidence_retrieved": evidence_retrieved,
            "semantic_result_count": semantic["result_count"],
            "keyword_result_count": keyword["result_count"],
            "hybrid_result_count": hybrid["result_count"],
        })

    answerable = [row for row in rows if row["expected_filenames"]]
    retrieval_successes = sum(1 for row in answerable if row["evidence_retrieved"])
    mrr_values = []
    for row in answerable:
        positions = [position for position in row["ranking_positions"].values() if position is not None]
        mrr_values.append(1.0 / min(positions) if positions else 0.0)

    performance = {}
    for stage, values in latencies.items():
        performance[stage] = {
            "median_ms": statistics.median(values),
            "p95_ms": percentile(values, 95.0),
        }

    return {
        "dataset": "day4_multi_document_dataset.json",
        "synthetic": True,
        "denominators": {
            "answerable_cases": len(answerable),
            "insufficient_or_unanswerable_cases": len(rows) - len(answerable),
        },
        "retrieval_success_count": retrieval_successes,
        "retrieval_success_rate": retrieval_successes / len(answerable) if answerable else None,
        "mrr": statistics.mean(mrr_values) if mrr_values else None,
        "rows": rows,
        "performance_ms": performance,
    }


def run_live_gemini(root: Path) -> dict[str, Any]:
    doc_ids, settings, owner_a_id, owner_b_id = create_disposable_corpus(root)
    rag = RAGService(settings, ChromaService(settings.UPLOAD_DIR, settings.CHROMA_PERSIST_DIR), EmbeddingService(settings.UPLOAD_DIR))
    application = FastAPI()
    application.include_router(auth_router, prefix="/api")
    application.include_router(chat_router, prefix="/api")
    application.include_router(documents_router, prefix="/api")
    application.include_router(vectors_router, prefix="/api")
    auth = AuthStore(settings.UPLOAD_DIR)
    application.dependency_overrides[get_auth_store] = lambda: auth
    application.dependency_overrides[get_rag_service] = lambda: rag
    application.dependency_overrides[get_settings] = lambda: settings
    owner_a = auth.login("day4-a@example.invalid", "disposable-password")
    owner_b = auth.login("day4-b@example.invalid", "disposable-password")

    dataset = json.loads(Path(__file__).with_name("day4_multi_document_dataset.json").read_text(encoding="utf-8"))
    live_cases = []
    provider_status = "BLOCKED"
    if not settings.GEMINI_API_KEY.strip():
        provider_status = "BLOCKED"
    else:
        provider_status = "EXECUTED"

    if provider_status == "EXECUTED":
        with TestClient(application) as client:
            owner_a_headers = {"Authorization": f"Bearer {owner_a['access_token']}"}
            owner_b_headers = {"Authorization": f"Bearer {owner_b['access_token']}"}
            for case in dataset["cases"]:
                started = time.perf_counter()
                response = client.post(
                    "/api/chat/stream",
                    headers=owner_a_headers,
                    json={"question": case["question"], "top_k": 5},
                )
                elapsed = (time.perf_counter() - started) * 1000
                done_payload = None
                for block in response.text.strip().split("\n\n"):
                    if block.startswith("event: done"):
                        data = block.split("data:", 1)[1].strip()
                        done_payload = json.loads(data)
                    elif block.startswith("event: error"):
                        data = block.split("data:", 1)[1].strip()
                        done_payload = {"error": json.loads(data)}
                live_cases.append({
                    "case_id": case["case_id"],
                    "category": case["category"],
                    "http_status": response.status_code,
                    "elapsed_ms": elapsed,
                    "done": bool(done_payload and "answer" in done_payload),
                    "answer_length": len(done_payload.get("answer", "")) if done_payload and "answer" in done_payload else None,
                    "citation_status": (
                        done_payload.get("citation_verification", {}).get("status")
                        if done_payload and "citation_verification" in done_payload else None
                    ),
                    "retrieved_chunk_count": (
                        done_payload.get("retrieved_chunk_count")
                        if done_payload and "retrieved_chunk_count" in done_payload else None
                    ),
                    "has_error": bool(done_payload and "error" in done_payload),
                })

            private_search = client.post(
                "/api/vectors/search",
                headers=owner_a_headers,
                json={"query": "Private Report 73.3 percent", "top_k": 5},
            )
            private_matches = private_search.json().get("matches", []) if private_search.status_code == 200 else []
            private_search_blocked = (
                private_search.status_code == 200
                and all(str(match.get("filename", "")) != "Private Report.txt" for match in private_matches)
            )
            private_search_filenames = list(dict.fromkeys(
                str(match.get("filename", "")) for match in private_matches
            ))

            owner_b_private = client.get("/api/documents/doc-b-private", headers=owner_b_headers)
            owner_a_private = client.get("/api/documents/doc-b-private", headers=owner_a_headers)
    else:
        private_search_blocked = None
        owner_b_private = None
        owner_a_private = None

    return {
        "provider_status": provider_status,
        "live_calls": len(live_cases),
        "live_cases": live_cases,
        "owner_isolation": {
            "owner_a_cannot_retrieve_owner_b_chunks": private_search_blocked,
            "owner_b_can_read_own_private_document": getattr(owner_b_private, "status_code", None) == 200,
            "owner_a_cannot_read_owner_b_document_metadata": getattr(owner_a_private, "status_code", None) == 404,
            "private_search_status": getattr(private_search, "status_code", None),
            "private_search_result_count": private_search.json().get("result_count") if getattr(private_search, "status_code", None) == 200 else None,
            "private_search_filenames": private_search_filenames,
            "owner_b_private_status": getattr(owner_b_private, "status_code", None),
            "owner_a_private_status": getattr(owner_a_private, "status_code", None),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true")
    parser.add_argument(
        "--output",
        default=str(Path(__file__).resolve().parent / "reports" / "day4_quality_report.json"),
    )
    args = parser.parse_args()

    with tempfile.TemporaryDirectory(prefix="docusense-day4-", ignore_cleanup_errors=True) as temp_dir:
        root = Path(temp_dir)
        report: dict[str, Any] = {
            "phase": "Day 4",
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "retrieval": run_isolated_retrieval(root),
            "live_gemini": run_live_gemini(root) if args.live else {"provider_status": "NOT_REQUESTED", "live_calls": 0, "live_cases": []},
        }

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "output": str(output),
        "retrieval_success_count": report["retrieval"]["retrieval_success_count"],
        "answerable_cases": report["retrieval"]["denominators"]["answerable_cases"],
        "live_gemini_status": report["live_gemini"]["provider_status"],
    }, indent=2))


if __name__ == "__main__":
    main()
