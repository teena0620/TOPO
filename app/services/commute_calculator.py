"""Monthly & daily Mumbai commute expenditure calculator (INR)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.core.geo import haversine_km, is_cross_municipal_mumbai_trip, is_south_mumbai_restriction
from app.models.entities import FareRule, MMRZone
from app.services.fare_engine import calculate_fare
from app.services.location_search import resolve_location

WEEKS_PER_MONTH = 4.33

MODE_TO_RULE: dict[str, str] = {
    "auto_rickshaw": "mmrta_auto",
    "kaali_peeli_non_ac": "mmrta_taxi_non_ac",
    "kaali_peeli_ac": "mmrta_taxi_ac",
    "bus_non_ac": "best_non_ac",
    "bus_ac": "best_ac",
}

CommuteMode = Literal[
    "local_train",
    "metro",
    "bus_non_ac",
    "bus_ac",
    "auto_rickshaw",
    "kaali_peeli_non_ac",
    "kaali_peeli_ac",
    "app_cab",
    "walk",
]


class WeeklyJourneyInput(BaseModel):
    label: str = Field(default="Commute leg", max_length=120)
    origin: str = Field(..., min_length=1, max_length=200)
    destination: str = Field(..., min_length=1, max_length=200)
    mode: CommuteMode
    trips_per_week: int = Field(..., ge=1, le=40)
    distance_km: Optional[float] = Field(default=None, gt=0, le=150)
    is_night: bool = False
    custom_fare_per_trip_inr: Optional[float] = Field(default=None, ge=0, le=5000)


class MonthlyCalculateRequest(BaseModel):
    journeys: list[WeeklyJourneyInput] = Field(..., min_length=1, max_length=20)
    working_days_per_week: int = Field(default=5, ge=1, le=7)


class JourneyCostBreakdown(BaseModel):
    label: str
    origin: str
    destination: str
    mode: str
    trips_per_week: int
    distance_km: Optional[float] = None
    fare_per_trip_inr: Optional[float] = None
    weekly_cost_inr: Optional[float] = None
    monthly_cost_inr: Optional[float] = None
    daily_avg_inr: Optional[float] = None
    fare_source: str
    warnings: list[str] = Field(default_factory=list)


class MonthlyCalculateResponse(BaseModel):
    currency: str = "INR"
    weeks_per_month: float = WEEKS_PER_MONTH
    working_days_per_week: int
    total_weekly_inr: float
    total_monthly_inr: float
    total_daily_avg_inr: float
    total_annual_inr: float
    by_mode_monthly_inr: dict[str, float]
    unpriced_entries: list[str]
    items: list[JourneyCostBreakdown]
    disclaimer: str


def calculate_monthly_commute(db: Session, payload: MonthlyCalculateRequest) -> MonthlyCalculateResponse:
    zones_by_code = {z.code: z for z in db.query(MMRZone).all()}
    rules = {r.rule_key: r for r in db.query(FareRule).all()}

    items: list[JourneyCostBreakdown] = []
    by_mode: dict[str, float] = {}
    unpriced: list[str] = []
    total_weekly = 0.0

    for j in payload.journeys:
        warnings: list[str] = []
        o_loc = resolve_location(db, j.origin)
        d_loc = resolve_location(db, j.destination)
        o_zone = zones_by_code.get(o_loc.zone_code) if (o_loc and o_loc.zone_code) else None
        d_zone = zones_by_code.get(d_loc.zone_code) if (d_loc and d_loc.zone_code) else None

        dist_km = j.distance_km
        used_geodesic = False
        if dist_km is None and o_loc and d_loc:
            dist_km = haversine_km(o_loc.lat, o_loc.lon, d_loc.lat, d_loc.lon)
            used_geodesic = True
            warnings.append("Using straight-line hub distance; enter actual route km for exact meter/slab fare.")

        crosses_bmc = is_cross_municipal_mumbai_trip(o_zone, d_zone)
        fare_trip: float | None = None
        fare_source = "unavailable"

        if j.custom_fare_per_trip_inr is not None:
            fare_trip = round(j.custom_fare_per_trip_inr, 2)
            fare_source = "user_supplied_fare"
        elif j.mode == "walk":
            fare_trip = 0.0
            fare_source = "verified_zero_fare"
        elif j.mode in MODE_TO_RULE:
            if j.mode == "auto_rickshaw":
                restricted, notice = is_south_mumbai_restriction(o_zone, d_zone)
                if restricted:
                    warnings.append(notice or "Auto-rickshaws restricted in South/Central Mumbai.")
            rule = rules.get(MODE_TO_RULE[j.mode])
            if rule and dist_km is not None:
                res = calculate_fare(rule, dist_km, is_night=j.is_night, crosses_bmc_limit=crosses_bmc, origin_zone=o_zone, destination_zone=d_zone)
                fare_trip = res.total_fare_inr
                fare_source = "verified_tariff_geodesic" if used_geodesic else "verified_notification"
            else:
                fare_source = "distance_required"
                warnings.append("Could not resolve distance; supply distance_km or custom fare.")
        else:
            fare_source = "requires_custom_fare"
            warnings.append(
                f"Official {j.mode} ticket/pass fare matrix is not imported — enter your actual ticket fare per trip to include it in the INR total."
            )

        if fare_trip is None:
            unpriced.append(f"{j.label} ({j.mode})")
            items.append(
                JourneyCostBreakdown(
                    label=j.label,
                    origin=j.origin,
                    destination=j.destination,
                    mode=j.mode,
                    trips_per_week=j.trips_per_week,
                    distance_km=dist_km,
                    fare_per_trip_inr=None,
                    weekly_cost_inr=None,
                    monthly_cost_inr=None,
                    daily_avg_inr=None,
                    fare_source=fare_source,
                    warnings=warnings,
                )
            )
            continue

        weekly = round(fare_trip * j.trips_per_week, 2)
        monthly = round(weekly * WEEKS_PER_MONTH, 2)
        daily = round(weekly / payload.working_days_per_week, 2)

        total_weekly += weekly
        by_mode[j.mode] = round(by_mode.get(j.mode, 0.0) + monthly, 2)

        items.append(
            JourneyCostBreakdown(
                label=j.label,
                origin=j.origin,
                destination=j.destination,
                mode=j.mode,
                trips_per_week=j.trips_per_week,
                distance_km=dist_km,
                fare_per_trip_inr=fare_trip,
                weekly_cost_inr=weekly,
                monthly_cost_inr=monthly,
                daily_avg_inr=daily,
                fare_source=fare_source,
                warnings=warnings,
            )
        )

    total_weekly = round(total_weekly, 2)
    total_monthly = round(total_weekly * WEEKS_PER_MONTH, 2)
    total_daily = round(total_weekly / payload.working_days_per_week, 2)
    total_annual = round(total_weekly * 52, 2)

    return MonthlyCalculateResponse(
        working_days_per_week=payload.working_days_per_week,
        total_weekly_inr=total_weekly,
        total_monthly_inr=total_monthly,
        total_daily_avg_inr=total_daily,
        total_annual_inr=total_annual,
        by_mode_monthly_inr=by_mode,
        unpriced_entries=unpriced,
        items=items,
        disclaimer=(
            "Uses verified MMRTA/BEST tariffs and user-supplied ticket fares only (no random train/metro/cab prices). "
            "Monthly figures multiply weekly expenditure by 4.33 weeks."
        ),
    )
