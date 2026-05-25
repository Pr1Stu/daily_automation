from __future__ import annotations

import sqlite3

from fastapi import APIRouter, Depends, HTTPException, status

from ..dependencies import get_current_user
from ..schemas import SubscriptionCreate, SubscriptionUpdate
from ..storage import storage

router = APIRouter(prefix="/subscriptions", tags=["subscriptions"])


@router.get("")
def list_subscriptions(current_user: dict = Depends(get_current_user)) -> list[dict]:
    return storage.list_subscriptions(current_user["id"])


@router.post("", status_code=status.HTTP_201_CREATED)
def create_subscription(body: SubscriptionCreate, current_user: dict = Depends(get_current_user)) -> dict:
    try:
        return storage.create_subscription(current_user["id"], body.model_dump())
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="Source not found") from exc
    except sqlite3.IntegrityError as exc:
        raise HTTPException(status_code=409, detail="Already subscribed to this source") from exc


@router.patch("/{subscription_id}")
def update_subscription(subscription_id: int, body: SubscriptionUpdate, current_user: dict = Depends(get_current_user)) -> dict:
    subscription = storage.update_subscription(current_user["id"], subscription_id, body.model_dump(exclude_unset=True))
    if subscription is None:
        raise HTTPException(status_code=404, detail="Subscription not found")
    return subscription


@router.delete("/{subscription_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_subscription(subscription_id: int, current_user: dict = Depends(get_current_user)) -> None:
    if not storage.delete_subscription(current_user["id"], subscription_id):
        raise HTTPException(status_code=404, detail="Subscription not found")

