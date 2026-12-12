"""Atomic JSON persistence for chat conversations."""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from fastapi import HTTPException, status


class ConversationStore:
    def __init__(self, upload_dir: str) -> None:
        self.directory = Path(upload_dir) / "conversations"
        self.directory.mkdir(parents=True, exist_ok=True)

    def create(self, title: str = "New conversation", document_id: str | None = None, owner_id: str | None = None) -> dict[str, Any]:
        now = datetime.now(timezone.utc).isoformat()
        conversation = {
            "conversation_id": uuid4().hex,
            "title": title[:120] or "New conversation",
            "document_id": document_id,
            "owner_id": owner_id,
            "created_at": now,
            "updated_at": now,
            "messages": [],
        }
        self._write(conversation)
        return conversation

    def get(self, conversation_id: str, owner_id: str | None = None) -> dict[str, Any]:
        path = self._path(conversation_id)
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
        except (json.JSONDecodeError, OSError) as exc:
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Conversation data is unavailable.") from exc
        if not isinstance(value, dict) or value.get("conversation_id") != conversation_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
        if owner_id is not None and value.get("owner_id") != owner_id:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
        return value

    def list(self, owner_id: str | None = None) -> list[dict[str, Any]]:
        conversations = []
        for path in self.directory.glob("*.json"):
            try:
                value = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(value, dict) and value.get("conversation_id") and (owner_id is None or value.get("owner_id") == owner_id):
                    conversations.append(self._summary(value))
            except (json.JSONDecodeError, OSError):
                continue
        return sorted(conversations, key=lambda item: item["updated_at"], reverse=True)

    def append_user_message(self, conversation_id: str, question: str, owner_id: str | None = None) -> dict[str, Any]:
        conversation = self.get(conversation_id, owner_id)
        now = datetime.now(timezone.utc).isoformat()
        if not conversation["messages"]:
            conversation["title"] = question.strip()[:120] or "New conversation"
        conversation["messages"].append({
            "message_id": uuid4().hex,
            "role": "user",
            "content": question,
            "created_at": now,
            "sources": [],
        })
        conversation["updated_at"] = now
        self._write(conversation)
        return conversation

    def append_assistant_message(
        self,
        conversation_id: str,
        answer: str,
        sources: list[dict[str, Any]],
        model_name: str,
        citation_audit: list[dict[str, Any]] | None = None,
        owner_id: str | None = None,
    ) -> dict[str, Any]:
        conversation = self.get(conversation_id, owner_id)
        now = datetime.now(timezone.utc).isoformat()
        conversation["messages"].append({
            "message_id": uuid4().hex,
            "role": "assistant",
            "content": answer,
            "created_at": now,
            "sources": sources,
            "model_name": model_name,
            "citation_audit": citation_audit or [],
        })
        conversation["updated_at"] = now
        self._write(conversation)
        return conversation

    def delete(self, conversation_id: str, owner_id: str | None = None) -> None:
        if owner_id is not None:
            self.get(conversation_id, owner_id)
        path = self._path(conversation_id)
        if not path.is_file():
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
        path.unlink()

    def _path(self, conversation_id: str) -> Path:
        if not conversation_id or any(char not in "0123456789abcdef" for char in conversation_id.lower()):
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Conversation not found.")
        return self.directory / f"{conversation_id}.json"

    def _write(self, conversation: dict[str, Any]) -> None:
        destination = self._path(str(conversation["conversation_id"]))
        temporary_path = None
        try:
            with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=self.directory, delete=False) as handle:
                json.dump(conversation, handle, ensure_ascii=False)
                temporary_path = Path(handle.name)
            os.replace(temporary_path, destination)
        except OSError as exc:
            if temporary_path:
                temporary_path.unlink(missing_ok=True)
            raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail="Could not persist conversation.") from exc

    @staticmethod
    def _summary(conversation: dict[str, Any]) -> dict[str, Any]:
        return {
            "conversation_id": conversation["conversation_id"],
            "title": conversation.get("title", "Conversation"),
            "document_id": conversation.get("document_id"),
            "created_at": conversation["created_at"],
            "updated_at": conversation["updated_at"],
            "message_count": len(conversation.get("messages", [])),
        }
