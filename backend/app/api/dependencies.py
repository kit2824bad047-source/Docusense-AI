from fastapi import Depends, Header, HTTPException, status

from app.core.config import Settings, get_settings
from app.services.auth_store import AuthStore


def get_auth_store(settings: Settings = Depends(get_settings)) -> AuthStore:
    return AuthStore(settings.UPLOAD_DIR)


def get_current_user(
    authorization: str | None = Header(default=None),
    auth: AuthStore = Depends(get_auth_store),
) -> dict[str, str]:
    if not authorization:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Authentication required.")
    scheme, _, token = authorization.partition(" ")
    if scheme.casefold() != "bearer" or not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="A valid bearer token is required.")
    return auth.authenticate(token)
