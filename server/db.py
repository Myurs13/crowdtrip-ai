"""SQLite database layer mirroring all 16 CrowdTrip AI tables."""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Iterator

from . import config

_local = threading.local()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def new_id() -> str:
    return str(uuid.uuid4())


def get_conn() -> sqlite3.Connection:
    conn: sqlite3.Connection | None = getattr(_local, "conn", None)
    if conn is None:
        config.DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(config.DATABASE_PATH), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA journal_mode = WAL;")
        _local.conn = conn
    return conn


def close_thread_conn() -> None:
    conn = getattr(_local, "conn", None)
    if conn is not None:
        conn.close()
        _local.conn = None


@contextmanager
def tx() -> Iterator[sqlite3.Connection]:
    conn = get_conn()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    return dict(row) if row is not None else None


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(r) for r in rows]


SCHEMA_SQL = """
-- 1. users
CREATE TABLE IF NOT EXISTS users (
  id TEXT PRIMARY KEY,
  email TEXT NOT NULL UNIQUE COLLATE NOCASE,
  password_hash TEXT NOT NULL,
  full_name TEXT NOT NULL,
  phone TEXT DEFAULT '',
  phone_verified INTEGER NOT NULL DEFAULT 0,
  email_verified INTEGER NOT NULL DEFAULT 0,
  avatar_url TEXT DEFAULT '',
  bio TEXT DEFAULT '',
  home_city TEXT DEFAULT 'Bengaluru',
  travel_interests TEXT NOT NULL DEFAULT '[]',
  verification_status TEXT NOT NULL DEFAULT 'email_pending',
  onboarding_completed INTEGER NOT NULL DEFAULT 0,
  is_demo INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

-- 2. travel_groups
CREATE TABLE IF NOT EXISTS travel_groups (
  id TEXT PRIMARY KEY,
  organiser_id TEXT NOT NULL REFERENCES users(id),
  title TEXT NOT NULL,
  origin_city TEXT NOT NULL,
  origin_code TEXT NOT NULL,
  destination_city TEXT NOT NULL,
  destination_code TEXT NOT NULL,
  departure_date TEXT NOT NULL,
  return_date TEXT,
  preferred_time_window TEXT NOT NULL DEFAULT 'morning',
  required_members INTEGER NOT NULL CHECK (required_members >= 2 AND required_members <= 60),
  preferred_airline TEXT DEFAULT '',
  budget_per_person INTEGER NOT NULL,
  individual_fare_estimate INTEGER NOT NULL,
  group_fare_estimate INTEGER NOT NULL,
  price_status TEXT NOT NULL DEFAULT 'estimated',
  status TEXT NOT NULL DEFAULT 'forming',
  preferences TEXT NOT NULL DEFAULT '[]',
  description TEXT DEFAULT '',
  origin_lat REAL NOT NULL,
  origin_lng REAL NOT NULL,
  dest_lat REAL NOT NULL,
  dest_lng REAL NOT NULL,
  is_demo INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_groups_route_date ON travel_groups(origin_code, destination_code, departure_date);
CREATE INDEX IF NOT EXISTS idx_groups_status ON travel_groups(status);

-- 3. group_members
CREATE TABLE IF NOT EXISTS group_members (
  id TEXT PRIMARY KEY,
  group_id TEXT NOT NULL REFERENCES travel_groups(id) ON DELETE CASCADE,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  role TEXT NOT NULL DEFAULT 'member',
  participation_status TEXT NOT NULL DEFAULT 'joined',
  flexible_days INTEGER NOT NULL DEFAULT 1,
  seats_requested INTEGER NOT NULL DEFAULT 1,
  joined_at TEXT NOT NULL,
  UNIQUE(group_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_group_members_user ON group_members(user_id);
CREATE INDEX IF NOT EXISTS idx_group_members_group ON group_members(group_id);

-- 4. flights
CREATE TABLE IF NOT EXISTS flights (
  id TEXT PRIMARY KEY,
  flight_number TEXT NOT NULL,
  airline TEXT NOT NULL,
  airline_code TEXT NOT NULL,
  origin_code TEXT NOT NULL,
  origin_city TEXT NOT NULL,
  destination_code TEXT NOT NULL,
  destination_city TEXT NOT NULL,
  departure_date TEXT NOT NULL,
  departure_time TEXT NOT NULL,
  arrival_time TEXT NOT NULL,
  duration_minutes INTEGER NOT NULL,
  stops INTEGER NOT NULL DEFAULT 0,
  cabin_class TEXT NOT NULL DEFAULT 'Economy',
  individual_fare INTEGER NOT NULL,
  estimated_group_fare INTEGER NOT NULL,
  baggage_kg INTEGER NOT NULL DEFAULT 15,
  seats_available INTEGER NOT NULL DEFAULT 28,
  data_source TEXT NOT NULL DEFAULT 'sample_demo',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_flights_route ON flights(origin_code, destination_code);

-- 5. group_quotes
CREATE TABLE IF NOT EXISTS group_quotes (
  id TEXT PRIMARY KEY,
  group_id TEXT NOT NULL REFERENCES travel_groups(id) ON DELETE CASCADE,
  flight_id TEXT REFERENCES flights(id) ON DELETE SET NULL,
  requested_by TEXT NOT NULL REFERENCES users(id),
  airline TEXT NOT NULL,
  quoted_fare_per_person INTEGER NOT NULL,
  individual_reference_fare INTEGER NOT NULL,
  min_passengers INTEGER NOT NULL,
  valid_until TEXT NOT NULL,
  quote_state TEXT NOT NULL DEFAULT 'requested',
  provider_reference TEXT DEFAULT '',
  notes TEXT DEFAULT '',
  is_demo INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);

-- 6. bookings
CREATE TABLE IF NOT EXISTS bookings (
  id TEXT PRIMARY KEY,
  group_id TEXT NOT NULL REFERENCES travel_groups(id) ON DELETE CASCADE,
  quote_id TEXT REFERENCES group_quotes(id) ON DELETE SET NULL,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  pnr_reference TEXT NOT NULL,
  passengers INTEGER NOT NULL DEFAULT 1,
  unit_fare INTEGER NOT NULL,
  total_amount INTEGER NOT NULL,
  booking_status TEXT NOT NULL DEFAULT 'pending_confirmation',
  is_demo INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bookings_user ON bookings(user_id);

-- 7. conversations
CREATE TABLE IF NOT EXISTS conversations (
  id TEXT PRIMARY KEY,
  type TEXT NOT NULL,
  group_id TEXT UNIQUE REFERENCES travel_groups(id) ON DELETE CASCADE,
  title TEXT DEFAULT '',
  created_by TEXT REFERENCES users(id) ON DELETE SET NULL,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

-- 8. conversation_members
CREATE TABLE IF NOT EXISTS conversation_members (
  id TEXT PRIMARY KEY,
  conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  member_status TEXT NOT NULL DEFAULT 'accepted',
  unread_count INTEGER NOT NULL DEFAULT 0,
  last_read_at TEXT,
  joined_at TEXT NOT NULL,
  UNIQUE(conversation_id, user_id)
);
CREATE INDEX IF NOT EXISTS idx_conv_members_user ON conversation_members(user_id);

-- 9. messages
CREATE TABLE IF NOT EXISTS messages (
  id TEXT PRIMARY KEY,
  conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
  sender_id TEXT REFERENCES users(id) ON DELETE SET NULL,
  message_type TEXT NOT NULL DEFAULT 'text',
  body TEXT NOT NULL,
  metadata TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_conv_created ON messages(conversation_id, created_at);

-- 10. polls
CREATE TABLE IF NOT EXISTS polls (
  id TEXT PRIMARY KEY,
  group_id TEXT NOT NULL REFERENCES travel_groups(id) ON DELETE CASCADE,
  conversation_id TEXT REFERENCES conversations(id) ON DELETE CASCADE,
  created_by TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  question TEXT NOT NULL,
  is_closed INTEGER NOT NULL DEFAULT 0,
  closes_at TEXT,
  created_at TEXT NOT NULL
);

-- 11. poll_options
CREATE TABLE IF NOT EXISTS poll_options (
  id TEXT PRIMARY KEY,
  poll_id TEXT NOT NULL REFERENCES polls(id) ON DELETE CASCADE,
  option_text TEXT NOT NULL,
  sort_order INTEGER NOT NULL DEFAULT 0
);

-- 12. poll_votes
CREATE TABLE IF NOT EXISTS poll_votes (
  id TEXT PRIMARY KEY,
  poll_id TEXT NOT NULL REFERENCES polls(id) ON DELETE CASCADE,
  option_id TEXT NOT NULL REFERENCES poll_options(id) ON DELETE CASCADE,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  voted_at TEXT NOT NULL,
  UNIQUE(poll_id, user_id)
);

-- 13. cab_groups
CREATE TABLE IF NOT EXISTS cab_groups (
  id TEXT PRIMARY KEY,
  creator_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  airport_code TEXT NOT NULL,
  airport_name TEXT NOT NULL,
  pickup_point TEXT NOT NULL,
  destination_area TEXT NOT NULL,
  arrival_time TEXT NOT NULL,
  departure_window_mins INTEGER NOT NULL DEFAULT 30,
  vehicle_type TEXT NOT NULL DEFAULT 'SUV (6-seater)',
  max_seats INTEGER NOT NULL,
  luggage_capacity INTEGER NOT NULL DEFAULT 4,
  distance_km REAL NOT NULL,
  estimated_total_fare INTEGER NOT NULL,
  origin_lat REAL NOT NULL,
  origin_lng REAL NOT NULL,
  dest_lat REAL NOT NULL,
  dest_lng REAL NOT NULL,
  status TEXT NOT NULL DEFAULT 'open',
  notes TEXT DEFAULT '',
  is_demo INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_cab_groups_airport ON cab_groups(airport_code, status);

-- 14. cab_members
CREATE TABLE IF NOT EXISTS cab_members (
  id TEXT PRIMARY KEY,
  cab_group_id TEXT NOT NULL REFERENCES cab_groups(id) ON DELETE CASCADE,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  role TEXT NOT NULL DEFAULT 'passenger',
  seats INTEGER NOT NULL DEFAULT 1,
  luggage_count INTEGER NOT NULL DEFAULT 1,
  status TEXT NOT NULL DEFAULT 'joined',
  joined_at TEXT NOT NULL,
  UNIQUE(cab_group_id, user_id)
);

-- 15. notifications
CREATE TABLE IF NOT EXISTS notifications (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  category TEXT NOT NULL,
  title TEXT NOT NULL,
  body TEXT NOT NULL,
  link_path TEXT DEFAULT '',
  is_read INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id, is_read, created_at);

-- 16. user_preferences
CREATE TABLE IF NOT EXISTS user_preferences (
  user_id TEXT PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  preferred_budget_min INTEGER NOT NULL DEFAULT 3000,
  preferred_budget_max INTEGER NOT NULL DEFAULT 12000,
  date_flexibility_days INTEGER NOT NULL DEFAULT 2,
  preferred_time_window TEXT NOT NULL DEFAULT 'any',
  travel_style TEXT NOT NULL DEFAULT 'balanced',
  notify_group_joins INTEGER NOT NULL DEFAULT 1,
  notify_messages INTEGER NOT NULL DEFAULT 1,
  notify_ai_matches INTEGER NOT NULL DEFAULT 1,
  notify_quotes INTEGER NOT NULL DEFAULT 1,
  notify_cabs INTEGER NOT NULL DEFAULT 1,
  show_profile_public INTEGER NOT NULL DEFAULT 1,
  allow_message_requests INTEGER NOT NULL DEFAULT 1,
  share_arrival_window INTEGER NOT NULL DEFAULT 1,
  updated_at TEXT NOT NULL
);

-- Safety reports table (supports block/report workflow)
CREATE TABLE IF NOT EXISTS safety_reports (
  id TEXT PRIMARY KEY,
  reporter_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  target_user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  context TEXT NOT NULL,
  reason TEXT NOT NULL,
  created_at TEXT NOT NULL
);

-- 17. drivers (simulated airport transfer drivers for MCP dispatch)
CREATE TABLE IF NOT EXISTS drivers (
  id TEXT PRIMARY KEY,
  full_name TEXT NOT NULL,
  vehicle_model TEXT NOT NULL,
  vehicle_type TEXT NOT NULL,
  seat_capacity INTEGER NOT NULL CHECK (seat_capacity >= 2),
  luggage_capacity INTEGER NOT NULL CHECK (luggage_capacity >= 1),
  airport_code TEXT NOT NULL,
  distance_km REAL NOT NULL DEFAULT 3.0,
  eta_mins INTEGER NOT NULL DEFAULT 10,
  base_fare_per_km REAL NOT NULL DEFAULT 18.0,
  rating REAL NOT NULL DEFAULT 4.7,
  is_available INTEGER NOT NULL DEFAULT 1,
  is_demo INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS idx_drivers_airport_avail ON drivers(airport_code, is_available);

-- 18. driver_assignments (atomic ground-transfer assignments)
CREATE TABLE IF NOT EXISTS driver_assignments (
  id TEXT PRIMARY KEY,
  cab_group_id TEXT REFERENCES cab_groups(id) ON DELETE SET NULL,
  driver_id TEXT NOT NULL REFERENCES drivers(id) ON DELETE RESTRICT,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  flight_id TEXT REFERENCES flights(id) ON DELETE SET NULL,
  destination_area TEXT NOT NULL DEFAULT '',
  passengers INTEGER NOT NULL DEFAULT 1,
  luggage_count INTEGER NOT NULL DEFAULT 1,
  pickup_time TEXT NOT NULL,
  estimated_fare INTEGER NOT NULL,
  status TEXT NOT NULL DEFAULT 'confirmed_demo',
  notes TEXT DEFAULT '',
  is_demo INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_driver_assign_user ON driver_assignments(user_id);
CREATE INDEX IF NOT EXISTS idx_driver_assign_driver ON driver_assignments(driver_id, status);

-- 19. itineraries (complete flight-to-cab connected itineraries)
CREATE TABLE IF NOT EXISTS itineraries (
  id TEXT PRIMARY KEY,
  user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  flight_id TEXT REFERENCES flights(id) ON DELETE SET NULL,
  driver_assignment_id TEXT REFERENCES driver_assignments(id) ON DELETE SET NULL,
  cab_group_id TEXT REFERENCES cab_groups(id) ON DELETE SET NULL,
  origin_code TEXT NOT NULL,
  destination_code TEXT NOT NULL,
  flight_number TEXT DEFAULT '',
  airline TEXT DEFAULT '',
  flight_date TEXT NOT NULL,
  arrival_time TEXT NOT NULL,
  pickup_time TEXT NOT NULL,
  delay_minutes INTEGER NOT NULL DEFAULT 0,
  estimated_total_savings INTEGER NOT NULL DEFAULT 0,
  status TEXT NOT NULL DEFAULT 'confirmed_demo',
  is_demo INTEGER NOT NULL DEFAULT 1,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_itineraries_user ON itineraries(user_id);
"""


def init_db() -> None:
    with tx() as conn:
        conn.executescript(SCHEMA_SQL)


def json_dumps(val: Any) -> str:
    return json.dumps(val, ensure_ascii=False)


def json_loads(val: Any, fallback: Any = None) -> Any:
    if isinstance(val, (list, dict)):
        return val
    if not val:
        return fallback
    try:
        return json.loads(val)
    except Exception:
        return fallback
