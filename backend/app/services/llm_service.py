"""Gemini provider adapter using Google's official Gen AI SDK."""

from functools import lru_cache
from typing import Iterator

from fastapi import HTTPException, status

from app.core.config import Settings
from app.services.prompt_service import SYSTEM_INSTRUCTIONS


class LLMService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @property
    def model_name(self) -> str:
        return self.settings.GEMINI_MODEL

    def health(self) -> dict[str, str | bool]:
        return {
            "provider": "google-genai",
            "model_name": self.model_name,
            "configured": bool(self.settings.GEMINI_API_KEY.strip()),
            "status": "ready" if self.settings.GEMINI_API_KEY.strip() else "missing_api_key",
        }

    def generate(self, user_prompt: str) -> str:
        client = self._client()
        try:
            response = client.models.generate_content(
                model=self.model_name,
                contents=user_prompt,
                config=self._generation_config(),
            )
        except Exception as exc:
            raise self._provider_error(exc) from exc
        text = getattr(response, "text", None)
        if not isinstance(text, str) or not text.strip():
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Gemini returned an empty response.")
        return text.strip()

    def stream(self, user_prompt: str) -> Iterator[str]:
        client = self._client()
        try:
            yielded_text = False
            for response in client.models.generate_content_stream(
                model=self.model_name,
                contents=user_prompt,
                config=self._generation_config(),
            ):
                text = getattr(response, "text", None)
                if isinstance(text, str) and text:
                    yielded_text = True
                    yield text
            if not yielded_text:
                raise HTTPException(
                    status_code=status.HTTP_502_BAD_GATEWAY,
                    detail="Gemini returned an empty streaming response.",
                )
        except HTTPException:
            raise
        except Exception as exc:
            raise self._provider_error(exc) from exc

    def _client(self):
        if not self.settings.GEMINI_API_KEY.strip():
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail="Gemini is not configured. Set GEMINI_API_KEY in the backend environment.",
            )
        return _get_gemini_client(self.settings.GEMINI_API_KEY)

    @staticmethod
    def _generation_config():
        from google.genai import types
        return types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTIONS,
            temperature=0.2,
            max_output_tokens=2048,
        )

    @staticmethod
    def _provider_error(error: Exception) -> HTTPException:
        code = getattr(error, "code", None) or getattr(error, "status_code", None)
        message = str(error).lower()
        if code == 429 or "resource_exhausted" in message or "resource exhausted" in message or "rate limit" in message:
            return HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Gemini rate limit reached. Try again shortly.")
        if "timeout" in message or "timed out" in message or "deadline" in message:
            return HTTPException(status_code=status.HTTP_504_GATEWAY_TIMEOUT, detail="Gemini request timed out. Please try again.")
        return HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="Gemini could not complete the request.")


@lru_cache(maxsize=4)
def _get_gemini_client(api_key: str):
    try:
        from google import genai
        from google.genai import types
        return genai.Client(
            api_key=api_key,
            http_options=types.HttpOptions(timeout=60000),
        )
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Gemini client could not be initialized.") from exc
