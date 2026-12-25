"""Loads destinations and places, plus small geography helpers."""
import csv
from functools import lru_cache
from math import asin, cos, radians, sin, sqrt
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"
TRAITS = ["culture", "nature", "adventure", "food", "relax", "shopping"]

ORIGINS = {
    "Delhi": (28.6139, 77.2090), "Mumbai": (19.0760, 72.8777),
    "Bengaluru": (12.9716, 77.5946), "Chennai": (13.0827, 80.2707),
    "Kolkata": (22.5726, 88.3639), "Hyderabad": (17.3850, 78.4867),
    "Pune": (18.5204, 73.8567), "Ahmedabad": (23.0225, 72.5714),
}


def haversine_km(a, b):
    lat1, lon1, lat2, lon2 = map(radians, (*a, *b))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    return 6371 * 2 * asin(sqrt(h))


@lru_cache
def destinations():
    with open(DATA / "destinations.csv", encoding="utf-8") as f:
        rows = {}
        for r in csv.DictReader(f):
            r.update(lat=float(r["lat"]), lon=float(r["lon"]), altitude_m=int(r["altitude_m"]),
                     cost_level=float(r["cost_level"]),
                     peak_months=[int(m) for m in r["peak_months"].split()])
            rows[r["id"]] = r
        return rows


@lru_cache
def all_places():
    with open(DATA / "places.csv", encoding="utf-8") as f:
        return [dict(r, id=i, tags=r["tags"].split(), fee_inr=int(r["fee_inr"]),
                     hours=float(r["hours"]), lat=float(r["lat"]), lon=float(r["lon"]))
                for i, r in enumerate(csv.DictReader(f))]


def places_for(destination_id):
    return [p for p in all_places() if p["destination"] == destination_id]


def tag_vector(tags):
    """Unit-length vector over TRAITS."""
    v = [1.0 if t in tags else 0.0 for t in TRAITS]
    n = sqrt(sum(v)) or 1.0
    return [x / n for x in v]
