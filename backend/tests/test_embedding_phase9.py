import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app.services.embedding_service import EmbeddingService, MODEL_NAME, VECTOR_DIMENSIONS


class EmbeddingReusePhase9Tests(unittest.TestCase):
    def test_reuses_unchanged_embedding_without_loading_the_model(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            upload_dir = Path(temporary_directory)
            for folder in ("metadata", "chunks", "embeddings"):
                (upload_dir / folder).mkdir()

            document_id = "doc-1"
            chunk = {
                "chunk_id": "doc-1-chunk-1",
                "chunk_index": 0,
                "text": "Stable chunk text.",
                "character_count": 18,
                "source_pages": [4],
            }
            (upload_dir / "metadata" / f"{document_id}.json").write_text(
                json.dumps({"name": "sample.pdf"}),
                encoding="utf-8",
            )
            (upload_dir / "chunks" / f"{document_id}.json").write_text(
                json.dumps({"chunks": [chunk]}),
                encoding="utf-8",
            )
            vector = [1 / math.sqrt(VECTOR_DIMENSIONS)] * VECTOR_DIMENSIONS
            old_embedding = {
                "embedding_id": "embedding-1",
                "document_id": document_id,
                "chunk_id": chunk["chunk_id"],
                "chunk_index": 0,
                "model_name": MODEL_NAME,
                "model_revision": MODEL_NAME,
                "vector_dimensions": VECTOR_DIMENSIONS,
                "normalized": True,
                "created_at": "2026-01-01T00:00:00+00:00",
                "vector": vector,
                "filename": "old-name.pdf",
                "source_pages": [3],
                "character_count": 18,
            }
            (upload_dir / "embeddings" / f"{document_id}.json").write_text(
                json.dumps({
                    "model_name": MODEL_NAME,
                    "created_at": old_embedding["created_at"],
                    "embeddings": [old_embedding],
                }),
                encoding="utf-8",
            )

            service = EmbeddingService(str(upload_dir))
            with patch.object(EmbeddingService, "_get_model") as get_model:
                result = service.embed_document(document_id)

            get_model.assert_not_called()
            self.assertEqual(result["reused_chunk_count"], 1)
            self.assertEqual(result["embedding_status"], "completed")
            self.assertEqual(result["embeddings"][0]["vector"], vector)
            self.assertEqual(result["embeddings"][0]["source_pages"], [4])


if __name__ == "__main__":
    unittest.main()
