from __future__ import annotations

import sqlite3

from fastapi import APIRouter, HTTPException, status

from ..schemas import LoginRequest, RegisterRequest, TokenResponse
from ..security import create_access_token, hash_password, verify_password
from ..storage import storage

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(body: RegisterRequest) -> TokenResponse:
    try:
        user = storage.create_user(body.email, hash_password(body.password), body.display_name)
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered") from exc
    return TokenResponse(access_token=create_access_token(user["id"]), user=user)


@router.post("/login", response_model=TokenResponse)
def login(body: LoginRequest) -> TokenResponse:
    row = storage.get_user_by_email(body.email)
    if row is None or not verify_password(body.password, row["password_hash"]):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    user = storage.user_dict(row)
    return TokenResponse(access_token=create_access_token(user["id"]), user=user)

