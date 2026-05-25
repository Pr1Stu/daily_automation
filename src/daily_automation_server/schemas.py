from __future__ import annotations

from pydantic import BaseModel, EmailStr, Field


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6)
    display_name: str = ""


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: dict


class UserUpdate(BaseModel):
    display_name: str | None = None


class SourceCreate(BaseModel):
    name: str
    url: str
    type: str = "rss"
    category: str = ""
    enabled: bool = True


class SourceUpdate(BaseModel):
    name: str | None = None
    url: str | None = None
    type: str | None = None
    category: str | None = None
    enabled: bool | None = None


class SubscriptionCreate(BaseModel):
    source_id: int
    enabled: bool = True
    keywords: list[str] = []
    categories: list[str] = []
    notify_channels: list[str] = ["email"]


class SubscriptionUpdate(BaseModel):
    enabled: bool | None = None
    keywords: list[str] | None = None
    categories: list[str] | None = None
    notify_channels: list[str] | None = None

