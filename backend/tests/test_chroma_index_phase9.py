import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from app.services.chroma_service import ChromaService, VECTOR_DIMENSIONS


class FailingCollection:
    def __init__(self):
        self.records = {
            "old-vector": {"document_id": "doc-1", "document": "previous indexed content"}
        }
        self.upsert_calls = 0

    def get(self, where=None, include=None):
        return {
            "ids": [
                chunk_id for chunk_id, record in self.records.items()
                if not where or record["document_id"] == where["document_id"]
            ]
        }

    def upsert(self, ids, embeddings, documents, metadatas):
        self.upsert_calls += 1
        if self.upsert_calls == 2:
            raise RuntimeError("simulated storage failure")
        for chunk_id, document, metadata in zip(ids, documents, metadatas):
            self.records[chunk_id] = {
                "document_id": metadata["document_id"],
                "document": document,
            }

    def delete(self, ids=None, where=None):
        for chunk_id in ids or []:
            self.records.pop(chunk_id, None)


class ChromaIndexPhase9Tests(unittest.TestCase):
    def test_failed_replacement_rolls_back_new_vectors_and_preserves_old_index(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            upload_dir = Path(temporary_directory) / "uploads"
            for folder in ("metadata", "chunks", "embeddings"):
                (upload_dir / folder).mkdir(parents=True)

            document_id = "doc-1"
            (upload_dir / "metadata" / f"{document_id}.json").write_text(
                json.dumps({"name": "guide.pdf", "file_type": "PDF"}),
                encoding="utf-8",
            )
            chunks = [
                {"chunk_id": "new-1", "chunk_index": 0, "text": "first new chunk", "source_pages": []},
                {"chunk_id": "new-2", "chunk_index": 1, "text": "second new chunk", "source_pages": []},
            ]
            (upload_dir / "chunks" / f"{document_id}.json").write_text(
                json.dumps({"chunks": chunks}),
                encoding="utf-8",
            )
            vector = [1.0] + [0.0] * (VECTOR_DIMENSIONS - 1)
            embeddings = [{
                "chunk_id": chunk["chunk_id"],
                "vector": vector,
                "model_name": "sentence-transformers/all-MiniLM-L6-v2",
                "model_revision": "sentence-transformers/all-MiniLM-L6-v2",
            } for chunk in chunks]
            (upload_dir / "embeddings" / f"{document_id}.json").write_text(
                json.dumps({"embeddings": embeddings}),
                encoding="utf-8",
            )

            service = ChromaService(str(upload_dir), str(Path(temporary_directory) / "chroma"))
            collection = FailingCollection()
            with patch.object(
                ChromaService,
                "get_client_and_collection",
                return_value=(None, collection),
            ):
                with self.assertRaises(HTTPException) as raised:
                    service.index_document(document_id, batch_size=1)

            self.assertEqual(raised.exception.status_code, 502)
            self.assertEqual(set(collection.records), {"old-vector"})


if __name__ == "__main__":
    unittest.main()
