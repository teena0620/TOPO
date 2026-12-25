"""Single source of truth for real Mumbai Metropolitan Region transit corridors.

Only verified operational / partially operational corridors are included in the
active routing graph. Under-construction lines (Lines 4/4A, 5, 6, 12) remain
tracked in `transit_lines` for dynamic status verification and are excluded here.
"""

from __future__ import annotations

CORRIDOR_META: dict[str, dict[str, str]] = {
    "WR": {"name": "Western Line", "mode": "local_train", "operator": "WR"},
    "CR": {"name": "Central Main Line", "mode": "local_train", "operator": "CR"},
    "HR": {"name": "Harbour Line", "mode": "local_train", "operator": "HR"},
    "HR_BR": {"name": "Harbour (Wadala–Andheri)", "mode": "local_train", "operator": "HR"},
    "TH": {"name": "Trans-Harbour Line", "mode": "local_train", "operator": "TH"},
    "METRO_1": {"name": "Metro Line 1 (Blue)", "mode": "metro", "operator": "MMMOCL"},
    "METRO_2A": {"name": "Metro Line 2A (Yellow)", "mode": "metro", "operator": "MMMOCL"},
    "METRO_3": {"name": "Metro Line 3 (Aqua)", "mode": "metro", "operator": "MMMOCL"},
    "METRO_7": {"name": "Metro Line 7 (Red)", "mode": "metro", "operator": "MMMOCL"},
}

CORRIDOR_SEQUENCES: dict[str, list[str]] = {
    "WR": ["churchgate", "mumbai_central", "dadar", "bandra", "andheri", "borivali"],
    "CR": ["csmt", "dadar", "kurla", "ghatkopar", "thane", "kalyan"],
    "HR": ["csmt", "wadala_road", "kurla", "vashi", "nerul", "cbd_belapur", "kharghar", "panvel"],
    "HR_BR": ["wadala_road", "bandra", "andheri"],
    "TH": ["thane", "vashi", "nerul", "cbd_belapur", "kharghar", "panvel"],
    "METRO_1": ["versova_metro", "dn_nagar_metro", "andheri", "gundavali_metro", "marol_naka_metro", "ghatkopar"],
    "METRO_2A": ["dahisar_east_metro", "dn_nagar_metro"],
    "METRO_3": ["cuffe_parade_metro", "csmt", "dadar", "bkc_metro", "marol_naka_metro", "aarey_jvlr_metro"],
    "METRO_7": ["dahisar_east_metro", "gundavali_metro"],
}

CORRIDOR_COLORS: dict[str, str] = {
    "WR": "#2563EB",
    "CR": "#DC2626",
    "HR": "#0D9488",
    "HR_BR": "#14B8A6",
    "TH": "#7C3AED",
    "METRO_1": "#0284C7",
    "METRO_2A": "#CA8A04",
    "METRO_3": "#06B6D4",
    "METRO_7": "#F45CA5",
}

CORRIDOR_PRIORITY: dict[str, int] = {
    "WR": 0,
    "CR": 0,
    "HR": 1,
    "TH": 1,
    "METRO_1": 0,
    "METRO_2A": 0,
    "METRO_3": 0,
    "METRO_7": 0,
    "HR_BR": 2,
}

CORRIDOR_TO_LINE_CODE: dict[str, str] = {
    "WR": "WR_SUBURBAN",
    "CR": "CR_MAIN",
    "HR": "CR_HARBOUR",
    "HR_BR": "CR_HARBOUR",
    "TH": "CR_TRANS_HARBOUR",
    "METRO_1": "METRO_1",
    "METRO_2A": "METRO_2A",
    "METRO_3": "METRO_3",
    "METRO_7": "METRO_7",
}

CORRIDOR_NAME_TO_LINE_CODE: dict[str, str] = {
    meta["name"]: CORRIDOR_TO_LINE_CODE[key]
    for key, meta in CORRIDOR_META.items()
}
