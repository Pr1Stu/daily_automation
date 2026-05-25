from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from ..dependencies import get_current_user
from ..schemas import UserUpdate
from ..storage import storage

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me")
def get_me(current_user: dict = Depends(get_current_user)) -> dict:
    return current_user


@router.patch("/me")
def update_me(body: UserUpdate, current_user: dict = Depends(get_current_user)) -> dict:
    user = storage.update_user(current_user["id"], display_name=body.display_name)
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user

