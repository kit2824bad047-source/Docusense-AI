"""Dispatches extraction by document type and persists extraction results."""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status

from app.services.docx_extractor import extract_docx
from app.services.pdf_extractor import extract_pdf
from app.services.txt_extractor import extract_txt


class DocumentExtractor:
    def __init__(self, upload_dir: str) -> None:
        self.upload_dir = Path(upload_dir)
        self.files_dir = self.upload_dir / "files"
        self.metadata_dir = self.upload_dir / "metadata"
        self.extraction_dir = self.upload_dir / "extractions"
        self.extraction_dir.mkdir(parents=True, exist_ok=True)

    def extract(self, document_id: str, metadata: dict[str, Any], file_path: Path) -> dict[str, Any]:
        file_type = str(metadata["file_type"]).upper()
        try:
            if file_type == "PDF":
                result = extract_pdf(file_path)
            elif file_type == "DOCX":
                result = extract_docx(file_path)
            elif file_type == "TXT":
                result = extract_txt(file_path)
            else:
                raise ValueError("Unsupported file format.")
        except ValueError as exc:
            response = self._failure_response(document_id, metadata, str(exc))
            self._save_extraction(document_id, response)
            return response
        except Exception as exc:
            response = self._failure_response(document_id, metadata, "Unexpected extraction error.")
            self._save_extraction(document_id, response)
            return response

        response = {
            "document_id": document_id,
            "filename": metadata["name"],
            "file_type": file_type,
            "extraction_status": "completed",
            "extracted_text": result["text"],
            "character_count": len(result["text"]),
            "page_count": result["page_count"],
            "pages": result["pages"],
            "error_message": None,
            "extracted_at": datetime.now(timezone.utc).isoformat(),
        }
        self._save_extraction(document_id, response)
        return response

    def get_content(self, document_id: str, metadata: dict[str, Any]) -> dict[str, Any]:
        saved = self._load_extraction(document_id)
        if saved:
            return saved
        return {
            "document_id": document_id,
            "filename": metadata["name"],
            "file_type": metadata["file_type"],
            "extraction_status": "not_extracted",
            "extracted_text": "",
            "character_count": 0,
            "page_count": None,
            "pages": [],
            "error_message": None,
            "extracted_at": None,
        }

    def get_status(self, document_id: str, metadata: dict[str, Any]) -> dict[str, Any]:
        content = self.get_content(document_id, metadata)
        return {
            "document_id": content["document_id"],
            "filename": content["filename"],
            "file_type": content["file_type"],
            "extraction_status": content["extraction_status"],
            "character_count": content["character_count"],
            "page_count": content["page_count"],
            "error_message": content["error_message"],
            "extracted_at": content["extracted_at"],
        }

    def delete_extraction(self, document_id: str) -> None:
        (self.extraction_dir / f"{document_id}.json").unlink(missing_ok=True)

    def _failure_response(self, document_id: str, metadata: dict[str, Any], message: str) -> dict[str, Any]:
        return {
            "document_id": document_id,
            "filename": metadata["name"],
            "file_type": metadata["file_type"],
            "extraction_status": "failed",
            "extracted_text": "",
            "character_count": 0,
            "page_count": None,
            "pages": [],
            "error_message": message,
            "extracted_at": datetime.now(timezone.utc).isoformat(),
        }

    def _save_extraction(self, document_id: str, content: dict[str, Any]) -> None:
        try:
            (self.extraction_dir / f"{document_id}.json").write_text(
                json.dumps(content, ensure_ascii=False), encoding="utf-8"
            )
        except OSError as exc:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Could not persist extracted content.") from exc

    def _load_extraction(self, document_id: str) -> dict[str, Any] | None:
        path = self.extraction_dir / f"{document_id}.json"
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else None
        except (FileNotFoundError, json.JSONDecodeError, OSError):
            return None
