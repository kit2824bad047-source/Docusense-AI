"""Secure local document storage and metadata operations."""

from datetime import datetime, timezone
import json
import secrets
import hashlib
from pathlib import Path
from typing import Any

from fastapi import HTTPException, UploadFile, status


ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}
MAX_FILE_SIZE = 25 * 1024 * 1024


class DocumentService:
    def __init__(self, upload_dir: str) -> None:
        self.upload_dir = Path(upload_dir)
        self.metadata_dir = self.upload_dir / "metadata"
        self.files_dir = self.upload_dir / "files"
        self.metadata_dir.mkdir(parents=True, exist_ok=True)
        self.files_dir.mkdir(parents=True, exist_ok=True)

    def _safe_extension(self, filename: str) -> str:
        suffix = Path(filename).suffix.lower()
        if suffix not in allowed_extensions():
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Only PDF, DOCX and TXT files are supported.")
        return suffix

    async def upload(self, file: UploadFile, owner_id: str | None = None) -> dict[str, Any]:
        if not file.filename:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A filename is required.")

        extension = self._safe_extension(file.filename)
        document_id = secrets.token_urlsafe(12)
        stored_name = f"{document_id}{extension}"
        destination = self.files_dir / stored_name

        size = 0
        content_hash = hashlib.sha256()
        try:
            with destination.open("xb") as output:
                while chunk := await file.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_FILE_SIZE:
                        raise HTTPException(status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail="File exceeds the 25 MB limit.")
                    output.write(chunk)
                    content_hash.update(chunk)
        except HTTPException:
            destination.unlink(missing_ok=True)
            raise
        except Exception as exc:
            destination.unlink(missing_ok=True)
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Could not store the uploaded file.") from exc

        if size == 0:
            destination.unlink(missing_ok=True)
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="The selected file is empty.")

        digest = content_hash.hexdigest()
        for existing_path in self.metadata_dir.glob("*.json"):
            existing = self._read_metadata(existing_path)
            if (
                existing
                and (owner_id is None or existing.get("owner_id") == owner_id)
                and existing.get("content_hash") == digest
            ):
                destination.unlink(missing_ok=True)
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail={
                        "message": "This file has already been uploaded.",
                        "existing_document_id": existing["id"],
                    },
                )

        metadata = {
            "id": document_id,
            "name": Path(file.filename).name,
            "file_type": extension.lstrip(".").upper(),
            "size": size,
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
            "stored_name": stored_name,
            "owner_id": owner_id,
            "content_hash": digest,
            "processing_status": "uploaded",
        }
        metadata_path = self.metadata_dir / f"{document_id}.json"
        try:
            metadata_path.write_text(json.dumps(metadata), encoding="utf-8")
        except Exception:
            destination.unlink(missing_ok=True)
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Could not save document metadata.")

        return self._public_metadata(metadata)

    def list_documents(self, owner_id: str | None = None) -> list[dict[str, Any]]:
        documents = []
        for path in self.metadata_dir.glob("*.json"):
            metadata = self._read_metadata(path)
            if metadata and (owner_id is None or metadata.get("owner_id") == owner_id):
                documents.append(self._public_metadata(metadata))
        return sorted(documents, key=lambda item: item["uploaded_at"], reverse=True)

    def get_document(self, document_id: str, owner_id: str | None = None) -> dict[str, Any]:
        metadata = self._read_metadata(self.metadata_dir / f"{document_id}.json")
        if not metadata or (owner_id is not None and metadata.get("owner_id") != owner_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
        return self._public_metadata(metadata)

    def get_metadata(self, document_id: str, owner_id: str | None = None) -> dict[str, Any]:
        metadata = self._read_metadata(self.metadata_dir / f"{document_id}.json")
        if not metadata or (owner_id is not None and metadata.get("owner_id") != owner_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
        return metadata

    def set_processing_status(self, document_id: str, status_value: str, owner_id: str | None = None) -> None:
        metadata = self.get_metadata(document_id, owner_id)
        if status_value not in {"uploaded", "extracting", "extracted", "chunked", "embedded", "indexed", "processing_failed"}:
            raise ValueError("Invalid document processing status.")
        metadata["processing_status"] = status_value
        path = self.metadata_dir / f"{document_id}.json"
        path.write_text(json.dumps(metadata, ensure_ascii=False), encoding="utf-8")

    def get_file_path(self, document_id: str, owner_id: str | None = None) -> Path:
        metadata = self._read_metadata(self.metadata_dir / f"{document_id}.json")
        if not metadata or (owner_id is not None and metadata.get("owner_id") != owner_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
        path = self.files_dir / metadata["stored_name"]
        if not path.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document file not found.")
        return path

    def delete_document(self, document_id: str, owner_id: str | None = None) -> None:
        metadata = self._read_metadata(self.metadata_dir / f"{document_id}.json")
        if not metadata or (owner_id is not None and metadata.get("owner_id") != owner_id):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
        (self.files_dir / metadata["stored_name"]).unlink(missing_ok=True)
        (self.metadata_dir / f"{document_id}.json").unlink(missing_ok=True)

    def _read_metadata(self, path: Path) -> dict[str, Any] | None:
        try:
            metadata = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(metadata, dict):
                return None
            return metadata
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return None

    @staticmethod
    def _public_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": metadata["id"],
            "name": metadata["name"],
            "file_type": metadata["file_type"],
            "size": metadata["size"],
            "uploaded_at": metadata["uploaded_at"],
            "processing_status": metadata.get("processing_status", "uploaded"),
        }


def allowed_extensions() -> set[str]:
    return ALLOWED_EXTENSIONS
