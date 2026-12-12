"""Persistent ChromaDB indexing and semantic search using existing embeddings."""

import json
import logging
import math
import re
import threading
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from fastapi import HTTPException, status


COLLECTION_NAME = "docusense_documents"
VECTOR_DIMENSIONS = 384
TOKEN_PATTERN = re.compile(r"[^\W_]+(?:['’][^\W_]+)?", re.UNICODE)
STOP_WORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from",
    "in", "is", "it", "of", "on", "or", "that", "the", "this", "to",
    "was", "were", "what", "when", "where", "which", "who", "with",
}

logger = logging.getLogger(__name__)


class ChromaService:
    _client = None
    _collection = None
    _lock = threading.Lock()
    MAX_ADJACENT_SEEDS = 40

    def __init__(self, upload_dir: str, chroma_dir: str) -> None:
        self.upload_dir = Path(upload_dir)
        self.chroma_dir = Path(chroma_dir)
        self.metadata_dir = self.upload_dir / "metadata"
        self.chunk_dir = self.upload_dir / "chunks"
        self.embedding_dir = self.upload_dir / "embeddings"
        self.index_dir = self.upload_dir / "vector_index"
        self.index_dir.mkdir(parents=True, exist_ok=True)
        self.chroma_dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def get_client_and_collection(
        cls,
        chroma_dir: str,
        *,
        create_if_missing: bool = True,
    ):
        if cls._client is not None and cls._collection is not None:
            return cls._client, cls._collection
        with cls._lock:
            if cls._client is not None and cls._collection is not None:
                return cls._client, cls._collection
            try:
                import chromadb
                from chromadb.config import Settings
                cls._client = chromadb.PersistentClient(
                    path=str(chroma_dir),
                    settings=Settings(anonymized_telemetry=False),
                )
                if create_if_missing:
                    cls._collection = cls._client.get_or_create_collection(
                        name=COLLECTION_NAME,
                        configuration={"hnsw": {"space": "cosine"}},
                        embedding_function=None,
                    )
                else:
                    cls._collection = cls._client.get_collection(
                        name=COLLECTION_NAME,
                        embedding_function=None,
                    )
            except Exception as exc:
                cls._client = None
                cls._collection = None
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail="ChromaDB could not be initialized.",
                ) from exc
        return cls._client, cls._collection

    def get_metadata(self, document_id: str, owner_id: str | None = None) -> dict[str, Any]:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", document_id or ""):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
        path = self.metadata_dir / f"{document_id}.json"
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
        except (json.JSONDecodeError, OSError):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
        if not isinstance(value, dict):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
        if owner_id is not None and value.get("owner_id") != owner_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
        return value

    def get_embeddings(self, document_id: str) -> dict[str, Any]:
        self.get_metadata(document_id)
        path = self.embedding_dir / f"{document_id}.json"
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Document embeddings have not been generated yet.")
        except (json.JSONDecodeError, OSError):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Embedding data is unavailable.")
        if not isinstance(value, dict):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Embedding data is unavailable.")
        embeddings = value.get("embeddings")
        if not isinstance(embeddings, list) or not embeddings:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No embeddings are available for vector indexing.")
        return value

    def get_chunks(self, document_id: str) -> dict[str, Any]:
        path = self.chunk_dir / f"{document_id}.json"
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Document chunks have not been generated yet.")
        except (json.JSONDecodeError, OSError):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Chunk data is unavailable.")
        if not isinstance(value, dict) or not isinstance(value.get("chunks"), list):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Chunk data is unavailable.")
        return value

    def index_document(self, document_id: str, batch_size: int = 32) -> dict[str, Any]:
        document_metadata = self.get_metadata(document_id)
        embedding_result = self.get_embeddings(document_id)
        chunk_result = self.get_chunks(document_id)
        if batch_size < 1:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Batch size must be at least 1.")

        chunks_by_id = {str(chunk["chunk_id"]): chunk for chunk in chunk_result["chunks"]}
        ids = []
        texts = []
        vectors = []
        metadatas = []

        for embedding in embedding_result["embeddings"]:
            chunk_id = str(embedding["chunk_id"])
            chunk = chunks_by_id.get(chunk_id)
            if chunk is None:
                continue
            vector = np.asarray(embedding["vector"], dtype=np.float32)
            if vector.shape != (VECTOR_DIMENSIONS,):
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"Embedding chunk {chunk_id} must have 384 dimensions.")
            if not np.isfinite(vector).all():
                raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=f"Embedding chunk {chunk_id} contains invalid values.")
            norm = float(np.linalg.norm(vector))
            if norm > 0:
                vector = vector / norm

            source_pages = list(chunk.get("source_pages") or embedding.get("source_pages") or [])
            page_start = min(source_pages) if source_pages else 0
            page_end = max(source_pages) if source_pages else 0
            ids.append(chunk_id)
            texts.append(str(chunk["text"]).strip())
            vectors.append(vector.tolist())
            metadatas.append({
                "document_id": str(document_id),
                "owner_id": str(document_metadata["owner_id"]) if document_metadata.get("owner_id") else "",
                "chunk_id": chunk_id,
                "chunk_index": int(chunk["chunk_index"]),
                "filename": str(document_metadata["name"]),
                "file_type": str(document_metadata["file_type"]),
                "page_start": int(page_start),
                "page_end": int(page_end),
                "page_refs": json.dumps(source_pages),
                "section_title": str(chunk.get("section_title") or ""),
                "embedding_model": str(embedding.get("model_name", "sentence-transformers/all-MiniLM-L6-v2")),
                "embedding_dimension": int(VECTOR_DIMENSIONS),
                "embedding_version": str(embedding.get("model_revision", "sentence-transformers/all-MiniLM-L6-v2")),
            })

        if not ids:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="No valid chunk and embedding pairs are available for indexing.")

        collection = None
        existing_ids: set[str] = set()
        try:
            _, collection = self.get_client_and_collection(str(self.chroma_dir))
            existing_ids = set(
                collection.get(
                    where={"document_id": str(document_id)},
                    include=[],
                ).get("ids") or []
            )
            for start in range(0, len(ids), batch_size):
                end = start + batch_size
                collection.upsert(
                    ids=ids[start:end],
                    embeddings=vectors[start:end],
                    documents=texts[start:end],
                    metadatas=metadatas[start:end],
                )
            stale_ids = existing_ids.difference(ids)
            if stale_ids:
                collection.delete(ids=sorted(stale_ids))
        except HTTPException:
            raise
        except Exception as exc:
            if collection is not None:
                inserted_ids = set(ids).difference(existing_ids)
                if inserted_ids:
                    try:
                        collection.delete(ids=sorted(inserted_ids))
                    except Exception:
                        logger.exception("Could not roll back partially indexed new document chunks.")
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="ChromaDB vector indexing failed.") from exc

        indexed_at = datetime.now(timezone.utc).isoformat()
        response = {
            "document_id": document_id,
            "filename": document_metadata["name"],
            "index_status": "indexed",
            "indexed_chunk_count": len(ids),
            "collection_name": COLLECTION_NAME,
            "distance_metric": "cosine",
            "vector_dimensions": VECTOR_DIMENSIONS,
            "embedding_model": embedding_result.get("model_name", "sentence-transformers/all-MiniLM-L6-v2"),
            "batch_size": batch_size,
            "error_message": None,
            "indexed_at": indexed_at,
        }
        self._save_index_status(document_id, response)
        return response

    def get_index_status(self, document_id: str) -> dict[str, Any]:
        document_metadata = self.get_metadata(document_id)
        saved = self._load_index_status(document_id)
        if not saved:
            return {
                "document_id": document_id,
                "filename": document_metadata["name"],
                "index_status": "not_indexed",
                "indexed_chunk_count": 0,
                "collection_name": COLLECTION_NAME,
                "distance_metric": "cosine",
                "vector_dimensions": VECTOR_DIMENSIONS,
                "embedding_model": "sentence-transformers/all-MiniLM-L6-v2",
                "batch_size": 32,
                "error_message": None,
                "indexed_at": None,
            }
        return saved

    def delete_index(self, document_id: str) -> None:
        self.get_metadata(document_id)
        try:
            _, collection = self.get_client_and_collection(str(self.chroma_dir))
            collection.delete(where={"document_id": str(document_id)})
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="ChromaDB vector deletion failed.") from exc
        (self.index_dir / f"{document_id}.json").unlink(missing_ok=True)

    def collection_stats(self, owner_id: str | None = None) -> dict[str, Any]:
        try:
            _, collection = self.get_client_and_collection(str(self.chroma_dir))
            data = collection.get(
                where={"owner_id": str(owner_id)} if owner_id else None,
                include=["metadatas"],
            )
            count = len(data.get("ids") or [])
            document_ids = {
                str(metadata["document_id"])
                for metadata in (data.get("metadatas") or [])
                if isinstance(metadata, dict) and metadata.get("document_id")
            }
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Could not read ChromaDB collection statistics.") from exc
        return {
            "collection_name": COLLECTION_NAME,
            "distance_metric": "cosine",
            "vector_count": count,
            "indexed_document_count": len(document_ids),
        }

    def check_collection(self) -> None:
        try:
            _, collection = self.get_client_and_collection(
                str(self.chroma_dir),
                create_if_missing=False,
            )
            collection.count()
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="ChromaDB readiness check failed.",
            ) from exc

    def document_vector_ids(self, document_id: str) -> list[str]:
        self.get_metadata(document_id)
        try:
            _, collection = self.get_client_and_collection(str(self.chroma_dir))
            result = collection.get(
                where={"document_id": str(document_id)},
                include=[],
            )
            return [str(chunk_id) for chunk_id in result.get("ids") or []]
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="Could not read the document's current vector index.",
            ) from exc

    def search(self, query_vector: list[float], query: str, document_id: str | None, top_k: int, owner_id: str | None = None) -> dict[str, Any]:
        if not str(query).strip():
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Search query cannot be empty.")
        if top_k < 1:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="top-k must be at least 1.")
        vector = np.asarray(query_vector, dtype=np.float32)
        if vector.shape != (VECTOR_DIMENSIONS,) or not np.isfinite(vector).all():
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Query embedding is invalid.")
        vector = vector / max(float(np.linalg.norm(vector)), 1e-12)

        try:
            _, collection = self.get_client_and_collection(str(self.chroma_dir))
            if collection.count() == 0:
                return {"query": query, "document_id": document_id, "top_k": top_k, "result_count": 0, "matches": []}
            where_conditions = []
            if owner_id:
                where_conditions.append({"owner_id": str(owner_id)})
            if document_id:
                where_conditions.append({"document_id": str(document_id)})
            if len(where_conditions) == 1:
                where = where_conditions[0]
            elif where_conditions:
                where = {"$and": where_conditions}
            else:
                where = None
            result = collection.query(
                query_embeddings=[vector.tolist()],
                n_results=min(top_k, collection.count()),
                where=where,
                include=["documents", "metadatas", "distances"],
            )
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="ChromaDB semantic search failed.") from exc

        matches = []
        ids = (result.get("ids") or [[]])[0]
        documents = (result.get("documents") or [[]])[0]
        metadatas = (result.get("metadatas") or [[]])[0]
        distances = (result.get("distances") or [[]])[0]
        for chunk_id, text, metadata, distance in zip(ids, documents, metadatas, distances):
            cosine_distance = float(distance)
            if metadata is None:
                metadata = {}
            try:
                source_pages = json.loads(str(metadata.get("page_refs", "[]")))
                if not isinstance(source_pages, list):
                    source_pages = []
                source_pages = [int(page) for page in source_pages]
            except (json.JSONDecodeError, TypeError, ValueError):
                page_start = int(metadata.get("page_start", 0) or 0)
                page_end = int(metadata.get("page_end", 0) or 0)
                source_pages = list(range(page_start, page_end + 1)) if page_start > 0 and page_end >= page_start else []
            matches.append({
                "chunk_id": str(chunk_id),
                "document_id": str(metadata.get("document_id", "")),
                "filename": str(metadata.get("filename", "")),
                "file_type": str(metadata.get("file_type", "")),
                "chunk_index": int(metadata.get("chunk_index", 0)),
                "chunk_text": str(text or ""),
                "source_pages": source_pages,
                "section_title": str(metadata.get("section_title", "")),
                "cosine_distance": cosine_distance,
                "similarity": float(max(0.0, min(1.0, 1.0 - cosine_distance))),
            })

        return {"query": query, "document_id": document_id, "top_k": top_k, "result_count": len(matches), "matches": matches}

    def keyword_search(self, query: str, document_id: str | None, top_k: int, owner_id: str | None = None) -> dict[str, Any]:
        if not str(query).strip():
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Search query cannot be empty.")
        if top_k < 1:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="top-k must be at least 1.")

        query_tokens = [
            token for token in TOKEN_PATTERN.findall(query.casefold())
            if token not in STOP_WORDS
        ]
        if not query_tokens:
            return {"query": query, "document_id": document_id, "top_k": top_k, "result_count": 0, "matches": []}

        try:
            _, collection = self.get_client_and_collection(str(self.chroma_dir))
            where_conditions = []
            if owner_id:
                where_conditions.append({"owner_id": str(owner_id)})
            if document_id:
                where_conditions.append({"document_id": str(document_id)})
            if len(where_conditions) == 1:
                where = where_conditions[0]
            elif where_conditions:
                where = {"$and": where_conditions}
            else:
                where = None
            result = collection.get(
                where=where,
                include=["documents", "metadatas"],
            )
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="ChromaDB keyword search failed.") from exc

        ids = result.get("ids") or []
        documents = result.get("documents") or []
        metadatas = result.get("metadatas") or []
        tokenized = [
            [token for token in TOKEN_PATTERN.findall(str(text or "").casefold())]
            for text in documents
        ]
        document_count = len(tokenized)
        if not document_count:
            return {"query": query, "document_id": document_id, "top_k": top_k, "result_count": 0, "matches": []}

        document_frequency = Counter(
            token for token in set(query_tokens)
            for document_tokens in tokenized
            if token in document_tokens
        )
        average_length = sum(map(len, tokenized)) / document_count or 1.0
        query_counts = Counter(query_tokens)
        phrase = " ".join(query_tokens)
        scored = []

        for index, (chunk_id, text, tokens) in enumerate(zip(ids, documents, tokenized)):
            frequencies = Counter(tokens)
            length = len(tokens)
            score = 0.0
            for token, query_frequency in query_counts.items():
                term_frequency = frequencies[token]
                if not term_frequency:
                    continue
                inverse_frequency = math.log(
                    1.0 + (document_count - document_frequency[token] + 0.5)
                    / (document_frequency[token] + 0.5)
                )
                denominator = term_frequency + 1.5 * (1.0 - 0.75 + 0.75 * length / average_length)
                score += (
                    inverse_frequency * term_frequency * 2.5 / denominator
                ) * min(query_frequency, 2)

            metadata = metadatas[index] if index < len(metadatas) and metadatas[index] else {}
            section_title = str(metadata.get("section_title", ""))
            normalized_text = " ".join(TOKEN_PATTERN.findall(str(text or "").casefold()))
            if phrase and phrase in normalized_text:
                score += 1.0
            if section_title and any(token in section_title.casefold() for token in query_tokens):
                score += 0.15
            if score <= 0:
                continue

            try:
                source_pages = json.loads(str(metadata.get("page_refs", "[]")))
                if not isinstance(source_pages, list):
                    source_pages = []
                source_pages = [int(page) for page in source_pages]
            except (json.JSONDecodeError, TypeError, ValueError):
                page_start = int(metadata.get("page_start", 0) or 0)
                page_end = int(metadata.get("page_end", 0) or 0)
                source_pages = list(range(page_start, page_end + 1)) if page_start > 0 and page_end >= page_start else []

            scored.append({
                "chunk_id": str(chunk_id),
                "document_id": str(metadata.get("document_id", "")),
                "filename": str(metadata.get("filename", "")),
                "file_type": str(metadata.get("file_type", "")),
                "chunk_index": int(metadata.get("chunk_index", 0)),
                "chunk_text": str(text or ""),
                "source_pages": source_pages,
                "section_title": section_title,
                "cosine_distance": None,
                "similarity": None,
                "keyword_score": float(score),
            })

        scored.sort(key=lambda match: match["keyword_score"], reverse=True)
        matches = scored[:top_k]
        return {"query": query, "document_id": document_id, "top_k": top_k, "result_count": len(matches), "matches": matches}

    def adjacent_chunks(self, matches: list[dict[str, Any]], owner_id: str | None = None) -> list[dict[str, Any]]:
        seeds_by_document: dict[str, dict[int, list[dict[str, Any]]]] = {}
        neighbor_indexes: dict[str, set[int]] = {}
        seen_seed_ids = set()
        for match in matches[:self.MAX_ADJACENT_SEEDS]:
            chunk_id = str(match.get("chunk_id", ""))
            if not chunk_id or chunk_id in seen_seed_ids:
                continue
            seen_seed_ids.add(chunk_id)
            document_id = str(match.get("document_id", ""))
            if not document_id or match.get("chunk_index") is None:
                continue
            chunk_index = int(match["chunk_index"])
            seeds_by_document.setdefault(document_id, {}).setdefault(chunk_index, []).append(match)
            neighbor_indexes.setdefault(document_id, set()).update(
                index for index in (chunk_index - 1, chunk_index + 1)
                if index >= 0
            )
        if not neighbor_indexes:
            return []

        adjacent_matches = []
        try:
            _, collection = self.get_client_and_collection(str(self.chroma_dir))
            for document_id, indexes in neighbor_indexes.items():
                adjacent_conditions = [
                    {"document_id": document_id},
                    {"chunk_index": {"$in": sorted(indexes)}},
                ]
                if owner_id:
                    adjacent_conditions.append({"owner_id": str(owner_id)})
                result = collection.get(
                    where={
                        "$and": adjacent_conditions,
                    },
                    include=["documents", "metadatas"],
                )
                ids = result.get("ids") or []
                documents = result.get("documents") or []
                metadatas = result.get("metadatas") or []
                for chunk_id, text, metadata in zip(ids, documents, metadatas):
                    metadata = metadata or {}
                    chunk_index = int(metadata.get("chunk_index", -1))
                    text = str(text or "")
                    matching_seeds = []
                    for seed_index in (chunk_index - 1, chunk_index + 1):
                        for seed in seeds_by_document[document_id].get(seed_index, []):
                            seed_text = str(seed.get("chunk_text", ""))
                            left_text, right_text = (
                                (text, seed_text)
                                if chunk_index < seed_index
                                else (seed_text, text)
                            )
                            overlap = self._suffix_prefix_overlap(left_text, right_text)
                            if overlap >= 30:
                                matching_seeds.append((seed, overlap))
                    if not matching_seeds:
                        continue

                    seed, overlap = max(
                        matching_seeds,
                        key=lambda item: float(item[0].get("hybrid_score", 0.0)),
                    )
                    matching_seed_ids = sorted({
                        str(candidate["chunk_id"])
                        for candidate, _ in matching_seeds
                    })
                    try:
                        source_pages = json.loads(str(metadata.get("page_refs", "[]")))
                        if not isinstance(source_pages, list):
                            source_pages = []
                        source_pages = [int(page) for page in source_pages]
                    except (json.JSONDecodeError, TypeError, ValueError):
                        page_start = int(metadata.get("page_start", 0) or 0)
                        page_end = int(metadata.get("page_end", 0) or 0)
                        source_pages = (
                            list(range(page_start, page_end + 1))
                            if page_start > 0 and page_end >= page_start
                            else []
                        )
                    adjacent_matches.append({
                        "chunk_id": str(chunk_id),
                        "document_id": str(metadata.get("document_id", "")),
                        "filename": str(metadata.get("filename", "")),
                        "file_type": str(metadata.get("file_type", "")),
                        "chunk_index": chunk_index,
                        "chunk_text": text,
                        "source_pages": source_pages,
                        "section_title": str(metadata.get("section_title", "")),
                        "cosine_distance": None,
                        "similarity": None,
                        "adjacent_to_chunk_id": str(seed["chunk_id"]),
                        "adjacent_to_chunk_ids": matching_seed_ids,
                        "chunk_overlap_chars": overlap,
                    })
        except HTTPException:
            raise
        except Exception as exc:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="ChromaDB adjacent chunk lookup failed.",
            ) from exc
        return adjacent_matches

    @staticmethod
    def _suffix_prefix_overlap(left_text: str, right_text: str) -> int:
        if not left_text or not right_text:
            return 0
        prefix_lengths = [0] * len(right_text)
        prefix_length = 0
        for index in range(1, len(right_text)):
            while prefix_length and right_text[index] != right_text[prefix_length]:
                prefix_length = prefix_lengths[prefix_length - 1]
            if right_text[index] == right_text[prefix_length]:
                prefix_length += 1
                prefix_lengths[index] = prefix_length

        matched = 0
        for character in left_text:
            while matched and (
                matched == len(right_text) or right_text[matched] != character
            ):
                matched = prefix_lengths[matched - 1]
            if right_text[matched] == character:
                matched += 1
        return matched

    def _save_index_status(self, document_id: str, response: dict[str, Any]) -> None:
        try:
            (self.index_dir / f"{document_id}.json").write_text(json.dumps(response, ensure_ascii=False), encoding="utf-8")
        except OSError as exc:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Could not persist vector index status.") from exc

    def _load_index_status(self, document_id: str) -> dict[str, Any] | None:
        path = self.index_dir / f"{document_id}.json"
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else None
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return None
