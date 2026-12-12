import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.routes.health import router as health_router
from app.core.config import Settings, get_settings
from app.main import validate_production_settings


class Day6HealthTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.uploads = self.root / "uploads"
        self.chroma = self.root / "chroma"
        self.uploads.mkdir()
        self.chroma.mkdir()
        self.settings = Settings(
            _env_file=None,
            ENVIRONMENT="development",
            UPLOAD_DIR=str(self.uploads),
            CHROMA_PERSIST_DIR=str(self.chroma),
            GEMINI_API_KEY="test-only-key",
        )
        self.application = FastAPI()
        self.application.include_router(health_router, prefix="/api")
        self.application.dependency_overrides[get_settings] = lambda: self.settings
        self.client = TestClient(self.application)

    def tearDown(self):
        self.client.close()
        self.temp.cleanup()

    def test_readiness_returns_sanitized_component_status(self):
        with (
            patch(
                "app.api.routes.health.ChromaService.check_collection",
                return_value=None,
            ),
            patch(
                "app.api.routes.health.LLMService.health",
                return_value={"configured": True},
            ),
        ):
            response = self.client.get("/api/health/ready")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {
            "status": "ready",
            "checks": {
                "uploads_storage": True,
                "chroma_storage": True,
                "chroma_collection": True,
                "gemini_configured": True,
            },
        })
        self.assertNotIn("test-only-key", response.text)
        self.assertNotIn(str(self.root), response.text)

    def test_readiness_fails_when_storage_is_unavailable(self):
        self.settings.UPLOAD_DIR = str(self.root / "missing")
        with (
            patch(
                "app.api.routes.health.ChromaService.check_collection",
                side_effect=AssertionError("Chroma must not be probed without storage"),
            ),
            patch(
                "app.api.routes.health.LLMService.health",
                return_value={"configured": True},
            ),
        ):
            response = self.client.get("/api/health/ready")

        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["detail"]["status"], "not_ready")
        self.assertFalse(response.json()["detail"]["checks"]["uploads_storage"])

    def test_readiness_does_not_create_missing_chroma_collection(self):
        from unittest.mock import Mock
        from app.services.chroma_service import ChromaService

        ChromaService._client = None
        ChromaService._collection = None
        mock_client = Mock()
        mock_client.get_collection.side_effect = RuntimeError("collection is missing")
        with patch("chromadb.PersistentClient", return_value=mock_client):
            response = self.client.get("/api/health/ready")

        self.assertEqual(response.status_code, 503)
        self.assertFalse(response.json()["detail"]["checks"]["chroma_collection"])
        mock_client.get_collection.assert_called_once_with(
            name="docusense_documents",
            embedding_function=None,
        )
        mock_client.get_or_create_collection.assert_not_called()
        ChromaService._client = None
        ChromaService._collection = None

    def test_production_configuration_rejects_missing_key_and_wildcard_cors(self):
        production = Settings(
            _env_file=None,
            ENVIRONMENT="production",
            DEBUG=False,
            CORS_ORIGINS=["*"],
            UPLOAD_DIR=str(self.uploads),
            CHROMA_PERSIST_DIR=str(self.chroma),
        )
        with self.assertRaisesRegex(RuntimeError, "GEMINI_API_KEY is required"):
            validate_production_settings(production)

        production.GEMINI_API_KEY = "test-only-key"
        with self.assertRaisesRegex(RuntimeError, "wildcard origins"):
            validate_production_settings(production)

    def test_production_configuration_accepts_explicit_https_origin(self):
        production = Settings(
            _env_file=None,
            ENVIRONMENT="production",
            DEBUG=False,
            CORS_ORIGINS=["https://docs.example.test"],
            GEMINI_API_KEY="test-only-key",
            UPLOAD_DIR=str(self.uploads),
            CHROMA_PERSIST_DIR=str(self.chroma),
        )
        validate_production_settings(production)


if __name__ == "__main__":
    unittest.main()
