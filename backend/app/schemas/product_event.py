"""Shared feedback payload for HTTP and onboarding workflows."""
from typing import Any

from pydantic import BaseModel, Field


class EventRequest(BaseModel):
  event_type: str
  client_event_id: str | None = Field(default=None, pattern=r'^[A-Za-z0-9_-]{8,80}$')
  product_id: str | None = None
  outfit_id: str | None = None
  meta: dict[str, Any] | None = None
