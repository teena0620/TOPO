"""Modular INR fare calculator grounded in MMRTA & BEST notified tariffs."""

from __future__ import annotations

import math
from typing import Optional

from app.core.geo import is_south_mumbai_restriction
from app.models.entities import FareRule, MMRZone
from app.schemas.api import FareBreakdownItem, FareCalculateResponse, ProvenanceInfo


def calculate_fare(
    rule: FareRule,
    distance_km: float,
    is_night: bool = False,
    crosses_bmc_limit: bool = False,
    origin_zone: Optional[MMRZone] = None,
    destination_zone: Optional[MMRZone] = None,
) -> FareCalculateResponse:
    breakdown: list[FareBreakdownItem] = []
    warnings: list[str] = []
    permit_restricted = False

    if rule.agency.code == "MMRTA_AUTO":
        restricted, notice = is_south_mumbai_restriction(origin_zone, destination_zone)
        if restricted:
            permit_restricted = True
            if notice:
                warnings.append(notice)

    subtotal = 0.0
    if rule.pricing_model == "meter":
        base_dist = float(rule.base_distance_km or 1.5)
        base_fare = float(rule.base_fare_inr or 0.0)
        per_km = float(rule.per_km_rate_inr or 0.0)

        breakdown.append(
            FareBreakdownItem(
                label=f"Minimum fare (first {base_dist:.1f} km)",
                amount_inr=round(base_fare, 2),
            )
        )
        subtotal += base_fare

        if distance_km > base_dist:
            extra_km = distance_km - base_dist
            extra_cost = round(extra_km * per_km, 2)
            breakdown.append(
                FareBreakdownItem(
                    label=f"Additional {extra_km:.2f} km × ₹{per_km:.2f}/km",
                    amount_inr=extra_cost,
                )
            )
            subtotal += extra_cost

        if is_night and rule.night_surcharge_pct > 0:
            surcharge = round(subtotal * (rule.night_surcharge_pct / 100.0), 2)
            breakdown.append(
                FareBreakdownItem(
                    label=f"Night surcharge ({rule.night_surcharge_pct:.0f}%, 00:00–05:00 IST)",
                    amount_inr=surcharge,
                )
            )
            subtotal += surcharge

    elif rule.pricing_model == "distance_slab":
        slabs = sorted(rule.slabs, key=lambda s: s.max_km)
        if not slabs:
            raise ValueError(f"Distance-slab rule '{rule.rule_key}' has no configured slabs.")

        matched_slab = None
        for slab in slabs:
            if distance_km <= slab.max_km:
                matched_slab = slab
                break

        if matched_slab is not None:
            subtotal = float(matched_slab.fare_inr)
            breakdown.append(
                FareBreakdownItem(
                    label=f"Distance slab ({matched_slab.min_km:.0f}–{matched_slab.max_km:.0f} km)",
                    amount_inr=round(subtotal, 2),
                )
            )
        else:
            last_slab = slabs[-1]
            subtotal = float(last_slab.fare_inr)
            breakdown.append(
                FareBreakdownItem(
                    label=f"Base max slab (up to {last_slab.max_km:.0f} km)",
                    amount_inr=round(subtotal, 2),
                )
            )
            if rule.extra_slab_km and rule.extra_slab_fare_inr:
                beyond_km = distance_km - last_slab.max_km
                extra_blocks = math.ceil(beyond_km / rule.extra_slab_km)
                extra_cost = round(extra_blocks * rule.extra_slab_fare_inr, 2)
                breakdown.append(
                    FareBreakdownItem(
                        label=f"Extended distance ({extra_blocks} × {rule.extra_slab_km:.0f} km slab @ ₹{rule.extra_slab_fare_inr:.0f})",
                        amount_inr=extra_cost,
                    )
                )
                subtotal += extra_cost

        if crosses_bmc_limit and rule.inter_municipal_surcharge_inr > 0:
            surcharge = round(float(rule.inter_municipal_surcharge_inr), 2)
            breakdown.append(
                FareBreakdownItem(
                    label="Inter-municipal local surcharge (beyond BMC limits)",
                    amount_inr=surcharge,
                )
            )
            subtotal += surcharge

    else:
        raise ValueError(f"Unsupported pricing model '{rule.pricing_model}' for direct calculation.")

    total = round(subtotal, 2)
    return FareCalculateResponse(
        rule_key=rule.rule_key,
        agency_code=rule.agency.code,
        service_class=rule.service_class,
        distance_km=round(distance_km, 3),
        currency="INR",
        total_fare_inr=total,
        breakdown=breakdown,
        warnings=warnings,
        permit_restricted=permit_restricted,
        provenance=ProvenanceInfo(
            source_name=rule.source_name,
            verification_status=rule.verification_status,
            source_url=rule.source_url,
            effective_from=rule.effective_from,
        ),
    )
