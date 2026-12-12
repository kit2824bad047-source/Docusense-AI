import tempfile
import unittest
import json
import shutil
import sqlite3
import time
from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient
from unittest.mock import patch

from app.api.dependencies import get_auth_store
from app.api.routes.auth import router as auth_router
from app.api.routes.documents import router as documents_router
from app.api.routes.chat import router as chat_router, get_rag_service
from app.core.config import Settings, get_settings
from app.services.auth_store import AuthStore
from app.services.document_service import DocumentService
from app.services.conversation_store import ConversationStore
from app.services.migration_service import LegacyOwnershipMigration
from app.services.chroma_service import ChromaService


class AuthenticationPhase10Tests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.upload_dir = Path(self.temp.name)
        self.auth = AuthStore(str(self.upload_dir))
        self.application = FastAPI()
        self.application.include_router(auth_router, prefix="/api")
        self.application.include_router(documents_router, prefix="/api")
        self.application.include_router(chat_router, prefix="/api")
        self.application.dependency_overrides[get_settings] = lambda: Settings(
            _env_file=None,
            UPLOAD_DIR=str(self.upload_dir),
            CHROMA_PERSIST_DIR=str(self.upload_dir / "chroma"),
            CORS_ORIGINS=["http://localhost:5173"],
        )
        self.application.dependency_overrides[get_auth_store] = lambda: self.auth
        class DummyChroma:
            def get_metadata(self, document_id, owner_id=None):
                return {}
        class DummyRAG:
            chroma = DummyChroma()
        dummy = DummyRAG()
        dummy.conversations = ConversationStore(str(self.upload_dir))
        self.application.dependency_overrides[get_rag_service] = lambda: dummy
        self.client = TestClient(self.application)

    def tearDown(self):
        self.client.close()
        self.temp.cleanup()

    def register(self, email, name="Test User", password="secure-password"):
        return self.client.post(
            "/api/auth/register",
            json={"email": email, "display_name": name, "password": password},
        )

    def test_registration_login_wrong_password_and_logout(self):
        registered = self.register("one@example.com")
        self.assertEqual(registered.status_code, 201)
        token = registered.json()["access_token"]
        self.assertTrue(token)

        wrong = self.client.post(
            "/api/auth/login",
            json={"email": "one@example.com", "password": "wrong-password"},
        )
        self.assertEqual(wrong.status_code, 401)

        login = self.client.post(
            "/api/auth/login",
            json={"email": "one@example.com", "password": "secure-password"},
        )
        self.assertEqual(login.status_code, 200)
        login_token = login.json()["access_token"]
        me = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {login_token}"})
        self.assertEqual(me.status_code, 200)
        logout = self.client.post("/api/auth/logout", headers={"Authorization": f"Bearer {login_token}"})
        self.assertEqual(logout.status_code, 204)
        me_after = self.client.get("/api/auth/me", headers={"Authorization": f"Bearer {login_token}"})
        self.assertEqual(me_after.status_code, 401)

    def test_plaintext_password_is_not_stored(self):
        self.register("hash@example.com", password="a-strong-password")
        raw_database = (self.upload_dir / "auth.sqlite3").read_bytes()
        self.assertNotIn(b"a-strong-password", raw_database)

    def test_unauthenticated_document_access_is_blocked(self):
        for method, path in (
            ("get", "/api/documents"),
            ("post", "/api/documents/upload"),
        ):
            if method == "get":
                response = self.client.get(path)
            else:
                response = self.client.post(path)
            self.assertEqual(response.status_code, 401)

    def test_document_ownership_isolated_across_users(self):
        first = self.register("first@example.com", "First")
        second = self.register("second@example.com", "Second")
        first_token = first.json()["access_token"]
        first_id = first.json()["user"]["id"]
        second_token = second.json()["access_token"]

        service = DocumentService(str(self.upload_dir))
        metadata = {
            "id": "owned-doc",
            "name": "private.txt",
            "file_type": "TXT",
            "size": 10,
            "uploaded_at": "2026-12-05T00:00:00+00:00",
            "stored_name": "owned-doc.txt",
            "owner_id": first_id,
        }
        metadata_dir = self.upload_dir / "metadata"
        metadata_dir.mkdir(parents=True, exist_ok=True)
        import json
        (metadata_dir / "owned-doc.json").write_text(json.dumps(metadata), encoding="utf-8")

        first_list = self.client.get("/api/documents", headers={"Authorization": f"Bearer {first_token}"})
        second_list = self.client.get("/api/documents", headers={"Authorization": f"Bearer {second_token}"})
        self.assertEqual(first_list.status_code, 200)
        self.assertEqual(len(first_list.json()["documents"]), 1)
        self.assertEqual(second_list.status_code, 200)
        self.assertEqual(second_list.json()["documents"], [])

        unauthorized = self.client.get(
            "/api/documents/owned-doc",
            headers={"Authorization": f"Bearer {second_token}"},
        )
        self.assertEqual(unauthorized.status_code, 404)
        delete = self.client.delete(
            "/api/documents/owned-doc",
            headers={"Authorization": f"Bearer {second_token}"},
        )
        self.assertEqual(delete.status_code, 404)

    def test_conversation_ownership(self):
        first = self.register("owner@example.com", "Owner")
        second = self.register("other@example.com", "Other")
        store = ConversationStore(str(self.upload_dir))
        conversation = store.create("Private", None, owner_id=first.json()["user"]["id"])

        unauthorized = self.client.get(
            f"/api/chat/conversations/{conversation['conversation_id']}",
            headers={"Authorization": f"Bearer {second.json()['access_token']}"},
        )
        self.assertEqual(unauthorized.status_code, 404)

    def test_registration_and_login_rate_limits_return_429(self):
        settings = Settings(
            _env_file=None,
            AUTH_RATE_LIMIT_MAX_REQUESTS=2,
            AUTH_RATE_LIMIT_WINDOW_SECONDS=60,
        )
        self.application.dependency_overrides[get_settings] = lambda: settings
        for index in range(2):
            response = self.client.post(
                "/api/auth/register",
                json={
                    "email": f"limited-{index}@example.com",
                    "display_name": "Limited",
                    "password": "secure-password",
                },
            )
            self.assertIn(response.status_code, (201, 409))
        blocked = self.client.post(
            "/api/auth/register",
            json={
                "email": "limited-2@example.com",
                "display_name": "Limited",
                "password": "secure-password",
            },
        )
        self.assertEqual(blocked.status_code, 429)
        self.assertIn("Retry-After", blocked.headers)

    def test_legacy_migration_claims_only_unowned_records_and_repeated_migration_is_noop(self):
        metadata_dir = self.upload_dir / "metadata"
        conversations_dir = self.upload_dir / "conversations"
        chroma_dir = self.upload_dir / "chroma"
        metadata_dir.mkdir(parents=True)
        conversations_dir.mkdir(parents=True, exist_ok=True)
        chroma_dir.mkdir(parents=True)
        (chroma_dir / "snapshot.txt").write_text("disposable", encoding="utf-8")

        (metadata_dir / "legacy.json").write_text(json.dumps({"id": "legacy", "name": "Legacy"}), encoding="utf-8")
        (metadata_dir / "owned.json").write_text(json.dumps({"id": "owned", "name": "Owned", "owner_id": "other-user"}), encoding="utf-8")
        (conversations_dir / "legacy.json").write_text(json.dumps({"conversation_id": "legacy-conversation"}), encoding="utf-8")
        (conversations_dir / "owned.json").write_text(json.dumps({"conversation_id": "owned-conversation", "owner_id": "other-user"}), encoding="utf-8")

        migration = LegacyOwnershipMigration(str(self.upload_dir), str(chroma_dir))
        inspect = migration.inspect()
        self.assertEqual(inspect["legacy_document_ids"], ["legacy"])
        self.assertEqual(inspect["owned_document_ids"], ["owned"])

        result = migration.migrate("first-user")
        self.assertEqual(result["status"], "completed")
        self.assertEqual(json.loads((metadata_dir / "legacy.json").read_text())["owner_id"], "first-user")
        self.assertEqual(json.loads((metadata_dir / "owned.json").read_text())["owner_id"], "other-user")
        self.assertEqual(json.loads((conversations_dir / "legacy.json").read_text())["owner_id"], "first-user")
        self.assertNotEqual(json.loads((conversations_dir / "owned.json").read_text())["owner_id"], "first-user")

        repeated = migration.migrate("second-user")
        self.assertEqual(repeated["status"], "already_completed")

    def test_interrupted_migration_rolls_back_disposable_data(self):
        metadata_dir = self.upload_dir / "metadata"
        conversations_dir = self.upload_dir / "conversations"
        chroma_dir = self.upload_dir / "chroma"
        metadata_dir.mkdir(parents=True)
        conversations_dir.mkdir(parents=True, exist_ok=True)
        chroma_dir.mkdir(parents=True)
        (metadata_dir / "legacy.json").write_text(json.dumps({"id": "legacy"}), encoding="utf-8")
        (conversations_dir / "legacy.json").write_text(json.dumps({"conversation_id": "legacy"}), encoding="utf-8")
        (chroma_dir / "snapshot.txt").write_text("before", encoding="utf-8")

        migration = LegacyOwnershipMigration(str(self.upload_dir), str(chroma_dir))
        with self.assertRaises(RuntimeError):
            migration.migrate(
                "first-user",
                fail_after=lambda stage: stage == "documents",
            )
        self.assertNotIn("owner_id", json.loads((metadata_dir / "legacy.json").read_text()))
        self.assertNotIn("owner_id", json.loads((conversations_dir / "legacy.json").read_text()))
        self.assertEqual((chroma_dir / "snapshot.txt").read_text(), "before")

    def test_chroma_owner_filter_is_sent_to_semantic_search(self):
        calls = {}
        class FakeCollection:
            count = lambda self: 1
            def query(self, **kwargs):
                calls.update(kwargs)
                return {
                    "ids": [["b"]],
                    "documents": [["private chunk"]],
                    "metadatas": [[{"document_id": "doc-b", "chunk_index": 0, "filename": "b.txt", "owner_id": "b"}]],
                    "distances": [[0.1]],
                }
        class FakeChroma:
            def get_client_and_collection(self, chroma_dir):
                return object(), FakeCollection()
        chroma = ChromaService(str(self.upload_dir), str(self.upload_dir / "chroma"))
        import numpy as np
        vector = np.zeros(384, dtype=np.float32).tolist()
        vector[0] = 1.0
        with patch.object(
            ChromaService,
            "get_client_and_collection",
            return_value=(object(), FakeCollection()),
        ):
            result = chroma.search(vector, "private", None, 5, owner_id="user-a")
        self.assertEqual(calls["where"], {"owner_id": "user-a"})
        self.assertEqual(result["result_count"], 1)

    def test_rate_limit_window_resets(self):
        allowed, _ = self.auth.check_rate_limit("login", "reset-key", 1, 1)
        self.assertTrue(allowed)
        blocked, retry_after = self.auth.check_rate_limit("login", "reset-key", 1, 1)
        self.assertFalse(blocked)
        self.assertGreaterEqual(retry_after, 1)
        time.sleep(1.1)
        allowed_again, _ = self.auth.check_rate_limit("login", "reset-key", 1, 1)
        self.assertTrue(allowed_again)

    def test_expired_session_and_logout_all_are_rejected(self):
        registered = self.register("session@example.com")
        token = registered.json()["access_token"]
        user_id = registered.json()["user"]["id"]
        token_hash = __import__("hashlib").sha256(token.encode()).hexdigest()
        with sqlite3.connect(self.upload_dir / "auth.sqlite3") as connection:
            connection.execute(
                "UPDATE sessions SET expires_at=? WHERE token_hash=?",
                ("2000-01-01T00:00:00+00:00", token_hash),
            )
        expired = self.client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {token}"},
        )
        self.assertEqual(expired.status_code, 401)

        login = self.client.post(
            "/api/auth/login",
            json={"email": "session@example.com", "password": "secure-password"},
        )
        second_token = login.json()["access_token"]
        revoked = self.client.post(
            "/api/auth/logout-all",
            headers={"Authorization": f"Bearer {second_token}"},
        )
        self.assertEqual(revoked.status_code, 204)
        replay = self.client.get(
            "/api/auth/me",
            headers={"Authorization": f"Bearer {second_token}"},
        )
        self.assertEqual(replay.status_code, 401)

    def test_successful_migration_backup_can_restore_original_metadata(self):
        metadata_dir = self.upload_dir / "metadata"
        conversations_dir = self.upload_dir / "conversations"
        chroma_dir = self.upload_dir / "chroma"
        metadata_dir.mkdir(parents=True)
        conversations_dir.mkdir(parents=True, exist_ok=True)
        chroma_dir.mkdir(parents=True)
        (metadata_dir / "legacy.json").write_text(json.dumps({"id": "legacy"}), encoding="utf-8")
        (conversations_dir / "legacy.json").write_text(json.dumps({"conversation_id": "legacy"}), encoding="utf-8")
        (chroma_dir / "snapshot.txt").write_text("before", encoding="utf-8")

        migration = LegacyOwnershipMigration(str(self.upload_dir), str(chroma_dir))
        result = migration.migrate("first-user")
        backup = Path(result["backup_dir"])
        self.assertTrue((backup / "metadata" / "legacy.json").is_file())
        self.assertTrue((backup / "auth.sqlite3").is_file())
        self.assertTrue((backup / "chroma_db" / "snapshot.txt").is_file())

        migration.rollback(backup)
        restored = json.loads((metadata_dir / "legacy.json").read_text())
        conversation = json.loads((conversations_dir / "legacy.json").read_text())
        self.assertNotIn("owner_id", restored)
        self.assertNotIn("owner_id", conversation)
        self.assertEqual((chroma_dir / "snapshot.txt").read_text(), "before")


if __name__ == "__main__":
    unittest.main()
