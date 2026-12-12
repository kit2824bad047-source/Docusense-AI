from fastapi import APIRouter, Depends, Header, HTTPException, Request, status

from app.api.dependencies import get_auth_store, get_current_user
from app.core.config import Settings, get_settings
from app.schemas.auth import AuthResponse, AuthUser, LoginRequest, RegisterRequest
from app.services.auth_store import AuthStore
from app.services.migration_service import LegacyOwnershipMigration

router = APIRouter(prefix="/auth", tags=["Authentication"])




@router.post("/register", response_model=AuthResponse, status_code=201)
def register(
    request: RegisterRequest,
    http_request: Request,
    settings: Settings = Depends(get_settings),
    auth: AuthStore = Depends(get_auth_store),
) -> AuthResponse:
    allowed, retry_after = auth.check_rate_limit(
        "register",
        http_request.client.host if http_request.client else "unknown",
        settings.AUTH_RATE_LIMIT_WINDOW_SECONDS,
        settings.AUTH_RATE_LIMIT_MAX_REQUESTS,
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many registration attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )
    result = auth.register(request.email, request.password, request.display_name)
    if result["first_user"]:
        LegacyOwnershipMigration(
            settings.UPLOAD_DIR,
            settings.CHROMA_PERSIST_DIR,
        ).migrate(result["user_id"])
    return AuthResponse(**auth.create_session(result["user_id"]))


@router.post("/login", response_model=AuthResponse)
def login(
    request: LoginRequest,
    http_request: Request,
    settings: Settings = Depends(get_settings),
    auth: AuthStore = Depends(get_auth_store),
) -> AuthResponse:
    allowed, retry_after = auth.check_rate_limit(
        "login",
        http_request.client.host if http_request.client else "unknown",
        settings.AUTH_RATE_LIMIT_WINDOW_SECONDS,
        settings.AUTH_RATE_LIMIT_MAX_REQUESTS,
    )
    if not allowed:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Too many login attempts. Try again later.",
            headers={"Retry-After": str(retry_after)},
        )
    return AuthResponse(**auth.login(request.email, request.password))


@router.post("/logout", status_code=204)
def logout(
    authorization: str | None = Header(default=None),
    auth: AuthStore = Depends(get_auth_store),
):
    if authorization:
        scheme, _, token = authorization.partition(" ")
        if scheme.casefold() == "bearer":
            auth.logout(token)
    return None


@router.post("/logout-all", status_code=204)
def logout_all(
    user: dict[str, str] = Depends(get_current_user),
    auth: AuthStore = Depends(get_auth_store),
) -> None:
    auth.revoke_all(user["id"])
    return None


@router.get("/me", response_model=AuthUser)
def me(user: dict[str, str] = Depends(get_current_user)) -> AuthUser:
    return AuthUser(id=user["id"], email=user["email"], display_name=user["display_name"])
