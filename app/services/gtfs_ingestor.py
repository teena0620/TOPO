"""Safe GTFS .zip and suburban railway station CSV ingestion pipeline."""

from __future__ import annotations

import csv
import hashlib
import io
import zipfile
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.geo import nearest_zone
from app.models.entities import (
    GTFSFeedImport,
    MMRZone,
    Stop,
    StopTime,
    TransitAgency,
    TransitLine,
    TransitTrip,
)

REQUIRED_GTFS_FILES = {"stops.txt", "routes.txt", "trips.txt", "stop_times.txt"}


def _parse_gtfs_time_to_sec(raw: str) -> int:
    parts = raw.strip().split(":")
    if len(parts) != 3:
        raise ValueError(f"Invalid GTFS time: {raw}")
    h, m, s = int(parts[0]), int(parts[1]), int(parts[2])
    return h * 3600 + m * 60 + s


def _safe_zip_members(zf: zipfile.ZipFile, max_uncompressed_bytes: int) -> dict[str, zipfile.ZipInfo]:
    total_size = 0
    mapping: dict[str, zipfile.ZipInfo] = {}
    for info in zf.infolist():
        name = info.filename.replace("\\", "/")
        if name.startswith("/") or ".." in name.split("/"):
            raise ValueError(f"Unsafe archive path detected: {info.filename}")
        total_size += info.file_size
        if total_size > max_uncompressed_bytes:
            raise ValueError("GTFS archive exceeds maximum allowed uncompressed size.")
        basename = name.split("/")[-1]
        if basename and basename.endswith(".txt"):
            mapping[basename] = info
    return mapping


def ingest_gtfs_zip(
    db: Session,
    agency_code: str,
    filename: str,
    content: bytes,
    imported_by: str = "operator",
) -> GTFSFeedImport:
    settings = get_settings()
    checksum = hashlib.sha256(content).hexdigest()
    agency = db.query(TransitAgency).filter_by(code=agency_code.upper()).first()
    if not agency:
        raise ValueError(f"Unknown agency_code '{agency_code}'.")

    max_bytes = settings.max_gtfs_upload_mb * 1024 * 1024
    if len(content) > max_bytes:
        raise ValueError(f"Upload exceeds {settings.max_gtfs_upload_mb} MB limit.")

    zones = db.query(MMRZone).all()
    report: dict[str, Any] = {"warnings": [], "errors": []}

    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            members = _safe_zip_members(zf, settings.max_gtfs_uncompressed_mb * 1024 * 1024)
            missing = sorted(REQUIRED_GTFS_FILES - set(members.keys()))
            if missing:
                report["errors"].append(f"Missing required GTFS files: {', '.join(missing)}")
                rec = GTFSFeedImport(
                    agency_id=agency.id,
                    feed_type="gtfs_zip",
                    filename=filename,
                    checksum_sha256=checksum,
                    status="rejected",
                    validation_report=report,
                    imported_by=imported_by,
                )
                db.add(rec)
                db.commit()
                db.refresh(rec)
                return rec

            def read_rows(key: str) -> list[dict[str, str]]:
                with zf.open(members[key]) as fh:
                    text = io.TextIOWrapper(fh, encoding="utf-8-sig", newline="")
                    return list(csv.DictReader(text))

            # 1. Stops
            stop_rows = read_rows("stops.txt")
            stop_id_map: dict[str, int] = {}
            stops_imported = 0
            for row in stop_rows:
                ext_id = (row.get("stop_id") or "").strip()
                name = (row.get("stop_name") or "").strip()
                if not ext_id or not name:
                    continue
                lat = float(row["stop_lat"])
                lon = float(row["stop_lon"])
                existing = (
                    db.query(Stop)
                    .filter_by(agency_id=agency.id, external_stop_id=ext_id)
                    .first()
                )
                if existing:
                    stop_id_map[ext_id] = existing.id
                    continue
                zone = nearest_zone(lat, lon, zones) if zones else None
                stop = Stop(
                    agency_id=agency.id,
                    mmr_zone_id=zone.id if zone else None,
                    external_stop_id=ext_id,
                    station_code=(row.get("stop_code") or "").strip() or None,
                    name=name,
                    stop_type="bus_stop" if agency.primary_mode == "bus" else "rail_station",
                    lat=lat,
                    lon=lon,
                )
                db.add(stop)
                db.flush()
                stop_id_map[ext_id] = stop.id
                stops_imported += 1

            # 2. Routes -> TransitLine
            route_rows = read_rows("routes.txt")
            route_id_map: dict[str, int] = {}
            routes_imported = 0
            for row in route_rows:
                ext_route_id = (row.get("route_id") or "").strip()
                if not ext_route_id:
                    continue
                line_code = f"{agency.code}_{ext_route_id}"[:40]
                existing_line = db.query(TransitLine).filter_by(line_code=line_code).first()
                if existing_line:
                    route_id_map[ext_route_id] = existing_line.id
                    continue
                label = (row.get("route_long_name") or row.get("route_short_name") or ext_route_id).strip()
                color = (row.get("route_color") or "").strip()
                line = TransitLine(
                    agency_id=agency.id,
                    line_code=line_code,
                    name=label[:180],
                    corridor_type=agency.primary_mode,
                    termini_summary=(row.get("route_short_name") or "").strip() or None,
                    color_hex=f"#{color}" if color else None,
                    operational_status="fully_operational",
                    status_detail=f"Imported from GTFS feed '{filename}'.",
                    verification_status="derived_from_ingested_feed",
                )
                db.add(line)
                db.flush()
                route_id_map[ext_route_id] = line.id
                routes_imported += 1

            # 3. Trips
            trip_rows = read_rows("trips.txt")
            trip_id_map: dict[str, int] = {}
            trips_imported = 0
            for row in trip_rows:
                ext_trip_id = (row.get("trip_id") or "").strip()
                ext_route_id = (row.get("route_id") or "").strip()
                line_id = route_id_map.get(ext_route_id)
                if not ext_trip_id or not line_id:
                    continue
                existing_trip = (
                    db.query(TransitTrip)
                    .filter_by(line_id=line_id, external_trip_id=ext_trip_id)
                    .first()
                )
                if existing_trip:
                    trip_id_map[ext_trip_id] = existing_trip.id
                    continue
                trip = TransitTrip(
                    line_id=line_id,
                    external_trip_id=ext_trip_id,
                    service_id=(row.get("service_id") or "default").strip(),
                    direction_id=int(row.get("direction_id") or 0),
                    headsign=(row.get("trip_headsign") or "").strip() or None,
                )
                db.add(trip)
                db.flush()
                trip_id_map[ext_trip_id] = trip.id
                trips_imported += 1

            # 4. Stop Times
            stop_time_rows = read_rows("stop_times.txt")
            stop_times_imported = 0
            for row in stop_time_rows:
                trip_pk = trip_id_map.get((row.get("trip_id") or "").strip())
                stop_pk = stop_id_map.get((row.get("stop_id") or "").strip())
                if not trip_pk or not stop_pk:
                    continue
                arr_raw = row.get("arrival_time") or ""
                dep_raw = row.get("departure_time") or ""
                if not arr_raw or not dep_raw:
                    continue
                db.add(
                    StopTime(
                        trip_id=trip_pk,
                        stop_id=stop_pk,
                        stop_sequence=int(row.get("stop_sequence") or 0),
                        arrival_sec=_parse_gtfs_time_to_sec(arr_raw),
                        departure_sec=_parse_gtfs_time_to_sec(dep_raw),
                    )
                )
                stop_times_imported += 1

            agency.data_status = "derived_from_ingested_feed"
            report["files_found"] = sorted(members.keys())
            rec = GTFSFeedImport(
                agency_id=agency.id,
                feed_type="gtfs_zip",
                filename=filename,
                checksum_sha256=checksum,
                status="imported",
                stops_imported=stops_imported,
                routes_imported=routes_imported,
                trips_imported=trips_imported,
                stop_times_imported=stop_times_imported,
                validation_report=report,
                imported_by=imported_by,
            )
            db.add(rec)
            db.commit()
            db.refresh(rec)
            return rec
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        report["errors"].append(str(exc))
        rec = GTFSFeedImport(
            agency_id=agency.id,
            feed_type="gtfs_zip",
            filename=filename,
            checksum_sha256=checksum,
            status="failed",
            validation_report=report,
            imported_by=imported_by,
        )
        db.add(rec)
        db.commit()
        db.refresh(rec)
        return rec


def ingest_rail_stops_csv(
    db: Session,
    agency_code: str,
    filename: str,
    content: bytes,
    imported_by: str = "operator",
) -> GTFSFeedImport:
    """Imports verified suburban rail stations from CSV.

    Required columns: external_stop_id,name,lat,lon
    Optional columns: station_code,zone_code
    """
    checksum = hashlib.sha256(content).hexdigest()
    agency = db.query(TransitAgency).filter_by(code=agency_code.upper()).first()
    if not agency:
        raise ValueError(f"Unknown agency_code '{agency_code}'.")

    zones_by_code = {z.code: z for z in db.query(MMRZone).all()}
    zones_list = list(zones_by_code.values())
    report: dict[str, Any] = {"warnings": [], "errors": []}

    try:
        text = io.StringIO(content.decode("utf-8-sig"))
        reader = csv.DictReader(text)
        required = {"external_stop_id", "name", "lat", "lon"}
        if not reader.fieldnames or not required.issubset(set(reader.fieldnames)):
            report["errors"].append(f"CSV must contain columns: {', '.join(sorted(required))}")
            rec = GTFSFeedImport(
                agency_id=agency.id,
                feed_type="rail_stops_csv",
                filename=filename,
                checksum_sha256=checksum,
                status="rejected",
                validation_report=report,
                imported_by=imported_by,
            )
            db.add(rec)
            db.commit()
            db.refresh(rec)
            return rec

        imported = 0
        for row in reader:
            ext_id = row["external_stop_id"].strip()
            name = row["name"].strip()
            lat = float(row["lat"])
            lon = float(row["lon"])
            if not ext_id or not name:
                continue
            existing = (
                db.query(Stop).filter_by(agency_id=agency.id, external_stop_id=ext_id).first()
            )
            if existing:
                continue
            zone_code = (row.get("zone_code") or "").strip()
            zone = zones_by_code.get(zone_code) or nearest_zone(lat, lon, zones_list)
            db.add(
                Stop(
                    agency_id=agency.id,
                    mmr_zone_id=zone.id if zone else None,
                    external_stop_id=ext_id,
                    station_code=(row.get("station_code") or "").strip() or None,
                    name=name,
                    stop_type="rail_station",
                    lat=lat,
                    lon=lon,
                )
            )
            imported += 1

        rec = GTFSFeedImport(
            agency_id=agency.id,
            feed_type="rail_stops_csv",
            filename=filename,
            checksum_sha256=checksum,
            status="imported",
            stops_imported=imported,
            validation_report=report,
            imported_by=imported_by,
        )
        db.add(rec)
        db.commit()
        db.refresh(rec)
        return rec
    except Exception as exc:  # noqa: BLE001
        db.rollback()
        report["errors"].append(str(exc))
        rec = GTFSFeedImport(
            agency_id=agency.id,
            feed_type="rail_stops_csv",
            filename=filename,
            checksum_sha256=checksum,
            status="failed",
            validation_report=report,
            imported_by=imported_by,
        )
        db.add(rec)
        db.commit()
        db.refresh(rec)
        return rec
