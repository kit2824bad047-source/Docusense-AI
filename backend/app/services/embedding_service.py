"""Local Sentence Transformers embedding generation and persistent storage."""

import hashlib
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import numpy as np
from fastapi import HTTPException, status


MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"
MODEL_REVISION = "sentence-transformers/all-MiniLM-L6-v2"
VECTOR_DIMENSIONS = 384


class EmbeddingService:
    _model = None
    _model_lock = threading.Lock()

    def __init__(self, upload_dir: str) -> None:
        self.upload_dir = Path(upload_dir)
        self.metadata_dir = self.upload_dir / "metadata"
        self.chunk_dir = self.upload_dir / "chunks"
        self.embedding_dir = self.upload_dir / "embeddings"
        self.embedding_dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def _get_model(cls):
        if cls._model is not None:
            return cls._model
        with cls._model_lock:
            if cls._model is not None:
                return cls._model
            try:
                from sentence_transformers import SentenceTransformer
                cls._model = SentenceTransformer(MODEL_NAME)
            except Exception as exc:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="Embedding model could not be loaded locally.",
                ) from exc
        return cls._model

    def get_metadata(self, document_id: str) -> dict[str, Any]:
        path = self.metadata_dir / f"{document_id}.json"
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
        except (json.JSONDecodeError, OSError):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
        if not isinstance(value, dict):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
        return value

    def get_chunks(self, document_id: str) -> list[dict[str, Any]]:
        self.get_metadata(document_id)
        path = self.chunk_dir / f"{document_id}.json"
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Document chunks have not been generated yet.")
        except (json.JSONDecodeError, OSError):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Chunk data is unavailable.")
        chunks = value.get("chunks") if isinstance(value, dict) else None
        if not isinstance(chunks, list) or not chunks:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No generated chunks are available for embedding.")
        return chunks

    def embed_document(self, document_id: str, batch_size: int = 32) -> dict[str, Any]:
        metadata = self.get_metadata(document_id)
        chunks = self.get_chunks(document_id)
        if batch_size < 1:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Batch size must be at least 1.")

        existing = self._load_embeddings(document_id)
        created_at = (
            existing.get("created_at")
            if existing and existing.get("created_at")
            else datetime.now(timezone.utc).isoformat()
        )
        reusable_by_chunk = {}
        if existing and existing.get("model_name") == MODEL_NAME:
            for embedding in existing.get("embeddings", []):
                vector = embedding.get("vector")
                try:
                    vector_array = np.asarray(vector, dtype=np.float32)
                    is_reusable = (
                        embedding.get("normalized") is True
                        and embedding.get("vector_dimensions") == VECTOR_DIMENSIONS
                        and vector_array.shape == (VECTOR_DIMENSIONS,)
                        and np.isfinite(vector_array).all()
                        and np.isclose(float(np.linalg.norm(vector_array)), 1.0, rtol=1e-3, atol=1e-3)
                    )
                except (TypeError, ValueError):
                    is_reusable = False
                if is_reusable:
                    reusable_by_chunk[str(embedding.get("chunk_id", ""))] = embedding

        embeddings = []
        chunks_to_embed = []
        reused_chunk_count = 0
        for chunk in chunks:
            previous = reusable_by_chunk.get(str(chunk.get("chunk_id", "")))
            if previous:
                reused = dict(previous)
                reused.update({
                    "chunk_index": int(chunk["chunk_index"]),
                    "filename": metadata["name"],
                    "source_pages": list(chunk.get("source_pages") or []),
                    "character_count": int(chunk.get("character_count", len(str(chunk.get("text", ""))))),
                })
                embeddings.append(reused)
                reused_chunk_count += 1
            else:
                chunks_to_embed.append(chunk)

        failed_count = 0
        model = self._get_model() if chunks_to_embed else None
        for batch_start in range(0, len(chunks_to_embed), batch_size):
            batch = chunks_to_embed[batch_start:batch_start + batch_size]
            texts = []
            valid_chunks = []
            for chunk in batch:
                text = str(chunk.get("text", "")).strip()
                if not text:
                    failed_count += 1
                    continue
                texts.append(text)
                valid_chunks.append(chunk)

            if not texts:
                continue

            try:
                vectors = model.encode(
                    texts,
                    batch_size=batch_size,
                    convert_to_numpy=True,
                    normalize_embeddings=True,
                    show_progress_bar=False,
                )
                vectors = np.asarray(vectors, dtype=np.float32)
                if vectors.ndim != 2 or vectors.shape[1] != VECTOR_DIMENSIONS:
                    raise ValueError("Unexpected embedding dimension")

                norms = np.linalg.norm(vectors, axis=1)
                normalized = bool(np.allclose(norms, 1.0, rtol=1e-3, atol=1e-3))
                if not normalized:
                    vectors = vectors / np.clip(np.linalg.norm(vectors, axis=1, keepdims=True), 1e-12, None)

                for chunk, vector in zip(valid_chunks, vectors):
                    vector = np.asarray(vector, dtype=np.float32)
                    norm = float(np.linalg.norm(vector))
                    if not np.isclose(norm, 1.0, rtol=1e-3, atol=1e-3):
                        vector = vector / max(norm, 1e-12)
                    vector = vector.tolist()
                    digest = hashlib.sha256(
                        f"{document_id}:{chunk['chunk_id']}:{MODEL_NAME}:{chunk['text']}".encode("utf-8")
                    ).hexdigest()[:16]
                    embeddings.append({
                        "embedding_id": f"{document_id}-emb-{digest}",
                        "document_id": document_id,
                        "chunk_id": chunk["chunk_id"],
                        "chunk_index": int(chunk["chunk_index"]),
                        "model_name": MODEL_NAME,
                        "model_revision": MODEL_REVISION,
                        "vector_dimensions": VECTOR_DIMENSIONS,
                        "normalized": True,
                        "created_at": created_at,
                        "vector": vector,
                        "filename": metadata["name"],
                        "source_pages": list(chunk.get("source_pages") or []),
                        "character_count": int(chunk.get("character_count", len(str(chunk.get("text", ""))))),
                    })
            except Exception as exc:
                failed_count += len(valid_chunks)

        if failed_count and not embeddings:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Embedding inference failed for every chunk.")

        unique_by_chunk = {}
        for embedding in embeddings:
            unique_by_chunk[embedding["chunk_id"]] = embedding
        embeddings = sorted(unique_by_chunk.values(), key=lambda item: item["chunk_index"])

        response = {
            "document_id": document_id,
            "filename": metadata["name"],
            "embedding_status": "completed" if len(embeddings) == len(chunks) else "partial",
            "embedded_chunk_count": len(embeddings),
            "reused_chunk_count": reused_chunk_count,
            "vector_dimensions": VECTOR_DIMENSIONS,
            "model_name": MODEL_NAME,
            "normalized": True,
            "batch_size": batch_size,
            "processed_chunk_count": len(chunks),
            "failed_chunk_count": failed_count,
            "embeddings": embeddings,
            "error_message": f"Embedding failed for {failed_count} chunk(s)." if failed_count else None,
            "created_at": created_at,
        }
        self._save_embeddings(document_id, response)
        return response

    def generate_individual(self, chunk: dict[str, Any], document_id: str) -> dict[str, Any]:
        text = str(chunk.get("text", "")).strip()
        if not text:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Cannot embed empty text.")
        model = self._get_model()
        try:
            vector = model.encode(text, convert_to_numpy=True, normalize_embeddings=True)
            vector = np.asarray(vector, dtype=np.float32)
            if vector.shape != (VECTOR_DIMENSIONS,):
                raise ValueError("Unexpected embedding dimension")
            norm = float(np.linalg.norm(vector))
            if norm > 0:
                vector = vector / norm
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Embedding inference failed.") from exc
        digest = hashlib.sha256(f"{document_id}:{chunk['chunk_id']}:{text}".encode("utf-8")).hexdigest()[:16]
        return {
            "embedding_id": f"{document_id}-emb-{digest}",
            "document_id": document_id,
            "chunk_id": chunk["chunk_id"],
            "chunk_index": int(chunk["chunk_index"]),
            "model_name": MODEL_NAME,
            "model_revision": MODEL_REVISION,
            "vector_dimensions": VECTOR_DIMENSIONS,
            "normalized": True,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "vector": vector.tolist(),
        }

    def list_embeddings(self, document_id: str) -> dict[str, Any]:
        metadata = self.get_metadata(document_id)
        saved = self._load_embeddings(document_id)
        if not saved:
            return {
                "document_id": document_id,
                "filename": metadata["name"],
                "embedding_status": "not_embedded",
                "embedded_chunk_count": 0,
                "vector_dimensions": None,
                "model_name": None,
                "normalized": False,
                "batch_size": None,
                "processed_chunk_count": 0,
                "failed_chunk_count": 0,
                "embeddings": [],
                "error_message": None,
                "created_at": None,
            }
        return saved

    def get_status(self, document_id: str) -> dict[str, Any]:
        result = self.list_embeddings(document_id)
        return {
            "document_id": result["document_id"],
            "filename": result["filename"],
            "embedding_status": result["embedding_status"],
            "embedded_chunk_count": result["embedded_chunk_count"],
            "reused_chunk_count": result.get("reused_chunk_count", 0),
            "vector_dimensions": result["vector_dimensions"],
            "model_name": result["model_name"],
            "normalized": result["normalized"],
            "batch_size": result["batch_size"],
            "processed_chunk_count": result.get("processed_chunk_count", 0),
            "failed_chunk_count": result.get("failed_chunk_count", 0),
            "error_message": result["error_message"],
            "created_at": result["created_at"],
        }

    def get_by_chunk(self, document_id: str, chunk_id: str) -> dict[str, Any]:
        result = self.list_embeddings(document_id)
        for embedding in result["embeddings"]:
            if embedding["chunk_id"] == chunk_id:
                return embedding
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Embedding not found for that chunk.")

    def delete_embeddings(self, document_id: str) -> None:
        self.get_metadata(document_id)
        (self.embedding_dir / f"{document_id}.json").unlink(missing_ok=True)

    def _save_embeddings(self, document_id: str, response: dict[str, Any]) -> None:
        try:
            (self.embedding_dir / f"{document_id}.json").write_text(
                json.dumps(response, ensure_ascii=False), encoding="utf-8"
            )
        except OSError as exc:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Could not persist generated embeddings.") from exc

    def _load_embeddings(self, document_id: str) -> dict[str, Any] | None:
        path = self.embedding_dir / f"{document_id}.json"
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else None
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return None
