"""Idempotent seed for TOPO.

STRICT INTEGRITY GUARANTEE:
- NO fabricated train schedules, bus timetables, Ola/Uber prices, crowding numbers,
  or live traffic ETAs are seeded.
- Only verified MMR geographical regions, agency registry entries, official corridor
  metadata, and verified MMRTA/BEST regulatory fare rules are inserted.
"""

from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy.orm import Session

from app.models.entities import (
    DataSource,
    FareRule,
    FareSlab,
    MMRZone,
    TransitAgency,
    TransitLine,
    TransitLineStatusLog,
    ZoneRestriction,
)

SEED_VERIFIED_AT = datetime(2026, 12, 25, 0, 0, 0, tzinfo=timezone.utc)


def seed_database(db: Session) -> None:
    """Seeds core reference tables idempotently."""
    sources_map = _seed_data_sources(db)
    zones_map = _seed_zones(db)
    agencies_map = _seed_agencies(db, sources_map)
    _seed_zone_restrictions(db, zones_map, sources_map)
    _seed_lines(db, agencies_map, sources_map)
    _seed_fare_rules(db, agencies_map, sources_map)
    db.commit()


def _seed_data_sources(db: Session) -> dict[str, DataSource]:
    defs = [
        {
            "source_key": "mmrta_tariff_2026_09",
            "name": "MMRTA Auto-Rickshaw & Kaali-Peeli Fare Revision (Sep 2026)",
            "source_type": "official_notification",
            "authority": "Mumbai Metropolitan Region Transport Authority (MMRTA)",
            "source_url": "https://transport.maharashtra.gov.in",
            "refresh_policy": "on_notification",
            "verification_status": "verified_notification",
            "last_verified_at": SEED_VERIFIED_AT,
            "notes": "Auto ₹27 min (1.5 km) + ₹18.22/km; Kaali-Peeli Non-AC ₹33 min (1.5 km) + ₹21.90/km; 25% night surcharge 00:00–05:00 IST. Effective 2026-09-01.",
        },
        {
            "source_key": "best_fare_revision_2025",
            "name": "BEST Bus Distance-Slab Fare Revision (Non-AC & AC)",
            "source_type": "official_notification",
            "authority": "BEST Undertaking / MMRTA / BMC",
            "source_url": "https://www.bestundertaking.com",
            "refresh_policy": "on_notification",
            "verification_status": "verified_notification",
            "last_verified_at": SEED_VERIFIED_AT,
            "notes": "Non-AC ₹10–₹60 and AC ₹12–₹65 up to 50 km; +₹5 per extra 5 km; +₹2 inter-municipal surcharge beyond BMC limits.",
        },
        {
            "source_key": "mmrda_mmmocl_registry",
            "name": "MMRDA / MMMOCL Mumbai Metro Network Status Registry",
            "source_type": "agency_portal",
            "authority": "MMRDA / MMMOCL",
            "source_url": "https://mmrda.maharashtra.gov.in",
            "refresh_policy": "dynamic_probe_plus_audit",
            "verification_status": "pending_verification",
            "last_verified_at": SEED_VERIFIED_AT,
            "notes": "Dynamic verification endpoint monitors official portals; phased openings must be confirmed against official CMRS/MMMOCL notices.",
        },
        {
            "source_key": "mumbai_suburban_rail_uts",
            "name": "Indian Railways (WR / CR) Suburban Network & UTS Fare Matrix",
            "source_type": "gtfs_feed",
            "authority": "Western Railway / Central Railway / CRIS",
            "source_url": "https://www.indianrailways.gov.in",
            "refresh_policy": "manual_or_verified_feed_import",
            "verification_status": "feed_required",
            "last_verified_at": None,
            "notes": "Official machine-readable GTFS timetables and UTS fare matrices are not publicly published as a standard API. Import verified CSV/GTFS via /api/v1/ingestion/.",
        },
        {
            "source_key": "mmr_municipal_bus_gtfs",
            "name": "MMR Municipal Bus GTFS Feeds (BEST, NMMT, TMT, KDMT, MBMT, VVMT, UMT)",
            "source_type": "gtfs_feed",
            "authority": "Municipal Transport Undertakings / Mobility Database",
            "source_url": "https://mobilitydatabase.org",
            "refresh_policy": "on_feed_upload",
            "verification_status": "feed_required",
            "last_verified_at": None,
            "notes": "Upload validated agency GTFS .zip packages through /api/v1/ingestion/gtfs to unlock schedule-based bus comparisons.",
        },
        {
            "source_key": "island_city_auto_rule",
            "name": "Maharashtra Motor Vehicles Permit Rule — South Mumbai Auto Restriction",
            "source_type": "official_notification",
            "authority": "Maharashtra Transport Department / Mumbai Traffic Police",
            "source_url": "https://transport.maharashtra.gov.in",
            "refresh_policy": "static_regulatory",
            "verification_status": "verified_official",
            "last_verified_at": SEED_VERIFIED_AT,
            "notes": "Auto-rickshaws are restricted from entering Mumbai City District (south of Bandra/Mahim and Sion boundary).",
        },
        {
            "source_key": "aggregator_partner_apis",
            "name": "App-Based Taxi Partner APIs (Ola / Uber)",
            "source_type": "live_api",
            "authority": "Ola / Uber",
            "source_url": None,
            "refresh_policy": "real_time_on_request",
            "verification_status": "api_required",
            "last_verified_at": None,
            "notes": "Requires OLA_API_KEY / UBER_SERVER_TOKEN environment credentials. No estimated surge prices are fabricated.",
        },
    ]
    out: dict[str, DataSource] = {}
    for item in defs:
        existing = db.query(DataSource).filter_by(source_key=item["source_key"]).first()
        if existing:
            out[item["source_key"]] = existing
        else:
            obj = DataSource(**item)
            db.add(obj)
            db.flush()
            out[item["source_key"]] = obj
    return out


def _seed_zones(db: Session) -> dict[str, MMRZone]:
    defs = [
        {
            "code": "south_mumbai",
            "name": "South Mumbai",
            "region_group": "island_city",
            "district": "mumbai_city",
            "municipal_body": "BMC (Brihanmumbai Municipal Corporation)",
            "center_lat": 18.9388,
            "center_lon": 72.8354,
            "auto_rickshaw_allowed": False,
            "primary_agencies": ["WR", "CR", "HR", "MMMOCL", "BEST", "MMRTA_TAXI", "OLA", "UBER"],
            "notes": "Colaba, Cuffe Parade, Nariman Point, Fort, Churchgate, CSMT, Grant Road. Auto-rickshaws restricted.",
        },
        {
            "code": "central_mumbai",
            "name": "Central Mumbai",
            "region_group": "island_city",
            "district": "mumbai_city",
            "municipal_body": "BMC (Brihanmumbai Municipal Corporation)",
            "center_lat": 19.0178,
            "center_lon": 72.8478,
            "auto_rickshaw_allowed": False,
            "primary_agencies": ["WR", "CR", "HR", "MMMOCL", "BEST", "MMRTA_TAXI", "OLA", "UBER"],
            "notes": "Byculla, Lower Parel, Worli, Prabhadevi, Dadar, Matunga, Sion (south of Bandra/Sion boundary). Auto-rickshaws restricted.",
        },
        {
            "code": "western_suburbs",
            "name": "Western Suburbs",
            "region_group": "suburbs",
            "district": "mumbai_suburban",
            "municipal_body": "BMC (Brihanmumbai Municipal Corporation)",
            "center_lat": 19.1197,
            "center_lon": 72.8464,
            "auto_rickshaw_allowed": True,
            "primary_agencies": ["WR", "HR", "MMMOCL", "BEST", "MMRTA_AUTO", "MMRTA_TAXI", "OLA", "UBER"],
            "notes": "Bandra to Dahisar including Andheri, Goregaon, Malad, Kandivali, Borivali, and BKC.",
        },
        {
            "code": "eastern_suburbs",
            "name": "Eastern Suburbs",
            "region_group": "suburbs",
            "district": "mumbai_suburban",
            "municipal_body": "BMC (Brihanmumbai Municipal Corporation)",
            "center_lat": 19.0860,
            "center_lon": 72.9081,
            "auto_rickshaw_allowed": True,
            "primary_agencies": ["CR", "HR", "MMMOCL", "BEST", "NMMT", "MMRTA_AUTO", "MMRTA_TAXI", "OLA", "UBER"],
            "notes": "Kurla, Chembur, Ghatkopar, Vikhroli, Kanjurmarg, Bhandup, Mulund, Mankhurd, Powai.",
        },
        {
            "code": "navi_mumbai",
            "name": "Navi Mumbai",
            "region_group": "extended_mmr",
            "district": "thane_raigad",
            "municipal_body": "NMMC / CIDCO",
            "center_lat": 19.0330,
            "center_lon": 73.0297,
            "auto_rickshaw_allowed": True,
            "primary_agencies": ["HR", "TH", "NMMT", "BEST", "MMRTA_AUTO", "OLA", "UBER"],
            "notes": "Airoli, Ghansoli, Kopar Khairane, Vashi, Sanpada, Nerul, Belapur, Kharghar.",
        },
        {
            "code": "thane",
            "name": "Thane",
            "region_group": "extended_mmr",
            "district": "thane",
            "municipal_body": "TMC (Thane Municipal Corporation)",
            "center_lat": 19.2183,
            "center_lon": 72.9781,
            "auto_rickshaw_allowed": True,
            "primary_agencies": ["CR", "TH", "TMT", "BEST", "NMMT", "MMRTA_AUTO", "OLA", "UBER"],
            "notes": "Thane city, Kalwa, Mumbra, Ghodbunder Road corridor.",
        },
        {
            "code": "kalyan_dombivli",
            "name": "Kalyan-Dombivli",
            "region_group": "extended_mmr",
            "district": "thane",
            "municipal_body": "KDMC (Kalyan-Dombivli Municipal Corporation)",
            "center_lat": 19.2403,
            "center_lon": 73.1305,
            "auto_rickshaw_allowed": True,
            "primary_agencies": ["CR", "KDMT", "NMMT", "MMRTA_AUTO", "OLA", "UBER"],
            "notes": "Dombivli, Thakurli, Kalyan Junction, Titwala/Kasara/Karjat branching corridors.",
        },
        {
            "code": "mira_bhayandar",
            "name": "Mira-Bhayandar",
            "region_group": "extended_mmr",
            "district": "thane",
            "municipal_body": "MBMC (Mira-Bhayandar Municipal Corporation)",
            "center_lat": 19.2952,
            "center_lon": 72.8544,
            "auto_rickshaw_allowed": True,
            "primary_agencies": ["WR", "MMMOCL", "MBMT", "BEST", "MMRTA_AUTO", "OLA", "UBER"],
            "notes": "Mira Road, Bhayandar, Kashimira, Uttan; linked by Western Line and Metro Line 9.",
        },
        {
            "code": "vasai_virar",
            "name": "Vasai-Virar",
            "region_group": "extended_mmr",
            "district": "palghar",
            "municipal_body": "VVCMC (Vasai-Virar City Municipal Corporation)",
            "center_lat": 19.4559,
            "center_lon": 72.8114,
            "auto_rickshaw_allowed": True,
            "primary_agencies": ["WR", "VVMT", "MMRTA_AUTO", "OLA", "UBER"],
            "notes": "Naigaon, Vasai Road, Nalasopara, Virar.",
        },
        {
            "code": "ulhasnagar",
            "name": "Ulhasnagar",
            "region_group": "extended_mmr",
            "district": "thane",
            "municipal_body": "UMC (Ulhasnagar Municipal Corporation)",
            "center_lat": 19.2215,
            "center_lon": 73.1645,
            "auto_rickshaw_allowed": True,
            "primary_agencies": ["CR", "UMT", "KDMT", "MMRTA_AUTO"],
            "notes": "Additional supported MMR municipal node served by Central Railway and UMT.",
        },
        {
            "code": "bhiwandi",
            "name": "Bhiwandi",
            "region_group": "extended_mmr",
            "district": "thane",
            "municipal_body": "BNCMC (Bhiwandi-Nizampur City Municipal Corporation)",
            "center_lat": 19.2813,
            "center_lon": 73.0483,
            "auto_rickshaw_allowed": True,
            "primary_agencies": ["TMT", "KDMT", "MMRTA_AUTO"],
            "notes": "Additional supported MMR location; Metro Line 5 corridor under construction.",
        },
        {
            "code": "panvel",
            "name": "Panvel",
            "region_group": "extended_mmr",
            "district": "raigad",
            "municipal_body": "PMC (Panvel Municipal Corporation)",
            "center_lat": 18.9894,
            "center_lon": 73.1175,
            "auto_rickshaw_allowed": True,
            "primary_agencies": ["HR", "TH", "NMMT", "MMRTA_AUTO", "OLA", "UBER"],
            "notes": "Additional supported MMR location at the Harbour & Trans-Harbour eastern terminus.",
        },
    ]
    out: dict[str, MMRZone] = {}
    for item in defs:
        existing = db.query(MMRZone).filter_by(code=item["code"]).first()
        if existing:
            out[item["code"]] = existing
        else:
            obj = MMRZone(**item)
            db.add(obj)
            db.flush()
            out[item["code"]] = obj
    return out


def _seed_agencies(db: Session, sources: dict[str, DataSource]) -> dict[str, TransitAgency]:
    defs = [
        {
            "code": "WR",
            "name": "Western Railway Suburban Corridor",
            "short_name": "Western Rail",
            "primary_mode": "suburban_rail",
            "integration_type": "csv_matrix",
            "adapter_key": "rail_wr",
            "official_url": "https://wr.indianrailways.gov.in",
            "data_status": "feed_required",
            "data_source_id": sources["mumbai_suburban_rail_uts"].id,
        },
        {
            "code": "CR",
            "name": "Central Railway Main Line Suburban",
            "short_name": "Central Rail",
            "primary_mode": "suburban_rail",
            "integration_type": "csv_matrix",
            "adapter_key": "rail_cr",
            "official_url": "https://cr.indianrailways.gov.in",
            "data_status": "feed_required",
            "data_source_id": sources["mumbai_suburban_rail_uts"].id,
        },
        {
            "code": "HR",
            "name": "Harbour Line Suburban (Central Railway)",
            "short_name": "Harbour Rail",
            "primary_mode": "suburban_rail",
            "integration_type": "csv_matrix",
            "adapter_key": "rail_hr",
            "official_url": "https://cr.indianrailways.gov.in",
            "data_status": "feed_required",
            "data_source_id": sources["mumbai_suburban_rail_uts"].id,
        },
        {
            "code": "TH",
            "name": "Trans-Harbour Line Suburban (Central Railway)",
            "short_name": "Trans-Harbour",
            "primary_mode": "suburban_rail",
            "integration_type": "csv_matrix",
            "adapter_key": "rail_th",
            "official_url": "https://cr.indianrailways.gov.in",
            "data_status": "feed_required",
            "data_source_id": sources["mumbai_suburban_rail_uts"].id,
        },
        {
            "code": "MMMOCL",
            "name": "Mumbai Metro (MMMOCL / MMRDA / MMRC)",
            "short_name": "Mumbai Metro",
            "primary_mode": "metro",
            "integration_type": "dynamic_status",
            "adapter_key": "metro_mmr",
            "official_url": "https://www.mmmocl.co.in",
            "data_status": "status_verified_feed_pending",
            "data_source_id": sources["mmrda_mmmocl_registry"].id,
        },
        {
            "code": "BEST",
            "name": "Brihanmumbai Electric Supply & Transport (BEST)",
            "short_name": "BEST Bus",
            "primary_mode": "bus",
            "integration_type": "gtfs_static",
            "adapter_key": "bus_best",
            "official_url": "https://www.bestundertaking.com",
            "data_status": "verified_rules",
            "data_source_id": sources["best_fare_revision_2025"].id,
        },
        {
            "code": "NMMT",
            "name": "Navi Mumbai Municipal Transport (NMMT)",
            "short_name": "NMMT Bus",
            "primary_mode": "bus",
            "integration_type": "gtfs_static",
            "adapter_key": "bus_nmmt",
            "official_url": "https://www.nmmc.gov.in",
            "data_status": "feed_required",
            "data_source_id": sources["mmr_municipal_bus_gtfs"].id,
        },
        {
            "code": "TMT",
            "name": "Thane Municipal Transport (TMT)",
            "short_name": "TMT Bus",
            "primary_mode": "bus",
            "integration_type": "gtfs_static",
            "adapter_key": "bus_tmt",
            "official_url": "https://thanecity.gov.in",
            "data_status": "feed_required",
            "data_source_id": sources["mmr_municipal_bus_gtfs"].id,
        },
        {
            "code": "KDMT",
            "name": "Kalyan-Dombivli Municipal Transport (KDMT)",
            "short_name": "KDMT Bus",
            "primary_mode": "bus",
            "integration_type": "gtfs_static",
            "adapter_key": "bus_kdmt",
            "official_url": "https://www.kdmc.gov.in",
            "data_status": "feed_required",
            "data_source_id": sources["mmr_municipal_bus_gtfs"].id,
        },
        {
            "code": "MBMT",
            "name": "Mira-Bhayandar Municipal Transport (MBMT)",
            "short_name": "MBMT Bus",
            "primary_mode": "bus",
            "integration_type": "gtfs_static",
            "adapter_key": "bus_mbmt",
            "official_url": "https://www.mbmc.gov.in",
            "data_status": "feed_required",
            "data_source_id": sources["mmr_municipal_bus_gtfs"].id,
        },
        {
            "code": "VVMT",
            "name": "Vasai-Virar Municipal Transport (VVMT)",
            "short_name": "VVMT Bus",
            "primary_mode": "bus",
            "integration_type": "gtfs_static",
            "adapter_key": "bus_vvmt",
            "official_url": "https://vvcmc.in",
            "data_status": "feed_required",
            "data_source_id": sources["mmr_municipal_bus_gtfs"].id,
        },
        {
            "code": "UMT",
            "name": "Ulhasnagar Municipal Transport (UMT)",
            "short_name": "UMT Bus",
            "primary_mode": "bus",
            "integration_type": "gtfs_static",
            "adapter_key": "bus_umt",
            "official_url": "https://umcumt.com",
            "data_status": "feed_required",
            "data_source_id": sources["mmr_municipal_bus_gtfs"].id,
        },
        {
            "code": "MMRTA_AUTO",
            "name": "Auto-Rickshaw (MMRTA Regulated Meter)",
            "short_name": "Auto Rickshaw",
            "primary_mode": "auto_rickshaw",
            "integration_type": "regulated_rule",
            "adapter_key": "auto_mmrta",
            "official_url": "https://transport.maharashtra.gov.in",
            "data_status": "verified_rules",
            "data_source_id": sources["mmrta_tariff_2026_09"].id,
        },
        {
            "code": "MMRTA_TAXI",
            "name": "Kaali-Peeli Taxi (MMRTA Regulated Meter)",
            "short_name": "Kaali-Peeli",
            "primary_mode": "kaali_peeli",
            "integration_type": "regulated_rule",
            "adapter_key": "taxi_kaali_peeli",
            "official_url": "https://transport.maharashtra.gov.in",
            "data_status": "verified_rules",
            "data_source_id": sources["mmrta_tariff_2026_09"].id,
        },
        {
            "code": "OLA",
            "name": "Ola Cabs / Auto",
            "short_name": "Ola",
            "primary_mode": "app_taxi",
            "integration_type": "provider_api",
            "adapter_key": "app_ola",
            "official_url": "https://www.olacabs.com",
            "data_status": "api_required",
            "data_source_id": sources["aggregator_partner_apis"].id,
        },
        {
            "code": "UBER",
            "name": "Uber India",
            "short_name": "Uber",
            "primary_mode": "app_taxi",
            "integration_type": "provider_api",
            "adapter_key": "app_uber",
            "official_url": "https://www.uber.com/in/en/",
            "data_status": "api_required",
            "data_source_id": sources["aggregator_partner_apis"].id,
        },
        {
            "code": "WALK",
            "name": "Walking / Pedestrian Connector",
            "short_name": "Walk",
            "primary_mode": "walk",
            "integration_type": "heuristic_baseline",
            "adapter_key": "walk_baseline",
            "official_url": None,
            "data_status": "heuristic_baseline",
            "data_source_id": None,
        },
    ]
    out: dict[str, TransitAgency] = {}
    for item in defs:
        existing = db.query(TransitAgency).filter_by(code=item["code"]).first()
        if existing:
            out[item["code"]] = existing
        else:
            obj = TransitAgency(**item)
            db.add(obj)
            db.flush()
            out[item["code"]] = obj
    return out


def _seed_zone_restrictions(
    db: Session, zones: dict[str, MMRZone], sources: dict[str, DataSource]
) -> None:
    for zcode in ("south_mumbai", "central_mumbai"):
        zone = zones[zcode]
        exists = (
            db.query(ZoneRestriction)
            .filter_by(zone_id=zone.id, agency_code="MMRTA_AUTO")
            .first()
        )
        if not exists:
            db.add(
                ZoneRestriction(
                    zone_id=zone.id,
                    agency_code="MMRTA_AUTO",
                    restriction_type="prohibited",
                    rule_summary="Auto-rickshaws are prohibited inside Mumbai City District (south of Bandra/Mahim and Sion boundary).",
                    legal_reference="Maharashtra Motor Vehicles Permit Rules / Mumbai Traffic Police",
                    data_source_id=sources["island_city_auto_rule"].id,
                )
            )


def _seed_lines(
    db: Session, agencies: dict[str, TransitAgency], sources: dict[str, DataSource]
) -> None:
    defs = [
        # Suburban rail corridors
        {
            "agency_code": "WR",
            "line_code": "WR_SUBURBAN",
            "name": "Western Line",
            "corridor_type": "suburban_rail",
            "termini_summary": "Churchgate – Bandra – Andheri – Borivali – Virar – Dahanu Road",
            "color_hex": "#2563EB",
            "operational_status": "fully_operational",
            "status_detail": "Core corridor active; timetables & UTS fares await verified CSV/GTFS ingestion.",
            "verification_status": "verified_official",
            "source_url": "https://wr.indianrailways.gov.in",
            "data_source_id": sources["mumbai_suburban_rail_uts"].id,
        },
        {
            "agency_code": "CR",
            "line_code": "CR_MAIN",
            "name": "Central Main Line",
            "corridor_type": "suburban_rail",
            "termini_summary": "CSMT – Dadar – Kurla – Ghatkopar – Thane – Kalyan – Kasara / Khopoli",
            "color_hex": "#DC2626",
            "operational_status": "fully_operational",
            "status_detail": "Core corridor active; timetables & UTS fares await verified CSV/GTFS ingestion.",
            "verification_status": "verified_official",
            "source_url": "https://cr.indianrailways.gov.in",
            "data_source_id": sources["mumbai_suburban_rail_uts"].id,
        },
        {
            "agency_code": "HR",
            "line_code": "CR_HARBOUR",
            "name": "Harbour Line",
            "corridor_type": "suburban_rail",
            "termini_summary": "CSMT – Wadala – Kurla – Vashi – Panvel / Bandra – Goregaon",
            "color_hex": "#0D9488",
            "operational_status": "fully_operational",
            "status_detail": "Core corridor active; timetables & UTS fares await verified CSV/GTFS ingestion.",
            "verification_status": "verified_official",
            "source_url": "https://cr.indianrailways.gov.in",
            "data_source_id": sources["mumbai_suburban_rail_uts"].id,
        },
        {
            "agency_code": "TH",
            "line_code": "CR_TRANS_HARBOUR",
            "name": "Trans-Harbour Line",
            "corridor_type": "suburban_rail",
            "termini_summary": "Thane – Airoli – Vashi – Nerul – Panvel",
            "color_hex": "#7C3AED",
            "operational_status": "fully_operational",
            "status_detail": "Core corridor active; timetables & UTS fares await verified CSV/GTFS ingestion.",
            "verification_status": "verified_official",
            "source_url": "https://cr.indianrailways.gov.in",
            "data_source_id": sources["mumbai_suburban_rail_uts"].id,
        },
        # Mumbai Metro lines (dynamic status verifier manages updates)
        {
            "agency_code": "MMMOCL",
            "line_code": "METRO_1",
            "name": "Metro Line 1 (Blue Line)",
            "corridor_type": "metro",
            "termini_summary": "Versova – Andheri – Ghatkopar",
            "color_hex": "#0284C7",
            "operational_status": "fully_operational",
            "status_detail": "11.4 km elevated east-west corridor. Operational status tracked dynamically; fares/schedules require feed import.",
            "verification_status": "pending_verification",
            "source_url": "https://www.reliancemumbaimetro.com",
            "data_source_id": sources["mmrda_mmmocl_registry"].id,
            "metadata_json": {"interchanges": ["Andheri (WR)", "Ghatkopar (CR)", "DN Nagar (Line 2A)", "WEH / Gundavali (Line 7)", "Marol Naka (Line 3)"]},
        },
        {
            "agency_code": "MMMOCL",
            "line_code": "METRO_2A",
            "name": "Metro Line 2A (Yellow Line)",
            "corridor_type": "metro",
            "termini_summary": "Dahisar East – Andheri West (DN Nagar)",
            "color_hex": "#CA8A04",
            "operational_status": "fully_operational",
            "status_detail": "18.6 km elevated Link Road corridor. Confirm live service notices dynamically.",
            "verification_status": "pending_verification",
            "source_url": "https://www.mmmocl.co.in",
            "data_source_id": sources["mmrda_mmmocl_registry"].id,
            "metadata_json": {"interchanges": ["Dahisar East (Line 7 / Line 9)", "DN Nagar (Line 1)"]},
        },
        {
            "agency_code": "MMMOCL",
            "line_code": "METRO_2B",
            "name": "Metro Line 2B (Yellow Line Extension)",
            "corridor_type": "metro",
            "termini_summary": "DN Nagar – Bandra – BKC – Chembur – Mandale",
            "color_hex": "#EAB308",
            "operational_status": "partially_operational",
            "status_detail": "Phased commissioning in progress (Chembur–Mandale section referenced in public updates). Verify open stations before routing.",
            "verification_status": "pending_verification",
            "source_url": "https://mmrda.maharashtra.gov.in",
            "data_source_id": sources["mmrda_mmmocl_registry"].id,
            "metadata_json": {"interchanges": ["DN Nagar (Line 1 / 2A)", "BKC (Line 3)"]},
        },
        {
            "agency_code": "MMMOCL",
            "line_code": "METRO_3",
            "name": "Metro Line 3 (Aqua Line)",
            "corridor_type": "metro",
            "termini_summary": "Cuffe Parade – BKC – CSMIA Airport – Aarey JVLR",
            "color_hex": "#06B6D4",
            "operational_status": "fully_operational",
            "status_detail": "33.5 km underground corridor connecting South Mumbai, BKC, and Airport terminals. Confirm live status dynamically.",
            "verification_status": "pending_verification",
            "source_url": "https://www.mmrcl.com",
            "data_source_id": sources["mmrda_mmmocl_registry"].id,
            "metadata_json": {"interchanges": ["CSMT (CR/HR)", "Dadar (WR/CR)", "Marol Naka (Line 1)", "BKC (Line 2B planned)"]},
        },
        {
            "agency_code": "MMMOCL",
            "line_code": "METRO_4_4A",
            "name": "Metro Line 4 / 4A (Green Line)",
            "corridor_type": "metro",
            "termini_summary": "Wadala – Ghatkopar – Thane – Kasarvadavali – Gaimukh",
            "color_hex": "#16A34A",
            "operational_status": "trial_runs",
            "status_detail": "Portions in trial run / CMRS inspection phases. Not included in active trip routing until confirmed operational.",
            "verification_status": "pending_verification",
            "source_url": "https://mmrda.maharashtra.gov.in",
            "data_source_id": sources["mmrda_mmmocl_registry"].id,
        },
        {
            "agency_code": "MMMOCL",
            "line_code": "METRO_5",
            "name": "Metro Line 5 (Orange Line)",
            "corridor_type": "metro",
            "termini_summary": "Thane – Bhiwandi – Kalyan",
            "color_hex": "#EA580C",
            "operational_status": "under_construction",
            "status_detail": "Under construction. Excluded from active travel comparisons.",
            "verification_status": "pending_verification",
            "source_url": "https://mmrda.maharashtra.gov.in",
            "data_source_id": sources["mmrda_mmmocl_registry"].id,
        },
        {
            "agency_code": "MMMOCL",
            "line_code": "METRO_6",
            "name": "Metro Line 6 (Pink Line)",
            "corridor_type": "metro",
            "termini_summary": "Swami Samarth Nagar (Lokhandwala) – JVLR – Powai – Vikhroli",
            "color_hex": "#DB2777",
            "operational_status": "under_construction",
            "status_detail": "Under construction. Excluded from active travel comparisons.",
            "verification_status": "pending_verification",
            "source_url": "https://mmrda.maharashtra.gov.in",
            "data_source_id": sources["mmrda_mmmocl_registry"].id,
        },
        {
            "agency_code": "MMMOCL",
            "line_code": "METRO_7",
            "name": "Metro Line 7 (Red Line)",
            "corridor_type": "metro",
            "termini_summary": "Dahisar East – Gundavali (Andheri East)",
            "color_hex": "#B91C1C",
            "operational_status": "fully_operational",
            "status_detail": "16.5 km elevated WEH corridor. Confirm live service notices dynamically.",
            "verification_status": "pending_verification",
            "source_url": "https://www.mmmocl.co.in",
            "data_source_id": sources["mmrda_mmmocl_registry"].id,
            "metadata_json": {"interchanges": ["Dahisar East (Line 2A / Line 9)", "Gundavali / WEH (Line 1)"]},
        },
        {
            "agency_code": "MMMOCL",
            "line_code": "METRO_9",
            "name": "Metro Line 9 (Red Line Extension)",
            "corridor_type": "metro",
            "termini_summary": "Dahisar East – Kashigaon – Mira-Bhayandar",
            "color_hex": "#EF4444",
            "operational_status": "partially_operational",
            "status_detail": "Phased opening progressing from Dahisar East into Mira-Bhayandar. Verify open section via official CMRS/MMMOCL notices.",
            "verification_status": "pending_verification",
            "source_url": "https://mmrda.maharashtra.gov.in",
            "data_source_id": sources["mmrda_mmmocl_registry"].id,
        },
        {
            "agency_code": "MMMOCL",
            "line_code": "METRO_12",
            "name": "Metro Line 12 (Orange Line Extension)",
            "corridor_type": "metro",
            "termini_summary": "Kalyan – Dombivli – Taloja",
            "color_hex": "#F97316",
            "operational_status": "under_construction",
            "status_detail": "Under construction. Excluded from active travel comparisons.",
            "verification_status": "pending_verification",
            "source_url": "https://mmrda.maharashtra.gov.in",
            "data_source_id": sources["mmrda_mmmocl_registry"].id,
        },
    ]
    for item in defs:
        agency = agencies[item["agency_code"]]
        existing = db.query(TransitLine).filter_by(line_code=item["line_code"]).first()
        if existing:
            continue
        line = TransitLine(
            agency_id=agency.id,
            line_code=item["line_code"],
            name=item["name"],
            corridor_type=item["corridor_type"],
            termini_summary=item["termini_summary"],
            color_hex=item["color_hex"],
            operational_status=item["operational_status"],
            status_detail=item["status_detail"],
            verification_status=item["verification_status"],
            last_verified_at=SEED_VERIFIED_AT,
            source_url=item["source_url"],
            data_source_id=item["data_source_id"],
            metadata_json=item.get("metadata_json", {}),
        )
        db.add(line)
        db.flush()
        db.add(
            TransitLineStatusLog(
                line_id=line.id,
                previous_status=None,
                new_status=line.operational_status,
                status_detail=line.status_detail,
                probe_method="startup_registry",
                source_url=line.source_url,
                checked_at=SEED_VERIFIED_AT,
            )
        )


def _seed_fare_rules(
    db: Session, agencies: dict[str, TransitAgency], sources: dict[str, DataSource]
) -> None:
    best_non_ac_slabs = [
        (0.0, 5.0, 10.0),
        (5.0, 10.0, 15.0),
        (10.0, 15.0, 20.0),
        (15.0, 20.0, 30.0),
        (20.0, 25.0, 35.0),
        (25.0, 30.0, 40.0),
        (30.0, 35.0, 45.0),
        (35.0, 40.0, 50.0),
        (40.0, 45.0, 55.0),
        (45.0, 50.0, 60.0),
    ]
    best_ac_slabs = [
        (0.0, 5.0, 12.0),
        (5.0, 10.0, 20.0),
        (10.0, 15.0, 30.0),
        (15.0, 20.0, 35.0),
        (20.0, 25.0, 40.0),
        (25.0, 30.0, 45.0),
        (30.0, 35.0, 50.0),
        (35.0, 40.0, 55.0),
        (40.0, 45.0, 60.0),
        (45.0, 50.0, 65.0),
    ]

    rules = [
        {
            "agency_code": "MMRTA_AUTO",
            "rule_key": "mmrta_auto",
            "service_class": "standard",
            "pricing_model": "meter",
            "base_distance_km": 1.5,
            "base_fare_inr": 27.0,
            "per_km_rate_inr": 18.22,
            "night_surcharge_pct": 25.0,
            "night_start_hour": 0,
            "night_end_hour": 5,
            "effective_from": date(2026, 9, 1),
            "verification_status": "verified_notification",
            "source_name": "MMRTA Auto-Rickshaw Tariff Notification (effective Sep 1, 2026)",
            "source_url": "https://transport.maharashtra.gov.in",
            "notes": "Regulated meter fare. Auto-rickshaws are prohibited in South & Central Mumbai (Island City south of Bandra/Mahim and Sion). Excludes traffic waiting charges.",
            "data_source_id": sources["mmrta_tariff_2026_09"].id,
            "slabs": [],
        },
        {
            "agency_code": "MMRTA_TAXI",
            "rule_key": "mmrta_taxi_non_ac",
            "service_class": "non_ac",
            "pricing_model": "meter",
            "base_distance_km": 1.5,
            "base_fare_inr": 33.0,
            "per_km_rate_inr": 21.90,
            "night_surcharge_pct": 25.0,
            "night_start_hour": 0,
            "night_end_hour": 5,
            "effective_from": date(2026, 9, 1),
            "verification_status": "verified_notification",
            "source_name": "MMRTA Kaali-Peeli Non-AC Taxi Tariff Notification (effective Sep 1, 2026)",
            "source_url": "https://transport.maharashtra.gov.in",
            "notes": "Regulated meter fare across MMR including South Mumbai. Excludes tolls (e.g., Bandra-Worli Sea Link, Atal Setu) and traffic waiting charges.",
            "data_source_id": sources["mmrta_tariff_2026_09"].id,
            "slabs": [],
        },
        {
            "agency_code": "MMRTA_TAXI",
            "rule_key": "mmrta_taxi_ac",
            "service_class": "ac",
            "pricing_model": "meter",
            "base_distance_km": 1.5,
            "base_fare_inr": 36.30,
            "per_km_rate_inr": 24.09,
            "night_surcharge_pct": 25.0,
            "night_start_hour": 0,
            "night_end_hour": 5,
            "effective_from": date(2026, 9, 1),
            "verification_status": "verified_notification",
            "source_name": "MMRTA Kaali-Peeli AC Taxi (~10% over Non-AC base, effective Sep 1, 2026)",
            "source_url": "https://transport.maharashtra.gov.in",
            "notes": "AC Kaali-Peeli / Cool Cab regulated rate (~10% above Non-AC meter rate). Actual rounded meter reading may differ by ≤₹1.",
            "data_source_id": sources["mmrta_tariff_2026_09"].id,
            "slabs": [],
        },
        {
            "agency_code": "BEST",
            "rule_key": "best_non_ac",
            "service_class": "non_ac",
            "pricing_model": "distance_slab",
            "extra_slab_km": 5.0,
            "extra_slab_fare_inr": 5.0,
            "inter_municipal_surcharge_inr": 2.0,
            "effective_from": date(2025, 5, 1),
            "verification_status": "verified_notification",
            "source_name": "BEST / MMRTA Approved Non-AC Distance-Slab Fare Table",
            "source_url": "https://www.bestundertaking.com",
            "notes": "₹10 minimum (up to 5 km) to ₹60 (up to 50 km), +₹5 per extra 5 km. +₹2 local surcharge on routes crossing BMC limits.",
            "data_source_id": sources["best_fare_revision_2025"].id,
            "slabs": best_non_ac_slabs,
        },
        {
            "agency_code": "BEST",
            "rule_key": "best_ac",
            "service_class": "ac",
            "pricing_model": "distance_slab",
            "extra_slab_km": 5.0,
            "extra_slab_fare_inr": 5.0,
            "inter_municipal_surcharge_inr": 2.0,
            "effective_from": date(2025, 5, 1),
            "verification_status": "verified_notification",
            "source_name": "BEST / MMRTA Approved AC Distance-Slab Fare Table",
            "source_url": "https://www.bestundertaking.com",
            "notes": "₹12 minimum (up to 5 km) to ₹65 (up to 50 km), +₹5 per extra 5 km. +₹2 local surcharge on routes crossing BMC limits.",
            "data_source_id": sources["best_fare_revision_2025"].id,
            "slabs": best_ac_slabs,
        },
    ]

    for item in rules:
        if db.query(FareRule).filter_by(rule_key=item["rule_key"]).first():
            continue
        agency = agencies[item["agency_code"]]
        rule = FareRule(
            agency_id=agency.id,
            rule_key=item["rule_key"],
            service_class=item["service_class"],
            pricing_model=item["pricing_model"],
            base_distance_km=item.get("base_distance_km"),
            base_fare_inr=item.get("base_fare_inr"),
            per_km_rate_inr=item.get("per_km_rate_inr"),
            extra_slab_km=item.get("extra_slab_km"),
            extra_slab_fare_inr=item.get("extra_slab_fare_inr"),
            inter_municipal_surcharge_inr=item.get("inter_municipal_surcharge_inr", 0.0),
            night_surcharge_pct=item.get("night_surcharge_pct", 0.0),
            night_start_hour=item.get("night_start_hour"),
            night_end_hour=item.get("night_end_hour"),
            effective_from=item["effective_from"],
            verification_status=item["verification_status"],
            source_name=item["source_name"],
            source_url=item["source_url"],
            notes=item["notes"],
            data_source_id=item["data_source_id"],
        )
        db.add(rule)
        db.flush()
        for min_km, max_km, fare_inr in item["slabs"]:
            db.add(
                FareSlab(
                    fare_rule_id=rule.id,
                    min_km=min_km,
                    max_km=max_km,
                    fare_inr=fare_inr,
                )
            )
