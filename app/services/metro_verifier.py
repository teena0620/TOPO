"""Dynamic Mumbai Metro operational status verifier.

Probes configured official authority URLs when ENABLE_LIVE_STATUS_PROBES=true
and logs every check to transit_line_status_log. Because MMRDA/MMMOCL publish
phased openings via notices rather than structured JSON APIs, status transitions
are NEVER guessed — they are flagged for audited confirmation via PATCH.
"""

from __future__ import annotations

from datetime import datetime, timezone

import httpx
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.entities import TransitLine, TransitLineStatusLog
from app.schemas.api import MetroStatusUpdateRequest, MetroVerifyResult


async def verify_metro_lines(db: Session, line_code: str | None = None) -> list[MetroVerifyResult]:
    settings = get_settings()
    query = db.query(TransitLine).filter_by(corridor_type="metro")
    if line_code:
        query = query.filter_by(line_code=line_code.upper())
    lines = query.order_by(TransitLine.line_code).all()

    results: list[MetroVerifyResult] = []
    now = datetime.now(timezone.utc)

    async with httpx.AsyncClient(
        timeout=settings.status_probe_timeout_seconds,
        follow_redirects=True,
        headers={"User-Agent": "Topo-StatusVerifier/0.1"},
    ) as client:
        for line in lines:
            probe_performed = False
            http_status: int | None = None
            outcome = "Live outbound probes disabled (set ENABLE_LIVE_STATUS_PROBES=true). Retaining audited registry status."

            if settings.enable_live_status_probes and line.source_url:
                probe_performed = True
                try:
                    resp = await client.get(line.source_url)
                    http_status = resp.status_code
                    if 200 <= resp.status_code < 400:
                        outcome = (
                            f"Official portal reachable (HTTP {resp.status_code}). "
                            "Manual/parser confirmation required before flipping phased line status."
                        )
                        line.last_verified_at = now
                    else:
                        outcome = f"Official portal returned HTTP {resp.status_code}; manual verification advised."
                except Exception as exc:  # noqa: BLE001
                    outcome = f"Probe failed ({type(exc).__name__}); retained previous status without guessing."

            db.add(
                TransitLineStatusLog(
                    line_id=line.id,
                    previous_status=line.operational_status,
                    new_status=line.operational_status,
                    status_detail=outcome,
                    probe_method="official_http_probe" if probe_performed else "probe_disabled_check",
                    source_url=line.source_url,
                    checked_at=now,
                )
            )
            results.append(
                MetroVerifyResult(
                    line_code=line.line_code,
                    name=line.name,
                    previous_status=line.operational_status,
                    current_status=line.operational_status,
                    probe_performed=probe_performed,
                    probe_outcome=outcome,
                    http_status=http_status,
                    source_url=line.source_url,
                    checked_at=now,
                )
            )

    db.commit()
    return results


def update_metro_line_status(
    db: Session, line_code: str, payload: MetroStatusUpdateRequest
) -> TransitLine | None:
    line = (
        db.query(TransitLine)
        .filter_by(line_code=line_code.upper(), corridor_type="metro")
        .first()
    )
    if not line:
        return None

    now = datetime.now(timezone.utc)
    previous = line.operational_status
    line.operational_status = payload.operational_status
    line.status_detail = payload.status_detail
    line.verification_status = "verified_official"
    line.last_verified_at = now
    if payload.source_url:
        line.source_url = payload.source_url

    db.add(
        TransitLineStatusLog(
            line_id=line.id,
            previous_status=previous,
            new_status=payload.operational_status,
            status_detail=f"[Verified by {payload.verified_by}] {payload.status_detail}",
            probe_method="admin_update",
            source_url=line.source_url,
            checked_at=now,
        )
    )
    db.commit()
    db.refresh(line)
    return line
