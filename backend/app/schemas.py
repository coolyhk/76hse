from __future__ import annotations

from pydantic import BaseModel, Field


class SyncTriggerRequest(BaseModel):
    sources: list[str] = Field(
        default_factory=lambda: ["all"],
        description="List of scraper sources ('all' or subset of centanet, 28hse, midland, ricacorp)",
    )


class SyncTriggerResponse(BaseModel):
    accepted: bool
    message: str
    queued_sources: list[str]
