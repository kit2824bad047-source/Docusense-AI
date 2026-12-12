"""Central API router registering all endpoint modules."""

from fastapi import APIRouter

from app.api.routes import auth, chat, documents, health, vectors

api_router = APIRouter()
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(documents.router)
api_router.include_router(vectors.router)
api_router.include_router(chat.router)

