"""Authentication endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_current_user
from app.core.config import Settings, get_settings
from app.core.security import AuthenticatedUser, create_access_token, verify_credentials
from app.schemas.auth import (
    AuthConfigResponse,
    LoginRequest,
    TokenResponse,
    UserInfoResponse,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.get("/config", response_model=AuthConfigResponse)
def auth_config(settings: Settings = Depends(get_settings)) -> AuthConfigResponse:
    return AuthConfigResponse(
        demo_login_enabled=settings.auth_demo_login_enabled,
        roles=["operator", "viewer"],
    )


@router.post("/login", response_model=TokenResponse)
def login(payload: LoginRequest, settings: Settings = Depends(get_settings)) -> TokenResponse:
    user = verify_credentials(payload.username, payload.password, settings=settings)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )
    token = create_access_token(user, settings=settings)
    return TokenResponse(
        access_token=token,
        expires_in_seconds=settings.auth_token_ttl_minutes * 60,
        username=user.username,
        role=user.role,
    )


@router.post("/demo-login", response_model=TokenResponse)
def demo_login(settings: Settings = Depends(get_settings)) -> TokenResponse:
    if not settings.auth_demo_login_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo login is disabled in this environment.",
        )
    user = AuthenticatedUser(username=settings.auth_operator_username, role="operator")
    token = create_access_token(user, settings=settings)
    return TokenResponse(
        access_token=token,
        expires_in_seconds=settings.auth_token_ttl_minutes * 60,
        username=user.username,
        role=user.role,
    )


@router.get("/me", response_model=UserInfoResponse)
def me(user: AuthenticatedUser = Depends(get_current_user)) -> UserInfoResponse:
    return UserInfoResponse(username=user.username, role=user.role)
