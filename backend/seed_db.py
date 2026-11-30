"""Idempotent seeder for the ``spare_parts`` and ``mechanics`` collections in MongoDB Atlas.

Run directly with ``python -m backend.seed_db`` or let ``run_garagebol.py`` / the API
startup call :func:`seed`.  Existing documents are never overwritten (``$setOnInsert``),
so prices you edit in Atlas survive re-seeding.
"""
from __future__ import annotations

from typing import Optional

from pymongo.database import Database

from backend.config import now_ist_iso

SPARE_PARTS: list[dict] = [
    {"part_code": "ENGINE_OIL", "name": "Engine Oil", "price": 380, "category": "part",
     "keywords": ["engine oil", "oil change", "mobil oil", "oil badalna", "ऑयल", "ఆయిల్", "ஆயில்"]},
    {"part_code": "REAR_BRAKE_SHOE", "name": "Rear Brake Shoe", "price": 240, "category": "part",
     "keywords": ["rear brake shoe", "rear brake", "brake shoe", "back brake", "piche ka brake",
                  "ब्रेक शू", "బ్రేక్ షూ", "பிரேக் ஷூ"]},
    {"part_code": "CLUTCH_CABLE", "name": "Clutch Cable", "price": 190, "category": "part",
     "keywords": ["clutch cable", "clutch wire", "clutch jam", "clutch cable jam", "clutch problem",
                  "क्लच केबल", "క్లచ్ కేబుల్"]},
    {"part_code": "CHAIN_SPROCKET", "name": "Chain Sprocket Set", "price": 950, "category": "part",
     "keywords": ["chain sprocket", "chain set", "chain kit", "sprocket", "चैन स्प्रॉकेट", "చైన్ స్ప్రొకెట్"]},
    {"part_code": "DISC_BRAKE_PAD", "name": "Disc Brake Pad", "price": 350, "category": "part",
     "keywords": ["disc pad", "disc brake pad", "disk pad", "front disc", "डिस्क पैड", "డిస్క్ ప్యాడ్"]},
    {"part_code": "AIR_FILTER", "name": "Air Filter", "price": 170, "category": "part",
     "keywords": ["air filter", "filter", "एयर फिल्टर"]},
    {"part_code": "GENERAL_WASH", "name": "General Wash", "price": 120, "category": "service",
     "keywords": ["general wash", "water wash", "wash", "washing", "dhulai", "वाश", "వాష్"],
     "is_optional_default": True},
    {"part_code": "STD_LABOUR", "name": "Standard Service Labour", "price": 300, "category": "labour",
     "keywords": ["standard service", "general service", "service labour"]},
    {"part_code": "FULL_SERVICE", "name": "Full Service Package Labour", "price": 500, "category": "labour",
     "keywords": ["full service", "complete service", "major service"]},
    {"part_code": "TYRE_PUNCTURE", "name": "Front Tyre Puncture Repair", "price": 80, "category": "part",
     "keywords": ["front tyre puncture", "tyre puncture", "puncture", "पंचर", "పంక్చర్"]},
    {"part_code": "INDICATOR_BULB", "name": "Indicator Bulb", "price": 60, "category": "part",
     "keywords": ["indicator bulb", "indicator", "blinker", "इंडिकेटर"],
     "is_optional_default": True},
    {"part_code": "HORN_UNIT", "name": "Horn Replacement", "price": 250, "category": "part",
     "keywords": ["horn not working", "horn", "हॉर्न", "హారన్"]},
    {"part_code": "SPARK_PLUG", "name": "Spark Plug", "price": 140, "category": "part",
     "keywords": ["spark plug", "plug", "स्पार्क प्लग"]},
    {"part_code": "BATTERY_CHARGE", "name": "Battery Check / Charge", "price": 150, "category": "part",
     "keywords": ["battery", "self start", "बैटरी"]},
]

MECHANICS: list[dict] = [
    {"code": "MECH-01", "name": "Suresh Kumar", "speciality": "Engine & Transmission"},
    {"code": "MECH-02", "name": "Raju Yadav", "speciality": "Brakes & General Service"},
    {"code": "MECH-03", "name": "Irfan Sheikh", "speciality": "Electricals & Disc Systems"},
    {"code": "MECH-04", "name": "Karthik Reddy", "speciality": "Scooters & Diagnostics"},
]


def seed(db: Optional[Database] = None) -> dict[str, int]:
    """Insert missing reference documents. Safe to run any number of times."""
    if db is None:
        from backend.database import ensure_indexes, get_db

        db = get_db()
        ensure_indexes(db)
    stamp = now_ist_iso()
    added_parts = added_mech = 0
    for part in SPARE_PARTS:
        doc = {"is_optional_default": False, "active": True, **part, "created_at": stamp}
        res = db.spare_parts.update_one(
            {"part_code": part["part_code"]}, {"$setOnInsert": doc}, upsert=True
        )
        added_parts += 1 if res.upserted_id is not None else 0
    for mech in MECHANICS:
        doc = {"is_active": True, **mech, "created_at": stamp}
        res = db.mechanics.update_one({"code": mech["code"]}, {"$setOnInsert": doc}, upsert=True)
        added_mech += 1 if res.upserted_id is not None else 0
    return {
        "spare_parts_added": added_parts,
        "spare_parts_total": db.spare_parts.count_documents({}),
        "mechanics_added": added_mech,
        "mechanics_total": db.mechanics.count_documents({}),
    }


if __name__ == "__main__":
    from backend.database import AtlasConnectionError, ensure_indexes, get_db, ping

    try:
        latency = ping()
        print(f"Connected to MongoDB Atlas ({latency} ms)")
        _db = get_db()
        ensure_indexes(_db)
        print("Seed result:", seed(_db))
    except AtlasConnectionError as exc:
        raise SystemExit(f"\n[ERROR] {exc}\n")
