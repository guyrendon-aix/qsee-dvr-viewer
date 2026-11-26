"""HTTP API for the motion screenshot library.

Built by a factory (like playback.py) so the store and auth dependencies are
injected from app.main instead of importing it back.
"""
from __future__ import annotations

import re
from typing import Callable, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.events import EVENT_ID_RE

DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
NO_CACHE = {"Cache-Control": "no-store, no-cache, must-revalidate", "Pragma": "no-cache"}


class DeleteEventsBody(BaseModel):
    ids: list[str] = Field(default_factory=list, max_length=1000)


def create_router(get_store: Callable, require_user: Callable, require_admin: Callable) -> APIRouter:
    router = APIRouter(prefix="/api/events", tags=["events"])

    @router.get("/ids")
    def list_event_ids(channel: Optional[int] = Query(None, ge=1, le=8),
                       date: Optional[str] = Query(None, description="YYYY-MM-DD"),
                       _: object = Depends(require_user)):
        if date is not None and not DATE_RE.match(date):
            raise HTTPException(422, "date must be in YYYY-MM-DD format")
        _, rows = get_store().list(channel, date, limit=100000, offset=0)
        return {"ids": [r["id"] for r in rows]}

    @router.delete("")
    def delete_events(body: DeleteEventsBody, _: object = Depends(require_admin)):
        if any(not EVENT_ID_RE.match(event_id) for event_id in body.ids):
            raise HTTPException(422, "Invalid event id")
        return {"deleted": get_store().delete_many(body.ids)}

    @router.get("")
    def list_events(channel: Optional[int] = Query(None, ge=1, le=8),
                    date: Optional[str] = Query(None, description="YYYY-MM-DD"),
                    limit: int = Query(24, ge=1, le=200), offset: int = Query(0, ge=0),
                    _: object = Depends(require_user)):
        if date is not None and not DATE_RE.match(date):
            raise HTTPException(422, "date must be in YYYY-MM-DD format")
        total, rows = get_store().list(channel, date, limit, offset)
        return {"total": total, "events": rows}

    @router.get("/{event_id}/image")
    def event_image(event_id: str, _: object = Depends(require_user)):
        if not EVENT_ID_RE.match(event_id):
            raise HTTPException(404, "Event not found")
        path = get_store().image_path(event_id)
        if path is None:
            raise HTTPException(404, "Event not found")
        return Response(path.read_bytes(), media_type="image/jpeg", headers=NO_CACHE)

    @router.delete("/{event_id}")
    def delete_event(event_id: str, _: object = Depends(require_admin)):
        if not EVENT_ID_RE.match(event_id):
            raise HTTPException(404, "Event not found")
        if not get_store().delete(event_id):
            raise HTTPException(404, "Event not found")
        return {"ok": True}

    return router
