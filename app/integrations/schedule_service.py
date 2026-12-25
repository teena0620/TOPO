"""Modular Schedule Service querying real ingested GTFS `stop_times`."""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session, aliased

from app.integrations.base import IntegrationResult
from app.models.entities import Stop, StopTime, TransitAgency, TransitTrip


class ScheduleService:
    def next_departures(
        self,
        db: Session,
        operator_code: str,
        from_stop: str,
        to_stop: str,
        after_time: str = "09:00",
        limit: int = 5,
    ) -> IntegrationResult[list[dict[str, Any]]]:
        agency = db.query(TransitAgency).filter_by(code=operator_code.upper()).first()
        if not agency:
            return IntegrationResult(
                service="schedule",
                provider="topo_gtfs_store",
                data_status="unavailable",
                is_realtime=False,
                confidence="low",
                data=[],
                disclaimer=f"Unknown operator code '{operator_code}'.",
            )

        try:
            parts = after_time.split(":")
            dep_sec = int(parts[0]) * 3600 + (int(parts[1]) * 60 if len(parts) > 1 else 0)
        except ValueError:
            dep_sec = 9 * 3600

        from_ids = [r[0] for r in db.query(Stop.id).filter(Stop.agency_id == agency.id, Stop.name.ilike(f"%{from_stop}%")).all()]
        to_ids = [r[0] for r in db.query(Stop.id).filter(Stop.agency_id == agency.id, Stop.name.ilike(f"%{to_stop}%")).all()]
        if not from_ids or not to_ids:
            return IntegrationResult(
                service="schedule",
                provider="topo_gtfs_store",
                data_status="feed_required",
                is_realtime=False,
                confidence="low",
                data=[],
                disclaimer=f"No ingested GTFS stops matching '{from_stop}' → '{to_stop}' for {agency.code}. Upload verified GTFS via /api/v1/ingestion/gtfs.",
            )

        st_to = aliased(StopTime)
        rows = (
            db.query(StopTime.departure_sec, st_to.arrival_sec, TransitTrip.headsign, TransitTrip.external_trip_id)
            .join(st_to, StopTime.trip_id == st_to.trip_id)
            .join(TransitTrip, TransitTrip.id == StopTime.trip_id)
            .filter(
                StopTime.stop_id.in_(from_ids),
                st_to.stop_id.in_(to_ids),
                st_to.stop_sequence > StopTime.stop_sequence,
                StopTime.departure_sec >= dep_sec,
            )
            .order_by(StopTime.departure_sec.asc())
            .limit(limit)
            .all()
        )
        if not rows:
            return IntegrationResult(
                service="schedule",
                provider="topo_gtfs_store",
                data_status="feed_required",
                is_realtime=False,
                confidence="low",
                data=[],
                disclaimer=f"Stops exist for {agency.code}, but no trips depart after {after_time} IST in the imported feed.",
            )

        def fmt(sec: int) -> str:
            h, rem = divmod(sec, 3600)
            return f"{h % 24:02d}:{rem // 60:02d}"

        departures = [
            {
                "trip_id": tid,
                "headsign": hs,
                "departure_ist": fmt(d),
                "arrival_ist": fmt(a),
                "duration_min": round(max(0.0, (a - d) / 60.0), 1),
            }
            for d, a, hs, tid in rows
        ]
        return IntegrationResult(
            service="schedule",
            provider="topo_gtfs_store",
            data_status="derived_from_ingested_feed",
            is_realtime=False,
            confidence="high",
            data=departures,
            disclaimer=f"Static schedule departures derived from imported {agency.code} GTFS feed (not live GPS tracking).",
        )
