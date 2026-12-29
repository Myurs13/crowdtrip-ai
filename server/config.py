"""Environment-based configuration for CrowdTrip AI."""
from __future__ import annotations

import os
import secrets
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

PORT: int = int(os.getenv("PORT", "8000"))
HOST: str = os.getenv("HOST", "127.0.0.1")
ENVIRONMENT: str = os.getenv("ENVIRONMENT", "development")

_raw_secret = os.getenv("SESSION_SECRET", "").strip()
# Ephemeral strong secret fallback for local dev (never hardcoded literal secret)
SESSION_SECRET: str = _raw_secret if len(_raw_secret) >= 24 else secrets.token_hex(32)

_default_db = "/tmp/crowdtrip.db" if os.getenv("VERCEL") else str(BASE_DIR / "data" / "crowdtrip.db")
DATABASE_PATH: Path = Path(os.getenv("DATABASE_PATH", _default_db))
if not DATABASE_PATH.is_absolute():
    DATABASE_PATH = BASE_DIR / DATABASE_PATH

PUBLIC_DIR: Path = BASE_DIR / "public"
UPLOAD_DIR: Path = BASE_DIR / "data" / "uploads"

# Optional external service credentials (kept strictly server-side except map public tokens)
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-2.0-flash").strip()

MAPBOX_TOKEN: str = os.getenv("MAPBOX_TOKEN", "").strip()
MAPTILER_KEY: str = os.getenv("MAPTILER_KEY", "").strip()

SUPABASE_URL: str = os.getenv("SUPABASE_URL", "").strip()
COOKIE_SECURE: bool = os.getenv("COOKIE_SECURE", "false").lower() == "true"

SESSION_COOKIE_NAME = "crowdtrip_session"
SESSION_TTL_SECONDS = 60 * 60 * 24 * 7  # 7 days

# City / airport reference catalog (coordinates for Indian travel hubs)
CITIES = {
    "BLR": {"code": "BLR", "city": "Bengaluru", "airport": "Kempegowda International Airport (BLR)", "lat": 12.9716, "lng": 77.5946, "airport_lat": 13.1986, "airport_lng": 77.7066},
    "GOI": {"code": "GOI", "city": "Goa", "airport": "Dabolim Airport (GOI)", "lat": 15.2993, "lng": 74.1240, "airport_lat": 15.3808, "airport_lng": 73.8314},
    "DEL": {"code": "DEL", "city": "Delhi", "airport": "Indira Gandhi International Airport (DEL)", "lat": 28.6139, "lng": 77.2090, "airport_lat": 28.5562, "airport_lng": 77.1000},
    "BOM": {"code": "BOM", "city": "Mumbai", "airport": "Chhatrapati Shivaji Maharaj International (BOM)", "lat": 19.0760, "lng": 72.8777, "airport_lat": 19.0896, "airport_lng": 72.8656},
    "HYD": {"code": "HYD", "city": "Hyderabad", "airport": "Rajiv Gandhi International Airport (HYD)", "lat": 17.3850, "lng": 78.4867, "airport_lat": 17.2403, "airport_lng": 78.4294},
    "MAA": {"code": "MAA", "city": "Chennai", "airport": "Chennai International Airport (MAA)", "lat": 13.0827, "lng": 80.2707, "airport_lat": 12.9941, "airport_lng": 80.1709},
    "COK": {"code": "COK", "city": "Kochi", "airport": "Cochin International Airport (COK)", "lat": 9.9312, "lng": 76.2673, "airport_lat": 10.1520, "airport_lng": 76.4019},
    "JAI": {"code": "JAI", "city": "Jaipur", "airport": "Jaipur International Airport (JAI)", "lat": 26.9124, "lng": 75.7873, "airport_lat": 26.8242, "airport_lng": 75.8122},
    "CCU": {"code": "CCU", "city": "Kolkata", "airport": "Netaji Subhas Chandra Bose Intl (CCU)", "lat": 22.5726, "lng": 88.3639, "airport_lat": 22.6547, "airport_lng": 88.4467},
    "PNQ": {"code": "PNQ", "city": "Pune", "airport": "Pune Airport (PNQ)", "lat": 18.5204, "lng": 73.8567, "airport_lat": 18.5822, "airport_lng": 73.9197},
}

BENGALURU_AREAS = {
    # North & Airport
    "Kempegowda International Airport (BLR)": {"lat": 13.1986, "lng": 77.7066, "zone": "North", "distance_km": 0.0, "base_fare": 400},
    "Hebbal": {"lat": 13.0358, "lng": 77.5970, "zone": "North", "distance_km": 27.6, "base_fare": 890},
    "Yelahanka": {"lat": 13.1007, "lng": 77.5963, "zone": "North", "distance_km": 19.2, "base_fare": 680},
    "Jakkur": {"lat": 13.0785, "lng": 77.6064, "zone": "North", "distance_km": 22.0, "base_fare": 750},
    "Thanisandra": {"lat": 13.0588, "lng": 77.6327, "zone": "North", "distance_km": 24.5, "base_fare": 820},
    "Hennur": {"lat": 13.0402, "lng": 77.6462, "zone": "North", "distance_km": 26.8, "base_fare": 870},
    "Nagawara": {"lat": 13.0445, "lng": 77.6215, "zone": "North", "distance_km": 25.4, "base_fare": 840},
    "Kogilu": {"lat": 13.1066, "lng": 77.6197, "zone": "North", "distance_km": 17.5, "base_fare": 620},
    "Devanahalli": {"lat": 13.2473, "lng": 77.7131, "zone": "North", "distance_km": 8.5, "base_fare": 420},
    # Central
    "MG Road": {"lat": 12.9756, "lng": 77.6066, "zone": "Central", "distance_km": 35.0, "base_fare": 1120},
    "Brigade Road": {"lat": 12.9718, "lng": 77.6077, "zone": "Central", "distance_km": 35.5, "base_fare": 1140},
    "Indiranagar": {"lat": 12.9784, "lng": 77.6408, "zone": "Central", "distance_km": 36.8, "base_fare": 1180},
    "Ulsoor": {"lat": 12.9817, "lng": 77.6285, "zone": "Central", "distance_km": 34.8, "base_fare": 1120},
    "Shivajinagar": {"lat": 12.9857, "lng": 77.6057, "zone": "Central", "distance_km": 33.9, "base_fare": 1090},
    "Majestic": {"lat": 12.9767, "lng": 77.5713, "zone": "Central", "distance_km": 35.8, "base_fare": 1140},
    "Vasanth Nagar": {"lat": 12.9896, "lng": 77.5892, "zone": "Central", "distance_km": 32.5, "base_fare": 1040},
    "Richmond Town": {"lat": 12.9665, "lng": 77.6020, "zone": "Central", "distance_km": 36.2, "base_fare": 1160},
    # East
    "Whitefield": {"lat": 12.9698, "lng": 77.7500, "zone": "East", "distance_km": 39.4, "base_fare": 1280},
    "Marathahalli": {"lat": 12.9591, "lng": 77.6974, "zone": "East", "distance_km": 42.3, "base_fare": 1350},
    "Brookefield": {"lat": 12.9663, "lng": 77.7175, "zone": "East", "distance_km": 40.5, "base_fare": 1300},
    "Hoodi": {"lat": 12.9912, "lng": 77.7159, "zone": "East", "distance_km": 36.5, "base_fare": 1180},
    "KR Puram": {"lat": 13.0012, "lng": 77.6960, "zone": "East", "distance_km": 34.2, "base_fare": 1100},
    "Mahadevapura": {"lat": 12.9922, "lng": 77.6845, "zone": "East", "distance_km": 35.5, "base_fare": 1140},
    "Kadugodi": {"lat": 12.9986, "lng": 77.7611, "zone": "East", "distance_km": 37.8, "base_fare": 1220},
    "Varthur": {"lat": 12.9406, "lng": 77.7469, "zone": "East", "distance_km": 44.5, "base_fare": 1410},
    # South
    "Electronic City": {"lat": 12.8452, "lng": 77.6602, "zone": "South", "distance_km": 54.2, "base_fare": 1650},
    "HSR Layout": {"lat": 12.9121, "lng": 77.6446, "zone": "South", "distance_km": 44.1, "base_fare": 1390},
    "BTM Layout": {"lat": 12.9166, "lng": 77.6101, "zone": "South", "distance_km": 43.2, "base_fare": 1360},
    "Koramangala": {"lat": 12.9352, "lng": 77.6245, "zone": "South", "distance_km": 41.5, "base_fare": 1320},
    "Jayanagar": {"lat": 12.9250, "lng": 77.5938, "zone": "South", "distance_km": 42.0, "base_fare": 1340},
    "JP Nagar": {"lat": 12.9063, "lng": 77.5857, "zone": "South", "distance_km": 45.4, "base_fare": 1430},
    "Banashankari": {"lat": 12.9255, "lng": 77.5468, "zone": "South", "distance_km": 43.8, "base_fare": 1380},
    "Bommanahalli": {"lat": 12.9016, "lng": 77.6184, "zone": "South", "distance_km": 46.2, "base_fare": 1460},
    "Begur": {"lat": 12.8794, "lng": 77.6246, "zone": "South", "distance_km": 49.5, "base_fare": 1540},
    "Sarjapur Road": {"lat": 12.9096, "lng": 77.6841, "zone": "South", "distance_km": 46.8, "base_fare": 1480},
    # West
    "Rajajinagar": {"lat": 12.9982, "lng": 77.5530, "zone": "West", "distance_km": 34.4, "base_fare": 1100},
    "Vijayanagar": {"lat": 12.9719, "lng": 77.5335, "zone": "West", "distance_km": 38.2, "base_fare": 1220},
    "Nagarbhavi": {"lat": 12.9592, "lng": 77.5112, "zone": "West", "distance_km": 41.0, "base_fare": 1310},
    "Kengeri": {"lat": 12.9077, "lng": 77.4820, "zone": "West", "distance_km": 49.2, "base_fare": 1530},
    "RR Nagar": {"lat": 12.9207, "lng": 77.5205, "zone": "West", "distance_km": 45.8, "base_fare": 1440},
    "Basaveshwaranagar": {"lat": 12.9891, "lng": 77.5396, "zone": "West", "distance_km": 35.6, "base_fare": 1140},
    "Peenya": {"lat": 13.0285, "lng": 77.5197, "zone": "West", "distance_km": 34.0, "base_fare": 1090},
}

BENGALURU_LANDMARKS = [
    {"name": "Kempegowda International Airport (BLR)", "short": "BLR Airport", "category": "airport", "lat": 13.1986, "lng": 77.7066},
    {"name": "Electronic City", "short": "Electronic City", "category": "tech_hub", "lat": 12.8452, "lng": 77.6602},
    {"name": "Whitefield", "short": "Whitefield", "category": "tech_hub", "lat": 12.9698, "lng": 77.7500},
    {"name": "Indiranagar", "short": "Indiranagar", "category": "neighborhood", "lat": 12.9784, "lng": 77.6408},
    {"name": "MG Road", "short": "MG Road", "category": "landmark", "lat": 12.9756, "lng": 77.6066},
    {"name": "Koramangala", "short": "Koramangala", "category": "neighborhood", "lat": 12.9352, "lng": 77.6245},
    {"name": "Majestic", "short": "Majestic", "category": "transit", "lat": 12.9767, "lng": 77.5713},
    {"name": "Yelahanka", "short": "Yelahanka", "category": "neighborhood", "lat": 13.1007, "lng": 77.5963},
]
