"""Disposable-safe legacy ownership migration with backup and rollback."""

from __future__ import annotations

import json
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable


class LegacyOwnershipMigration:
    def __init__(self, upload_dir: str, chroma_dir: str) -> None:
        self.upload_dir = Path(upload_dir)
        self.chroma_dir = Path(chroma_dir)
        self.auth_db = self.upload_dir / "auth.sqlite3"

    def inspect(self) -> dict[str, list[str]]:
        legacy_documents = []
        owned_documents = []
        metadata_dir = self.upload_dir / "metadata"
        if metadata_dir.is_dir():
            for path in metadata_dir.glob("*.json"):
                try:
                    value = json.loads(path.read_text(encoding="utf-8"))
                except (json.JSONDecodeError, OSError):
                    continue
                if not isinstance(value, dict):
                    continue
                document_id = str(value.get("id") or path.stem)
                if value.get("owner_id"):
                    owned_documents.append(document_id)
                else:
                    legacy_documents.append(document_id)

        legacy_conversations = []
        owned_conversations = []
        conversations_dir = self.upload_dir / "conversations"
        if conversations_dir.is_dir():
            for path in conversations_dir.glob("*.json"):
                try:
                    value = json.loads(path.read_text(encoding="utf-8"))
                except (json.JSONDecodeError, OSError):
                    continue
                if not isinstance(value, dict):
                    continue
                conversation_id = str(value.get("conversation_id") or path.stem)
                if value.get("owner_id"):
                    owned_conversations.append(conversation_id)
                else:
                    legacy_conversations.append(conversation_id)
        return {
            "legacy_document_ids": sorted(legacy_documents),
            "owned_document_ids": sorted(owned_documents),
            "legacy_conversation_ids": sorted(legacy_conversations),
            "owned_conversation_ids": sorted(owned_conversations),
        }

    def migrate(
        self,
        user_id: str,
        fail_after: Callable[[str], bool] | None = None,
    ) -> dict[str, object]:
        if self._completed():
            return {"status": "already_completed", "backup_dir": None, "claimed_document_ids": [], "claimed_conversation_ids": []}

        inspect = self.inspect()
        backup_dir = self._create_backup()
        self._set_status("started", backup_dir)

        claimed_documents = inspect["legacy_document_ids"]
        claimed_conversations = inspect["legacy_conversation_ids"]

        try:
            metadata_dir = self.upload_dir / "metadata"
            if metadata_dir.is_dir():
                for path in metadata_dir.glob("*.json"):
                    value = json.loads(path.read_text(encoding="utf-8"))
                    if isinstance(value, dict) and not value.get("owner_id"):
                        value["owner_id"] = user_id
                        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
                        if fail_after and fail_after("documents"):
                            raise RuntimeError("Injected migration interruption")

            conversations_dir = self.upload_dir / "conversations"
            if conversations_dir.is_dir():
                for path in conversations_dir.glob("*.json"):
                    value = json.loads(path.read_text(encoding="utf-8"))
                    if isinstance(value, dict) and not value.get("owner_id"):
                        value["owner_id"] = user_id
                        path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
                        if fail_after and fail_after("conversations"):
                            raise RuntimeError("Injected migration interruption")

            if claimed_documents and self.chroma_dir.is_dir():
                self._update_chroma_owner(claimed_documents, user_id)
            self._set_status("completed", backup_dir)
            return {
                "status": "completed",
                "backup_dir": str(backup_dir),
                "claimed_document_ids": claimed_documents,
                "claimed_conversation_ids": claimed_conversations,
            }
        except Exception:
            self._set_status("interrupted", backup_dir)
            self.rollback(backup_dir)
            raise

    def rollback(self, backup_dir: str | Path) -> None:
        backup_dir = Path(backup_dir)
        metadata_backup = backup_dir / "metadata"
        if metadata_backup.is_dir():
            destination = self.upload_dir / "metadata"
            destination.mkdir(parents=True, exist_ok=True)
            for path in destination.glob("*.json"):
                path.unlink()
            for path in metadata_backup.glob("*.json"):
                shutil.copy2(path, destination / path.name)

        conversations_backup = backup_dir / "conversations"
        if conversations_backup.is_dir():
            destination = self.upload_dir / "conversations"
            destination.mkdir(parents=True, exist_ok=True)
            for path in destination.glob("*.json"):
                path.unlink()
            for path in conversations_backup.glob("*.json"):
                shutil.copy2(path, destination / path.name)
        else:
            destination = self.upload_dir / "conversations"
            if destination.is_dir():
                for path in destination.glob("*.json"):
                    path.unlink(missing_ok=True)

        chroma_backup = backup_dir / "chroma_db"
        if chroma_backup.is_dir():
            if self.chroma_dir.is_dir():
                shutil.rmtree(self.chroma_dir)
            shutil.copytree(chroma_backup, self.chroma_dir)
        self._set_status("rolled_back", backup_dir)

    def _create_backup(self) -> Path:
        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        base = self.upload_dir / "auth-migration-backups" / timestamp
        counter = 1
        backup_dir = base
        while backup_dir.exists():
            backup_dir = base.with_name(f"{base.name}-{counter}")
            counter += 1
        backup_dir.mkdir(parents=True)

        metadata_dir = self.upload_dir / "metadata"
        if metadata_dir.is_dir():
            shutil.copytree(metadata_dir, backup_dir / "metadata")
        conversations_dir = self.upload_dir / "conversations"
        if conversations_dir.is_dir():
            shutil.copytree(conversations_dir, backup_dir / "conversations")
        if self.chroma_dir.is_dir():
            shutil.copytree(self.chroma_dir, backup_dir / "chroma_db")
        if self.auth_db.is_file():
            shutil.copy2(self.auth_db, backup_dir / "auth.sqlite3")
        return backup_dir

    def _update_chroma_owner(self, document_ids: list[str], user_id: str) -> None:
        from app.services.chroma_service import ChromaService

        chroma = ChromaService(str(self.upload_dir), str(self.chroma_dir))
        _, collection = chroma.get_client_and_collection(str(self.chroma_dir))
        for document_id in document_ids:
            result = collection.get(where={"document_id": document_id}, include=["metadatas"])
            ids = result.get("ids") or []
            metadatas = result.get("metadatas") or []
            if ids:
                collection.update(
                    ids=ids,
                    metadatas=[{**dict(metadata or {}), "owner_id": user_id} for metadata in metadatas],
                )

    def _completed(self) -> bool:
        if not self.auth_db.is_file():
            return False
        try:
            with sqlite3.connect(self.auth_db) as connection:
                table = connection.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name='migration_state'"
                ).fetchone()
                if not table:
                    return False
                row = connection.execute(
                    "SELECT status FROM migration_state WHERE name='legacy_ownership'"
                ).fetchone()
                return bool(row and row[0] == "completed")
        except sqlite3.Error:
            return False

    def _set_status(self, status: str, backup_dir: Path) -> None:
        with sqlite3.connect(self.auth_db) as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS migration_state (
                    name TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    backup_dir TEXT,
                    updated_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                INSERT INTO migration_state(name,status,backup_dir,updated_at)
                VALUES ('legacy_ownership',?,?,?)
                ON CONFLICT(name) DO UPDATE SET
                    status=excluded.status,
                    backup_dir=excluded.backup_dir,
                    updated_at=excluded.updated_at
                """,
                (status, str(backup_dir), datetime.now(timezone.utc).isoformat()),
            )
