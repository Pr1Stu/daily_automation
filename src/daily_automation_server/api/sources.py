from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from ..dependencies import get_current_user
from ..schemas import SourceCreate, SourceUpdate
from ..storage import storage

router = APIRouter(prefix="/sources", tags=["sources"])


@router.get("")
def list_sources(include_disabled: bool = False) -> list[dict]:
    return storage.list_sources(include_disabled=include_disabled)


@router.post("", status_code=201)
def create_source(body: SourceCreate, current_user: dict = Depends(get_current_user)) -> dict:
    return storage.create_source(body.model_dump(), user_id=current_user["id"])


@router.patch("/{source_id}")
def update_source(source_id: int, body: SourceUpdate, current_user: dict = Depends(get_current_user)) -> dict:
    source = storage.update_source(source_id, body.model_dump(exclude_unset=True))
    if source is None:
        raise HTTPException(status_code=404, detail="Source not found")
    return source

