"""Explicit, preview-first document re-indexing without deleting the current index."""

import logging
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status

from app.services.chroma_service import ChromaService
from app.services.chunking_service import ChunkingService
from app.services.embedding_service import EmbeddingService


logger = logging.getLogger(__name__)


class ReindexService:
    def __init__(
        self,
        upload_dir: str,
        chroma: ChromaService,
        embeddings: EmbeddingService,
    ) -> None:
        self.chunker = ChunkingService(upload_dir)
        self.chroma = chroma
        self.embeddings = embeddings

    def preview(self, document_id: str, chunk_size: int, chunk_overlap: int) -> dict[str, Any]:
        metadata = self.chroma.get_metadata(document_id)
        extraction = self.chunker.get_extraction(document_id)
        configuration = self.chunker.validate_configuration(chunk_size, chunk_overlap)
        chunks = self.chunker._build_chunks(
            extraction,
            extraction.get("pages") or [],
            str(metadata["file_type"]).upper(),
            metadata,
            document_id,
            configuration,
        )
        current_vector_ids = self.chroma.document_vector_ids(document_id)
        return {
            "document_id": document_id,
            "filename": metadata["name"],
            "dry_run": True,
            "current_vector_count": len(current_vector_ids),
            "proposed_chunk_count": len(chunks),
            "indexed_chunk_count": None,
            "reused_embedding_count": None,
            "message": "Preview only; no chunks, embeddings, or vectors were changed. Set confirm=true to apply.",
        }

    def reindex(
        self,
        document_id: str,
        chunk_size: int,
        chunk_overlap: int,
        confirm: bool,
    ) -> dict[str, Any]:
        preview = self.preview(document_id, chunk_size, chunk_overlap)
        if not confirm:
            return preview

        chunk_path = self.chunker.chunk_dir / f"{document_id}.json"
        embedding_path = self.embeddings.embedding_dir / f"{document_id}.json"
        previous_chunks = self._read_snapshot(chunk_path)
        previous_embeddings = self._read_snapshot(embedding_path)
        previous_vector_ids = set(self.chroma.document_vector_ids(document_id))

        try:
            chunk_result = self.chunker.chunk(document_id, chunk_size, chunk_overlap)
            embedding_result = self.embeddings.embed_document(document_id)
            index_result = self.chroma.index_document(document_id)
        except Exception:
            try:
                current_vector_ids = set(self.chroma.document_vector_ids(document_id))
            except Exception:
                logger.exception(
                    "Could not verify vector state after re-indexing failed; retaining staged local data."
                )
                raise

            if current_vector_ids == previous_vector_ids:
                self._restore_snapshot(chunk_path, previous_chunks)
                self._restore_snapshot(embedding_path, previous_embeddings)
            else:
                logger.error(
                    "Re-indexing failed after the vector state changed; staged chunk and embedding files were retained."
                )
            raise

        return {
            "document_id": document_id,
            "filename": chunk_result["filename"],
            "dry_run": False,
            "current_vector_count": len(previous_vector_ids),
            "proposed_chunk_count": chunk_result["chunk_count"],
            "indexed_chunk_count": index_result["indexed_chunk_count"],
            "reused_embedding_count": embedding_result.get("reused_chunk_count", 0),
            "message": "Re-indexing completed after explicit confirmation.",
        }

    @staticmethod
    def _read_snapshot(path: Path) -> bytes | None:
        try:
            return path.read_bytes()
        except FileNotFoundError:
            return None
        except OSError as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Could not read the current indexing state before re-indexing.",
            ) from exc

    @staticmethod
    def _restore_snapshot(path: Path, snapshot: bytes | None) -> None:
        try:
            if snapshot is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(snapshot)
        except OSError as exc:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Re-indexing failed and the previous local indexing state could not be restored.",
            ) from exc
