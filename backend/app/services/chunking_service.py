"""Deterministic text chunking with persisted metadata and PDF page references."""

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from fastapi import HTTPException, status


DEFAULT_CHUNK_SIZE = 800
DEFAULT_CHUNK_OVERLAP = 120
CHUNK_CONFIG_VERSION = "phase9-v1"
HEADING_PATTERN = re.compile(
    r"^(?:#{1,6}\s+\S+|\d+(?:\.\d+)*[.)]?\s+\S.+)$"
)


class ChunkingService:
    def __init__(self, upload_dir: str) -> None:
        self.upload_dir = Path(upload_dir)
        self.extraction_dir = self.upload_dir / "extractions"
        self.chunk_dir = self.upload_dir / "chunks"
        self.metadata_dir = self.upload_dir / "metadata"
        self.chunk_dir.mkdir(parents=True, exist_ok=True)

    def validate_configuration(self, chunk_size: int, chunk_overlap: int) -> dict[str, Any]:
        if chunk_size < 1:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Chunk size must be at least 1 character.")
        if chunk_overlap < 0:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Chunk overlap cannot be negative.")
        if chunk_overlap >= chunk_size:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Chunk overlap must be smaller than chunk size.")
        return {"chunk_size": chunk_size, "chunk_overlap": chunk_overlap, "version": CHUNK_CONFIG_VERSION}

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

    def get_extraction(self, document_id: str) -> dict[str, Any]:
        path = self.extraction_dir / f"{document_id}.json"
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Document text has not been extracted yet.")
        except (json.JSONDecodeError, OSError):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Extracted content is unavailable.")
        if not isinstance(value, dict):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Extracted content is unavailable.")
        if value.get("extraction_status") != "completed":
            message = value.get("error_message") or "Document extraction has not completed successfully."
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=message)
        if not str(value.get("extracted_text", "")).strip():
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Extracted content is empty and cannot be chunked.")
        return value

    def chunk(self, document_id: str, chunk_size: int, chunk_overlap: int) -> dict[str, Any]:
        metadata = self.get_metadata(document_id)
        extraction = self.get_extraction(document_id)
        configuration = self.validate_configuration(chunk_size, chunk_overlap)

        pages = extraction.get("pages") or []
        file_type = str(metadata["file_type"]).upper()
        chunks = self._build_chunks(extraction, pages, file_type, metadata, document_id, configuration)

        existing = self._load_chunks(document_id)
        same_configuration = bool(existing and existing.get("configuration") == configuration)
        created_at = existing.get("created_at") if same_configuration and existing.get("created_at") else datetime.now(timezone.utc).isoformat()
        for chunk in chunks:
            chunk["created_at"] = created_at
        response = {
            "document_id": document_id,
            "filename": metadata["name"],
            "file_type": str(metadata["file_type"]).upper(),
            "chunk_status": "completed",
            "chunk_count": len(chunks),
            "character_count": sum(chunk["character_count"] for chunk in chunks),
            "configuration": configuration,
            "chunks": chunks,
            "error_message": None,
            "created_at": created_at,
        }
        self._save_chunks(document_id, response)
        return response

    def list_chunks(self, document_id: str) -> dict[str, Any]:
        metadata = self.get_metadata(document_id)
        saved = self._load_chunks(document_id)
        if not saved:
            return {
                "document_id": document_id,
                "filename": metadata["name"],
                "file_type": str(metadata["file_type"]).upper(),
                "chunk_status": "not_chunked",
                "chunk_count": 0,
                "character_count": 0,
                "configuration": None,
                "chunks": [],
                "error_message": None,
                "created_at": None,
            }
        return saved

    def get_status(self, document_id: str) -> dict[str, Any]:
        result = self.list_chunks(document_id)
        return {
            "document_id": result["document_id"],
            "filename": result["filename"],
            "file_type": result.get("file_type", ""),
            "chunk_status": result["chunk_status"],
            "chunk_count": result["chunk_count"],
            "character_count": result["character_count"],
            "configuration": result["configuration"],
            "error_message": result["error_message"],
            "created_at": result["created_at"],
        }

    def delete_chunks(self, document_id: str) -> None:
        self.get_metadata(document_id)
        (self.chunk_dir / f"{document_id}.json").unlink(missing_ok=True)

    def _build_chunks(
        self,
        extraction: dict[str, Any],
        pages: list[dict[str, Any]],
        file_type: str,
        metadata: dict[str, Any],
        document_id: str,
        configuration: dict[str, Any],
    ) -> list[dict[str, Any]]:
        chunk_size = configuration["chunk_size"]
        overlap = configuration["chunk_overlap"]

        page_ranges: list[tuple[int, int, int]] = []
        if file_type == "PDF" and pages:
            parts = []
            offset = 0
            for page in pages:
                page_text = str(page.get("text", "")).strip()
                if not page_text:
                    continue
                if parts:
                    parts.append("\n\n")
                    offset += 2
                start = offset
                parts.append(page_text)
                offset += len(page_text)
                page_ranges.append((start, offset, int(page["page"])))
            text = "".join(parts).strip()
        else:
            text = str(extraction.get("extracted_text", "")).strip()

        if not text:
            raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail="Extracted content is empty and cannot be chunked.")

        headings = self._find_headings(text)
        chunks_with_offsets: list[tuple[str, int, int]] = []
        start = 0
        while start < len(text):
            hard_end = min(start + chunk_size, len(text))
            if hard_end >= len(text):
                end = len(text)
            else:
                window = text[start:hard_end]
                next_heading = next(
                    (position for position, _ in headings if start < position < hard_end),
                    None,
                )
                paragraph_break = window.rfind("\n\n")
                sentence_break = max(window.rfind(". "), window.rfind(".\n"), window.rfind("! "), window.rfind("? "))
                whitespace_break = window.rfind(" ")
                if next_heading is not None and next_heading - start >= chunk_size // 2:
                    end = next_heading
                else:
                    preferred = paragraph_break if paragraph_break >= chunk_size // 2 else -1
                    if preferred < 0:
                        preferred = sentence_break if sentence_break >= chunk_size // 2 else -1
                    if preferred < 0:
                        preferred = whitespace_break if whitespace_break >= chunk_size // 2 else -1
                    end = hard_end if preferred < 0 else start + preferred + (2 if preferred == paragraph_break else 1)

            chunk_text = text[start:end].strip()
            if chunk_text:
                chunks_with_offsets.append((chunk_text, start, end))

            if end >= len(text):
                break
            next_start = end - overlap
            if next_start <= start:
                next_start = start + 1
            if overlap:
                search_end = min(end, next_start + max(80, overlap))
                boundary = re.search(r"\n\s*\n|(?<=[.!?])\s+|\s+", text[next_start:search_end])
                if boundary:
                    next_start += boundary.end()
            start = next_start

        final_chunks = []
        created_at = datetime.now(timezone.utc).isoformat()
        seen = set()
        for index, (chunk_text, chunk_start, chunk_end) in enumerate(chunks_with_offsets):
            normalized = re.sub(r"\s+", " ", chunk_text).strip().casefold()
            if not normalized or normalized in seen:
                continue
            seen.add(normalized)
            source_pages = []
            if page_ranges:
                for range_start, range_end, page_number in page_ranges:
                    if range_start < chunk_end and range_end > chunk_start:
                        source_pages.append(page_number)
            section_title = None
            for heading_offset, heading_title in headings:
                if heading_offset > chunk_start:
                    break
                section_title = heading_title
            digest = hashlib.sha256(f"{document_id}:{index}:{normalized}".encode("utf-8")).hexdigest()[:16]
            final_chunks.append({
                "chunk_id": f"{document_id}-{digest}",
                "document_id": document_id,
                "chunk_index": len(final_chunks),
                "text": chunk_text,
                "character_count": len(chunk_text),
                "filename": metadata["name"],
                "source_pages": source_pages,
                "section_title": section_title,
                "created_at": created_at,
                "chunking_config_version": CHUNK_CONFIG_VERSION,
            })
        return final_chunks

    @staticmethod
    def _find_headings(text: str) -> list[tuple[int, str]]:
        headings = []
        for match in re.finditer(r"(?m)^[ \t]*(\S[^\n]*?)[ \t]*$", text):
            title = match.group(1).strip()
            if len(title) > 120 or len(title.split()) > 16:
                continue
            is_marked_heading = bool(HEADING_PATTERN.match(title))
            is_all_caps_heading = (
                len(title.split()) <= 12
                and title.isupper()
                and any(character.isalpha() for character in title)
                and not title.endswith((".", "!", "?"))
            )
            if is_marked_heading or is_all_caps_heading:
                headings.append((match.start(1), title.lstrip("# ").strip()))
        return headings

    def _split_meaningful(self, text: str, chunk_size: int) -> list[str]:
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
        segments = []
        for paragraph in paragraphs:
            if len(paragraph) <= chunk_size:
                segments.extend(self._split_sentences(paragraph, chunk_size))
            else:
                segments.extend(self._split_long_text(paragraph, chunk_size))
        return [segment.strip() for segment in segments if segment.strip()]

    def _split_sentences(self, text: str, chunk_size: int) -> list[str]:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
        if not sentences:
            return [text]
        segments = []
        current = ""
        for sentence in sentences:
            candidate = f"{current} {sentence}".strip() if current else sentence
            if len(candidate) <= chunk_size:
                current = candidate
            else:
                if current:
                    segments.append(current)
                segments.extend(self._split_long_text(sentence, chunk_size))
                current = ""
        if current:
            segments.append(current)
        return segments

    def _split_long_text(self, text: str, chunk_size: int) -> list[str]:
        segments = []
        remaining = text.strip()
        while remaining:
            if len(remaining) <= chunk_size:
                segments.append(remaining)
                break
            cut = remaining.rfind(" ", 0, chunk_size + 1)
            if cut <= 0:
                cut = chunk_size
            segment = remaining[:cut].strip()
            if segment:
                segments.append(segment)
            remaining = remaining[cut:].strip()
        return segments

    def _pdf_units(self, pages: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
        units = []
        for page in pages:
            text = str(page.get("text", "")).strip()
            if text:
                units.append({"text": text, "page": page.get("page")})
        return units

    def _source_pages_for_text(self, chunk_text: str, pages: list[dict[str, Any]]) -> list[int]:
        matches = []
        normalized_chunk = re.sub(r"\s+", " ", chunk_text).strip()
        for page in pages:
            page_text = re.sub(r"\s+", " ", str(page.get("text", ""))).strip()
            if page_text and (page_text in normalized_chunk or normalized_chunk in page_text or any(word and word in normalized_chunk for word in page_text.split(" ")[:4])):
                matches.append(int(page["page"]))
        return matches

    def _deduplicate(self, chunks: list[str]) -> list[str]:
        unique = []
        seen = set()
        for chunk in chunks:
            normalized = re.sub(r"\s+", " ", chunk).strip()
            if normalized and normalized not in seen:
                seen.add(normalized)
                unique.append(chunk)
        return unique

    def _save_chunks(self, document_id: str, response: dict[str, Any]) -> None:
        try:
            (self.chunk_dir / f"{document_id}.json").write_text(json.dumps(response, ensure_ascii=False), encoding="utf-8")
        except OSError as exc:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Could not persist generated chunks.") from exc

    def _load_chunks(self, document_id: str) -> dict[str, Any] | None:
        path = self.chunk_dir / f"{document_id}.json"
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else None
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return None
