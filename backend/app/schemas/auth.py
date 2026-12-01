"""Authentication schemas."""

from __future__ import annotations

from pydantic import BaseModel, Field


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=1, max_length=128)


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in_seconds: int
    username: str
    role: str


class AuthConfigResponse(BaseModel):
    demo_login_enabled: bool
    roles: list[str]


class UserInfoResponse(BaseModel):
    username: str
    role: str
