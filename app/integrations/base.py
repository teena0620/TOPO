"""Shared provenance envelope for all TOPO integration services.

Ensures simulated, estimated, or static data is NEVER labelled as real-time.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Generic, Literal, Optional, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")

IntegrationDataStatus = Literal[
    "verified_live",
    "verified_official",
    "verified_notification",
    "derived_from_ingested_feed",
    "estimated_baseline",
    "sample_labelled",
    "unavailable",
    "api_required",
    "feed_required",
]


class IntegrationResult(BaseModel, Generic[T]):
    service: str
    provider: str
    data_status: IntegrationDataStatus
    is_realtime: bool = False
    confidence: Literal["high", "medium", "low"] = "low"
    data: Optional[T] = None
    disclaimer: str
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    metadata: dict[str, Any] = Field(default_factory=dict)
