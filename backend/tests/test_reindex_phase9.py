import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from app.services.reindex_service import ReindexService


class ReindexPhase9Tests(unittest.TestCase):
    def test_preview_does_not_change_chunks_embeddings_or_vectors(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            upload_dir = Path(temporary_directory)
            chunks_dir = upload_dir / "chunks"
            embeddings_dir = upload_dir / "embeddings"
            chunks_dir.mkdir()
            embeddings_dir.mkdir()
            chunk_path = chunks_dir / "doc-1.json"
            embedding_path = embeddings_dir / "doc-1.json"
            chunk_path.write_text("existing chunks", encoding="utf-8")
            embedding_path.write_text("existing embeddings", encoding="utf-8")

            service = self.create_service(upload_dir)
            result = service.reindex("doc-1", 800, 120, confirm=False)

            self.assertTrue(result["dry_run"])
            self.assertEqual(result["current_vector_count"], 2)
            self.assertEqual(result["proposed_chunk_count"], 1)
            self.assertEqual(chunk_path.read_text(encoding="utf-8"), "existing chunks")
            self.assertEqual(embedding_path.read_text(encoding="utf-8"), "existing embeddings")
            service.embeddings.embed_document.assert_not_called()
            service.chroma.index_document.assert_not_called()

    def test_confirmed_reindex_applies_only_after_explicit_confirmation(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            service = self.create_service(Path(temporary_directory))
            service.chunker.chunk.return_value = {"filename": "sample.pdf", "chunk_count": 1}
            service.embeddings.embed_document.return_value = {"reused_chunk_count": 1}
            service.chroma.index_document.return_value = {"indexed_chunk_count": 1}

            result = service.reindex("doc-1", 800, 120, confirm=True)

            self.assertFalse(result["dry_run"])
            self.assertEqual(result["indexed_chunk_count"], 1)
            service.chunker.chunk.assert_called_once_with("doc-1", 800, 120)
            service.embeddings.embed_document.assert_called_once_with("doc-1")
            service.chroma.index_document.assert_called_once_with("doc-1")

    def create_service(self, upload_dir):
        service = ReindexService.__new__(ReindexService)
        service.chunker = Mock()
        service.chunker.chunk_dir = upload_dir / "chunks"
        service.chunker.get_metadata.return_value = {"name": "sample.pdf", "file_type": "PDF"}
        service.chunker.get_extraction.return_value = {"pages": []}
        service.chunker.validate_configuration.return_value = {"chunk_size": 800, "chunk_overlap": 120}
        service.chunker._build_chunks.return_value = [{"chunk_id": "chunk-1"}]
        service.embeddings = Mock()
        service.embeddings.embedding_dir = upload_dir / "embeddings"
        service.chroma = Mock()
        service.chroma.get_metadata.return_value = {"name": "sample.pdf", "file_type": "PDF"}
        service.chroma.document_vector_ids.return_value = ["old-1", "old-2"]
        service.chroma.index_document.return_value = {"indexed_chunk_count": 1}
        return service


if __name__ == "__main__":
    unittest.main()
