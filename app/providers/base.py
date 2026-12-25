"""Abstract provider adapter interface for pluggable MMR transit systems."""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional

from sqlalchemy.orm import Session

from app.models.entities import MMRZone
from app.schemas.api import ModeComparisonOption


@dataclass
class JourneyContext:
    db: Session
    origin_zone: Optional[MMRZone]
    destination_zone: Optional[MMRZone]
    distance_km: Optional[float]
    distance_basis: str  # user_supplied_route_distance | geodesic_straight_line | unavailable
    is_night: bool
    crosses_bmc_limit: bool
    auto_restricted: bool
    auto_restriction_notice: Optional[str]


@dataclass
class ProviderHealth:
    runtime_ready: bool
    missing_requirements: list[str] = field(default_factory=list)


class TransitProviderAdapter(ABC):
    provider_code: str
    provider_name: str
    mode: str
    integration_type: str

    @abstractmethod
    def health(self, db: Session) -> ProviderHealth:
        raise NotImplementedError

    @abstractmethod
    async def evaluate(self, ctx: JourneyContext) -> list[ModeComparisonOption]:
        raise NotImplementedError
