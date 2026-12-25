"""GTFS .zip and suburban rail CSV ingestion endpoints with audit history."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.entities import GTFSFeedImport, TransitAgency
from app.schemas.api import FeedImportOut
from app.services.gtfs_ingestor import ingest_gtfs_zip, ingest_rail_stops_csv

router = APIRouter(prefix="/ingestion", tags=["ingestion"])


def _import_out(rec: GTFSFeedImport, agencies: dict[int, str]) -> FeedImportOut:
    return FeedImportOut(
        id=rec.id,
        agency_code=agencies.get(rec.agency_id) if rec.agency_id else None,
        feed_type=rec.feed_type,
        filename=rec.filename,
        checksum_sha256=rec.checksum_sha256,
        status=rec.status,
        stops_imported=rec.stops_imported,
        routes_imported=rec.routes_imported,
        trips_imported=rec.trips_imported,
        stop_times_imported=rec.stop_times_imported,
        validation_report=rec.validation_report or {},
        imported_by=rec.imported_by,
        imported_at=rec.imported_at,
    )


@router.post("/gtfs", response_model=FeedImportOut)
async def upload_gtfs_feed(
    agency_code: str = Form(..., description="BEST, NMMT, TMT, KDMT, MBMT, VVMT, UMT, WR, CR, HR, TH, or MMMOCL"),
    imported_by: str = Form(default="operator"),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> FeedImportOut:
    if not file.filename or not file.filename.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="GTFS upload must be a .zip file.")
    content = await file.read()
    try:
        rec = ingest_gtfs_zip(
            db=db,
            agency_code=agency_code,
            filename=file.filename,
            content=content,
            imported_by=imported_by,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    agencies = {a.id: a.code for a in db.query(TransitAgency).all()}
    return _import_out(rec, agencies)


@router.post("/rail-stops", response_model=FeedImportOut)
async def upload_rail_stops_csv(
    agency_code: str = Form(..., description="WR, CR, HR, TH, or MMMOCL"),
    imported_by: str = Form(default="operator"),
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
) -> FeedImportOut:
    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(status_code=400, detail="Rail station upload must be a .csv file.")
    content = await file.read()
    try:
        rec = ingest_rail_stops_csv(
            db=db,
            agency_code=agency_code,
            filename=file.filename,
            content=content,
            imported_by=imported_by,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    agencies = {a.id: a.code for a in db.query(TransitAgency).all()}
    return _import_out(rec, agencies)


@router.get("/history", response_model=list[FeedImportOut])
def ingestion_history(db: Session = Depends(get_db)) -> list[FeedImportOut]:
    records = db.query(GTFSFeedImport).order_by(GTFSFeedImport.imported_at.desc()).limit(50).all()
    agencies = {a.id: a.code for a in db.query(TransitAgency).all()}
    return [_import_out(r, agencies) for r in records]
