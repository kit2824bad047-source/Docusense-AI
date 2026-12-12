import json
import tempfile
import unittest
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.dependencies import get_auth_store
from app.api.routes.auth import router as auth_router
from app.api.routes.documents import router as documents_router
from app.core.config import Settings, get_settings
from app.services.auth_store import AuthStore
from app.services.document_extractor import DocumentExtractor
from app.services.document_service import DocumentService
from app.services.chunking_service import ChunkingService
from app.services.rag_service import RAGService
from app.services.prompt_service import SYSTEM_INSTRUCTIONS, build_user_prompt
from app.services.chroma_service import ChromaService
from app.services.embedding_service import EmbeddingService


class MultiDocumentDay3Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.root = Path(self.temp.name)
        self.auth = AuthStore(str(self.root))
        self.application = FastAPI()
        self.application.include_router(auth_router, prefix="/api")
        self.application.include_router(documents_router, prefix="/api")
        settings = Settings(
            _env_file=None,
            UPLOAD_DIR=str(self.root),
            CHROMA_PERSIST_DIR=str(self.root / "chroma"),
        )
        self.application.dependency_overrides[get_settings] = lambda: settings
        self.application.dependency_overrides[get_auth_store] = lambda: self.auth
        self.client = TestClient(self.application)
        registered = self.client.post(
            "/api/auth/register",
            json={
                "email": "day3@example.com",
                "display_name": "Day 3",
                "password": "secure-password",
            },
        )
        self.assertEqual(registered.status_code, 201)
        self.token = registered.json()["access_token"]
        self.user_id = registered.json()["user"]["id"]
        self.headers = {"Authorization": f"Bearer {self.token}"}

    def tearDown(self):
        self.client.close()
        self.temp.cleanup()

    def test_multi_upload_duplicate_and_owner_listing(self):
        response = self.client.post(
            "/api/documents/upload/multiple",
            headers=self.headers,
            files=[
                ("files", ("alpha.txt", b"Alpha report finding.", "text/plain")),
                ("files", ("beta.txt", b"Beta report finding.", "text/plain")),
            ],
        )
        self.assertEqual(response.status_code, 201)
        documents = response.json()["documents"]
        self.assertEqual(len(documents), 2)

        duplicate = self.client.post(
            "/api/documents/upload/multiple",
            headers=self.headers,
            files=[("files", ("alpha-copy.txt", b"Alpha report finding.", "text/plain"))],
        )
        self.assertEqual(duplicate.status_code, 409)

        listing = self.client.get("/api/documents", headers=self.headers)
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(len(listing.json()["documents"]), 2)
        for item in listing.json()["documents"]:
            self.assertIn("processing_status", item)

    def test_txt_extraction_chunking_and_pagefree_citation_metadata(self):
        service = DocumentService(str(self.root))
        import asyncio
        from fastapi import UploadFile
        from io import BytesIO

        upload = UploadFile(filename="two.txt", file=BytesIO(b"Finding two appears in the second report."))
        metadata = asyncio.run(service.upload(upload, owner_id=self.user_id))
        extractor = DocumentExtractor(str(self.root))
        file_path = service.get_file_path(metadata["id"], self.user_id)
        extracted = extractor.extract(metadata["id"], metadata, file_path)
        self.assertEqual(extracted["extraction_status"], "completed")
        chunker = ChunkingService(str(self.root))
        chunks = chunker.chunk(metadata["id"], 800, 120)
        self.assertEqual(chunks["chunk_count"], 1)
        self.assertEqual(chunks["chunks"][0]["source_pages"], [])

    def test_disposable_pdf_and_docx_extraction(self):
        from docx import Document
        import pymupdf

        docx_path = self.root / "sample.docx"
        document = Document()
        document.add_paragraph("Document A controlled DOCX finding.")
        document.save(docx_path)
        docx_result = DocumentExtractor(str(self.root)).extract(
            "docx-test",
            {"id": "docx-test", "name": "sample.docx", "file_type": "DOCX"},
            docx_path,
        )
        self.assertEqual(docx_result["extraction_status"], "completed")
        self.assertIn("controlled DOCX finding", docx_result["extracted_text"])

        pdf_path = self.root / "sample.pdf"
        pdf = pymupdf.open()
        page = pdf.new_page(width=300, height=300)
        page.insert_text((72, 72), "Document B controlled PDF finding.")
        pdf.save(pdf_path)
        pdf.close()
        pdf_result = DocumentExtractor(str(self.root)).extract(
            "pdf-test",
            {"id": "pdf-test", "name": "sample.pdf", "file_type": "PDF"},
            pdf_path,
        )
        self.assertEqual(pdf_result["extraction_status"], "completed")
        self.assertIn("controlled PDF finding", pdf_result["extracted_text"])
        self.assertEqual(pdf_result["page_count"], 1)
        self.assertEqual(pdf_result["pages"][0]["page"], 1)

    def test_selected_and_cross_document_source_assembly(self):
        settings = Settings(_env_file=None, UPLOAD_DIR=str(self.root), CHROMA_PERSIST_DIR=str(self.root / "chroma"))
        chroma = ChromaService(str(self.root), str(self.root / "chroma"))
        embeddings = EmbeddingService(str(self.root))
        rag = RAGService(settings, chroma, embeddings)
        matches = [
            {
                "chunk_id": "a-chunk",
                "document_id": "doc-a",
                "filename": "A.txt",
                "chunk_index": 0,
                "chunk_text": "Document A finding.",
                "source_pages": [],
            },
            {
                "chunk_id": "b-chunk",
                "document_id": "doc-b",
                "filename": "B.txt",
                "chunk_index": 0,
                "chunk_text": "Document B finding.",
                "source_pages": [2],
            },
        ]
        sources = rag._assemble_sources(matches, 12000, diversify_documents=True)
        self.assertEqual([source["document_id"] for source in sources], ["doc-a", "doc-b"])
        verification = rag.citation_verification(
            "A finding [S1]; B finding [S2].",
            sources,
        )
        self.assertEqual(verification["status"], "validated_source_mapping")
        self.assertEqual(verification["verified_citations"][1]["filename"], "B.txt")

    def test_conflict_prompt_requires_both_sources_and_no_resolution(self):
        prompt = build_user_prompt(
            "Compare the accuracy values.",
            [{
                "source_id": "S1",
                "document_id": "doc-a",
                "filename": "A.txt",
                "chunk_id": "chunk-a",
                "page_references": [],
                "relevant_text": "Accuracy is 92.5 percent.",
                "section_title": "",
            }, {
                "source_id": "S2",
                "document_id": "doc-b",
                "filename": "B.txt",
                "chunk_id": "chunk-b",
                "page_references": [],
                "relevant_text": "Accuracy is 88.0 percent.",
                "section_title": "",
            }],
            [],
        )
        combined = (SYSTEM_INSTRUCTIONS + "\n" + prompt).lower()
        self.assertIn("conflict", combined)
        self.assertIn("do not choose a winner", combined)
        self.assertIn("A.txt", prompt)
        self.assertIn("B.txt", prompt)

    def test_selected_document_citations_cannot_cross_users(self):
        document_service = DocumentService(str(self.root))
        metadata_dir = self.root / "metadata"
        metadata_dir.mkdir(parents=True, exist_ok=True)
        (metadata_dir / "other.json").write_text(json.dumps({
            "id": "other",
            "name": "Other.txt",
            "file_type": "TXT",
            "size": 10,
            "uploaded_at": "2026-12-05T00:00:00+00:00",
            "stored_name": "other.txt",
            "owner_id": "other-user",
        }), encoding="utf-8")
        response = self.client.get(
            "/api/documents/other",
            headers=self.headers,
        )
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
