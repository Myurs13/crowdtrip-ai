# CrowdTrip AI

**Tagline:** *Travel Together. Save Together.*

A modern, responsive, full-stack group travel booking, hybrid AI traveller matching, and smart airport cab-sharing platform built for hackathon demonstration and real-world extensibility.

---

## Architecture Note

Node.js/npm was not installed in the host environment where this project was created, so CrowdTrip AI is delivered as a **100% runnable, zero-build-step full-stack platform** using the pre-installed **Python 3.13** ecosystem:

- **Backend (`server/`)**: Async `aiohttp` REST API + authenticated WebSocket real-time hub + Argon2id password hashing + HMAC-signed HttpOnly session cookies + sliding-window rate limiting.
- **Database (`server/db.py` & `database/supabase_schema.sql`)**: SQLite locally with all **16 core tables**, foreign keys, and indexes — mirrored identically by a production-ready **Supabase PostgreSQL schema with Row-Level Security (RLS)** in `database/supabase_schema.sql`.
- **AI & Matching (`server/matching.py`, `server/ai_service.py`)**: Hybrid deterministic multi-factor + `scikit-learn` cosine similarity matching engine (never relying on an LLM alone for exact matching), plus optional **Gemini API** integration with a clearly labeled **Demo AI Mode** fallback.
- **Frontend (`public/`)**: Modular ES-module Single Page Application matching the CrowdTrip AI dark cinematic design tokens (`#080B12`, `#111827`, `#171E2B`, `#3478F6`, `#D7FF45`, `#9875FF`, `Inter` + `Manrope`).
- **Real 3D Bengaluru Map (`public/js/map_real.js`)**: Uses official **Mapbox GL JS v3** (`standard` / `standard-satellite` 3D buildings & fog) when `MAPBOX_TOKEN` is set in `.env`, or **MapLibre GL JS v4** with real **OpenFreeMap Dark** vector tiles (real OpenStreetMap 3D building extrusions) and **Esri World Imagery** satellite mode. Location autocomplete uses **Photon (OSM)** biased to Bengaluru, and cab road routing uses live **OSRM** road geometries (`/api/map/route`) — never static images or fake straight-line cab routes. *(Legacy `public/js/map3d.js` is no longer imported anywhere and can be deleted once verified in your browser.)*

---

## Quick Start

```powershell
cd C:\Users\myurs\.gemini\antigravity\scratch\crowdtrip-ai
python run.py
```

Open **http://127.0.0.1:8000** in your browser.

### Hackathon Demo Account
- **Email:** `arjun@crowdtrip.demo`
- **Password:** `CrowdTrip2027`

*(Or click **"Try Hackathon Demo Account"** on the Login screen, or sign up with a brand-new account.)*

---

## Environment Configuration (Optional Live Integrations)

Copy `.env.example` to `.env` to enable live external services:

| Variable | Purpose | Fallback When Unset |
|---|---|---|
| `GEMINI_API_KEY` | Live Gemini responses for AI Travel Assistant & Group Coordinator | Clearly labeled **Demo AI Mode** |
| `GEMINI_MODEL` | Gemini model name (default: `gemini-2.0-flash`) | — |
| `MAPBOX_TOKEN` | Enables **Mapbox GL JS v3** (`standard` / `standard-satellite` 3D buildings & atmosphere) | **MapLibre GL JS v4** + OpenFreeMap Dark 3D vector tiles & Esri World Imagery satellite |
| `MAPTILER_KEY` | Reserved optional tile provider key | — |
| `SUPABASE_URL`, `SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY` | Production PostgreSQL deployment via `database/supabase_schema.sql` | Local SQLite (`data/crowdtrip.db`) |
| `SESSION_SECRET` | Persistent signing secret for session cookies | Ephemeral CSPRNG key on dev startup |

> **Transparency:** Demo fares, simulated group quotations, and booking confirmations are explicitly labeled as illustrative/demo data — CrowdTrip AI never claims unverified airline discounts or auto-books cabs without user confirmation.

---

## Key Workflows Included

1. **Auth & Onboarding**: Welcome screen with live ambient 3D map, Sign up (photo upload, password strength check), Login, Forgot password, Onboarding preferences.
2. **3-Column Cinematic Map Dashboard**: Left sidebar, centre interactive 3D route map (layer chips, floating marker card with Join Group, pan/zoom/tilt/reset), right AI insights & recommended journeys panel.
3. **Explore Groups & Hybrid AI Matching**: Filter by origin, destination, date, budget, min members, and status. Demo `Bengaluru → Goa` cohort (`16/20`, `₹5,000` solo est., `₹4,300` est. group fare, `~₹700` savings). Prevents duplicate membership.
4. **Create Travel Group**: Live estimate preview; auto-creates group page, organiser role, group chat room, and live map route arc.
5. **Group Detail Hub**: 6-step Booking Workflow stepper, AI Booking Intelligence, Sample Flight Options & Demo Quote Request/Confirm, Real-time Group Chat, Polls with live voting, Member Profiles (private DMs & safety reports), and AI Travel Coordinator summary.
6. **AI Travel Assistant**: Purple-gradient chat interface with prompt chips, grounded structured cards, and transparent Live Gemini / Demo AI Mode badge.
7. **Smart Airport Cab Sharing**: 3D extruded city map around Kempegowda Airport (BLR), multi-factor cab matching algorithm, fare split breakdown, create/join/confirm/leave flows.
8. **Messages Hub**: Group chats, private DMs, message requests (accept/block), report modal, unread badges, and WebSocket real-time delivery.
9. **My Trips, Notifications, Profile & Settings**: Full trip tabs, mark-read notification center, edit profile, privacy/notification toggles, password update, and logout.

---

## Running Automated Tests

```powershell
python tests\test_api.py
python tests\test_mcp.py
```

Tests verify health/public config (no secret leakage), authentication, demo login, Goa cohort math, AI matching, duplicate-join prevention, chat & AI Coordinator authorization, poll creation/voting, quote request/confirm flow, AI assistant demo mode + voice intents, cab matching/join/confirm/cancel, unauthorized chat isolation (403), SPA serving, public profile masking, and the full **MCP** JSON-RPC tool discovery/execution, hard-constraint driver filtering, atomic double-booking prevention (`409`), and delayed-flight pickup recalculation workflow.

---

## Model Context Protocol (MCP) Integration

CrowdTrip AI includes a standards-compliant **MCP JSON-RPC 2.0 server** (`protocolVersion: "2024-11-05"`) in `server/mcp_server.py` and client in `server/mcp_client.py` (used by the AI Travel Assistant / TripPilot):

- **HTTP JSON-RPC Transport**: `POST /mcp` (mounted inside `server/app.py`)
- **Tool Catalog Endpoint**: `GET /api/mcp/tools`
- **Standalone stdio Transport** (for external MCP hosts such as Claude Desktop or Cursor):
  ```powershell
  python -m server.mcp_server
  ```

### Available MCP Tools (9)

**Flights**
- `search_flights` — Search simulated flights by origin, destination, date, and passenger count.
- `get_flight_details` — Retrieve timing, fare, seat availability, and suggested airport pickup time.
- `compare_flight_fares` — Compare individual reference fare vs. estimated group fare & total savings.
- `find_matching_travellers` — Find compatible travel cohorts using hybrid deterministic + cosine similarity matching.

**Car Rides & Smart Dispatch**
- `find_available_drivers` — Rank eligible simulated drivers; rejects those failing seat, luggage, availability, or budget hard constraints.
- `recommend_vehicle` — Recommend the best driver/vehicle based on seats, luggage, distance, ETA, and budget.
- `match_shared_cab` — Cluster passengers into compatible shared airport cab cohorts.
- `assign_driver` — Atomically assign an eligible driver inside a `BEGIN IMMEDIATE` transaction (requires auth + `confirmed: true`; prevents double bookings).
- `update_ride` — Recalculate pickup time and recheck driver availability when a flight is delayed.

### Hackathon Demo Flow (Flight → Cab)
1. Open `http://localhost:8000/#/assistant` (log in with `arjun@crowdtrip.demo` / `CrowdTrip2027`).
2. Ask (by text or voice): **"Find a cheap flight from Bengaluru to Goa."** (`search_flights`, `compare_flight_fares`).
3. Ask: **"Assign the best available driver after my flight lands."** (`search_flights`, `get_flight_details`, `recommend_vehicle`).
4. Click **Confirm Driver Assignment** on the card to atomically save the simulated driver & connected itinerary.
5. Open **My Trips → Flight → Cab** (`#/trips`) and click **Simulate +1h Flight Delay** (or ask the assistant **"My flight is delayed by one hour. Update my pickup."**) to trigger `update_ride`.

---

## Database Schema (19 Tables)

All 16 tables exist both in SQLite (`server/db.py`) and Supabase PostgreSQL with RLS (`database/supabase_schema.sql`):
`users`, `travel_groups`, `group_members`, `flights`, `group_quotes`, `bookings`, `conversations`, `conversation_members`, `messages`, `polls`, `poll_options`, `poll_votes`, `cab_groups`, `cab_members`, `notifications`, `user_preferences`.
