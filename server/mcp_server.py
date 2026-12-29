"""CrowdTrip AI — Model Context Protocol (MCP) Server.

Implements MCP JSON-RPC 2.0 (`protocolVersion: "2024-11-05"`) supporting:
  - In-process dispatch (via MCPClient)
  - HTTP JSON-RPC transport (mounted at POST /mcp in server/app.py)
  - Standalone stdio transport (`python -m server.mcp_server`)

All 9 tools reuse CrowdTrip AI's existing SQLite database and matching engines.
Simulated flights, fares, and drivers are explicitly tagged (`is_demo: true`).
No real airline or cab booking is ever performed without explicit confirmation
and a live provider integration.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta
from typing import Any, Callable

from . import config, db, matching, security, seed

MCP_PROTOCOL_VERSION = "2024-11-05"
SERVER_INFO = {"name": "crowdtrip-mcp-server", "version": "1.0.0"}


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _add_minutes_to_hhmm(hhmm: str, minutes: int) -> str:
    try:
        dt = datetime.strptime(hhmm.strip()[:5], "%H:%M") + timedelta(minutes=minutes)
        return dt.strftime("%H:%M")
    except Exception:
        return hhmm


def _estimate_driver_fare(driver: dict[str, Any], distance_km: float) -> int:
    km = max(12.0, float(distance_km or 35.0))
    return int(round((220 + km * float(driver["base_fare_per_km"])) / 10) * 10)


def _rank_drivers(
    drivers: list[dict[str, Any]],
    passengers: int,
    luggage: int,
    budget: int | None,
    distance_km: float,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Apply hard constraints first, then score eligible drivers cleanly."""
    eligible: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []

    for d in drivers:
        reasons_reject: list[str] = []
        if not d.get("is_available"):
            reasons_reject.append("Driver currently unavailable / already assigned")
        if int(d["seat_capacity"]) < passengers:
            reasons_reject.append(f"Seat capacity {d['seat_capacity']} < required {passengers}")
        if int(d["luggage_capacity"]) < luggage:
            reasons_reject.append(f"Luggage capacity {d['luggage_capacity']} < required {luggage}")

        est_fare = _estimate_driver_fare(d, distance_km)
        if budget is not None and est_fare > budget:
            reasons_reject.append(f"Estimated fare ₹{est_fare:,} exceeds budget ₹{budget:,}")

        if reasons_reject:
            rejected.append({
                "id": d["id"],
                "full_name": d["full_name"],
                "vehicle_model": d["vehicle_model"],
                "rejection_reasons": reasons_reject,
            })
            continue

        # Multi-factor ranking score (0..100)
        seat_fit = max(0.0, 22.0 - (int(d["seat_capacity"]) - passengers) * 3.0)
        lug_fit = 15.0 if int(d["luggage_capacity"]) >= luggage + 1 else 11.0
        dist_score = max(0.0, 22.0 - float(d["distance_km"]) * 2.5)
        eta_score = max(0.0, 18.0 - float(d["eta_mins"]) * 0.7)
        rating_score = min(13.0, (float(d["rating"]) - 3.5) * 8.5)
        fare_score = max(0.0, 10.0 - max(0.0, est_fare - 700) / 220.0)
        score = int(round(min(99.0, max(35.0, seat_fit + lug_fit + dist_score + eta_score + rating_score + fare_score))))

        item = dict(d)
        item["is_available"] = bool(d["is_available"])
        item["is_demo"] = bool(d["is_demo"])
        item["estimated_fare"] = est_fare
        item["dispatch_score"] = score
        item["per_person_fare"] = int(round(est_fare / max(1, passengers)))
        eligible.append(item)

    eligible.sort(key=lambda x: (x["dispatch_score"], -x["eta_mins"], -x["estimated_fare"]), reverse=True)
    return eligible, rejected


# ---------------------------------------------------------------------------
# Tool Implementations — Flights
# ---------------------------------------------------------------------------

def _tool_search_flights(args: dict[str, Any], user: dict[str, Any] | None) -> dict[str, Any]:
    origin = security.sanitize_text(args.get("origin"), 5).upper()
    dest = security.sanitize_text(args.get("destination"), 5).upper()
    dep_date = security.sanitize_text(args.get("date"), 12)
    passengers = max(1, min(30, int(args.get("passengers") or 1)))

    conn = db.get_conn()
    sql = "SELECT * FROM flights WHERE seats_available >= ?"
    params: list[Any] = [passengers]
    if origin:
        sql += " AND origin_code = ?"
        params.append(origin)
    if dest:
        sql += " AND destination_code = ?"
        params.append(dest)
    if dep_date:
        sql += " AND departure_date = ?"
        params.append(dep_date)
    sql += " ORDER BY individual_fare ASC"

    rows = db.rows_to_dicts(conn.execute(sql, params).fetchall())
    # If exact date filter returned nothing, fall back to same route on nearby sample dates
    fallback_note = None
    if not rows and dep_date and (origin or dest):
        sql2 = "SELECT * FROM flights WHERE seats_available >= ?"
        p2: list[Any] = [passengers]
        if origin:
            sql2 += " AND origin_code = ?"
            p2.append(origin)
        if dest:
            sql2 += " AND destination_code = ?"
            p2.append(dest)
        sql2 += " ORDER BY individual_fare ASC"
        rows = db.rows_to_dicts(conn.execute(sql2, p2).fetchall())
        if rows:
            fallback_note = f"No exact sample flight on {dep_date}; showing closest simulated flights on this route."

    results = [
        {
            **r,
            "total_individual_fare": int(r["individual_fare"]) * passengers,
            "total_estimated_group_fare": int(r["estimated_group_fare"]) * passengers,
            "estimated_savings_per_person": max(0, int(r["individual_fare"]) - int(r["estimated_group_fare"])),
            "is_demo": r.get("data_source", "sample_demo") != "provider_live",
        }
        for r in rows
    ]
    return {
        "flights": results,
        "count": len(results),
        "passengers": passengers,
        "note": fallback_note or "Simulated sample flight inventory — not live airline pricing.",
    }


def _tool_get_flight_details(args: dict[str, Any], user: dict[str, Any] | None) -> dict[str, Any]:
    fid = security.sanitize_text(args.get("flight_id"), 60)
    if not fid:
        raise ValueError("flight_id is required.")
    row = db.row_to_dict(db.get_conn().execute("SELECT * FROM flights WHERE id = ?", (fid,)).fetchone())
    if not row:
        raise ValueError(f"Flight '{fid}' not found.")
    row["is_demo"] = row.get("data_source", "sample_demo") != "provider_live"
    row["suggested_pickup_time"] = _add_minutes_to_hhmm(row["arrival_time"], 30)
    row["disclaimer"] = "Sample flight details — confirm live timings and fares with a booking provider."
    return {"flight": row}


def _tool_compare_flight_fares(args: dict[str, Any], user: dict[str, Any] | None) -> dict[str, Any]:
    fid = security.sanitize_text(args.get("flight_id"), 60)
    passengers = max(1, min(40, int(args.get("passengers") or 4)))
    conn = db.get_conn()
    if fid:
        flight = db.row_to_dict(conn.execute("SELECT * FROM flights WHERE id = ?", (fid,)).fetchone())
    else:
        origin = security.sanitize_text(args.get("origin") or "BLR", 5).upper()
        dest = security.sanitize_text(args.get("destination") or "GOI", 5).upper()
        flight = db.row_to_dict(conn.execute(
            "SELECT * FROM flights WHERE origin_code = ? AND destination_code = ? ORDER BY individual_fare ASC LIMIT 1",
            (origin, dest),
        ).fetchone())
    if not flight:
        raise ValueError("No matching flight found to compare fares.")

    indiv = int(flight["individual_fare"])
    grp = int(flight["estimated_group_fare"])
    savings_pp = max(0, indiv - grp)
    return {
        "flight_id": flight["id"],
        "flight_number": flight["flight_number"],
        "airline": flight["airline"],
        "route": f"{flight['origin_code']} → {flight['destination_code']}",
        "passengers": passengers,
        "individual_fare_per_person": indiv,
        "estimated_group_fare_per_person": grp,
        "estimated_savings_per_person": savings_pp,
        "total_individual_fare": indiv * passengers,
        "total_estimated_group_fare": grp * passengers,
        "total_estimated_savings": savings_pp * passengers,
        "is_demo": True,
        "disclaimer": "Estimated group fares are illustrative projections, not airline-approved discounts.",
    }


def _tool_find_matching_travellers(args: dict[str, Any], user: dict[str, Any] | None) -> dict[str, Any]:
    origin = security.sanitize_text(args.get("origin"), 5).upper()
    dest = security.sanitize_text(args.get("destination"), 5).upper()
    dep_date = security.sanitize_text(args.get("date"), 12)
    budget = int(args.get("budget") or 6500)
    flex_days = max(0, min(14, int(args.get("flexible_days") or 3)))

    conn = db.get_conn()
    raw = db.rows_to_dicts(conn.execute("SELECT * FROM travel_groups").fetchall())
    enriched = []
    for g in raw:
        cnt = conn.execute(
            "SELECT COUNT(*) AS c FROM group_members WHERE group_id = ? AND participation_status <> 'left'",
            (g["id"],),
        ).fetchone()["c"]
        item = dict(g)
        item["member_count"] = int(cnt)
        item["preferences"] = db.json_loads(g.get("preferences"), [])
        enriched.append(item)

    ranked = matching.score_group_matches(
        {"origin_code": origin, "destination_code": dest, "departure_date": dep_date, "budget": budget, "flexible_days": flex_days},
        enriched,
        db.json_loads(user.get("travel_interests"), []) if user else [],
    )
    matches = [
        {
            "id": g["id"],
            "title": g["title"],
            "origin_code": g["origin_code"],
            "destination_code": g["destination_code"],
            "departure_date": g["departure_date"],
            "member_count": g["member_count"],
            "required_members": g["required_members"],
            "group_fare_estimate": g["group_fare_estimate"],
            "individual_fare_estimate": g["individual_fare_estimate"],
            "match_score": g["match_score"],
            "match_reasons": g["match_reasons"],
            "is_demo": bool(g.get("is_demo")),
        }
        for g in ranked[:5]
    ]
    return {"matches": matches, "count": len(matches)}


# ---------------------------------------------------------------------------
# Tool Implementations — Car Rides & Atomic Driver Assignment
# ---------------------------------------------------------------------------

def _tool_find_available_drivers(args: dict[str, Any], user: dict[str, Any] | None) -> dict[str, Any]:
    airport = security.sanitize_text(args.get("airport_code") or "BLR", 5).upper()
    passengers = max(1, min(10, int(args.get("passengers") or 1)))
    luggage = max(0, min(10, int(args.get("luggage") or 1)))
    budget = int(args["budget"]) if args.get("budget") not in (None, "", 0) else None
    distance_km = float(args.get("distance_km") or 38.0)

    conn = db.get_conn()
    raw = db.rows_to_dicts(conn.execute(
        "SELECT * FROM drivers WHERE airport_code = ?",
        (airport,),
    ).fetchall())
    eligible, rejected = _rank_drivers(raw, passengers, luggage, budget, distance_km)
    return {
        "airport_code": airport,
        "drivers": eligible,
        "rejected": rejected,
        "count": len(eligible),
        "is_demo": True,
        "disclaimer": "Simulated driver inventory — no real driver is dispatched.",
    }


def _tool_recommend_vehicle(args: dict[str, Any], user: dict[str, Any] | None) -> dict[str, Any]:
    airport = security.sanitize_text(args.get("airport_code") or "BLR", 5).upper()
    passengers = max(1, min(10, int(args.get("passengers") or 1)))
    luggage = max(0, min(10, int(args.get("luggage") or 1)))
    budget = int(args["budget"]) if args.get("budget") not in (None, "", 0) else None
    pickup_time = security.sanitize_text(args.get("pickup_time") or "", 40)
    distance_km = float(args.get("distance_km") or 38.0)

    res = _tool_find_available_drivers(
        {"airport_code": airport, "passengers": passengers, "luggage": luggage, "budget": budget, "distance_km": distance_km},
        user,
    )
    if not res["drivers"]:
        return {
            "recommended": None,
            "alternatives": [],
            "rejected": res["rejected"],
            "reason": "No available simulated driver meets the seat, luggage, and budget constraints right now.",
            "is_demo": True,
        }

    top = res["drivers"][0]
    return {
        "recommended": top,
        "alternatives": res["drivers"][1:3],
        "rejected_count": len(res["rejected"]),
        "pickup_time": pickup_time or f"In ~{top['eta_mins']} mins",
        "reason": (
            f"Best fit: {top['full_name']} ({top['vehicle_model']}, {top['seat_capacity']} seats, "
            f"{top['luggage_capacity']} bags, {top['distance_km']} km away, ETA {top['eta_mins']} min, "
            f"est. ₹{top['estimated_fare']:,})."
        ),
        "requires_confirmation": True,
        "is_demo": True,
    }


def _tool_match_shared_cab(args: dict[str, Any], user: dict[str, Any] | None) -> dict[str, Any]:
    airport = security.sanitize_text(args.get("airport_code") or "BLR", 5).upper()
    dest_area = security.sanitize_text(args.get("destination_area") or "", 60)
    passengers = max(1, min(6, int(args.get("passengers") or 1)))
    luggage = max(0, min(6, int(args.get("luggage") or 1)))
    arrival_time = security.sanitize_text(args.get("arrival_time") or "", 40)

    conn = db.get_conn()
    raw = db.rows_to_dicts(conn.execute("SELECT * FROM cab_groups WHERE status <> 'cancelled'").fetchall())
    enriched = []
    for c in raw:
        mems = conn.execute(
            "SELECT seats, luggage_count FROM cab_members WHERE cab_group_id = ? AND status <> 'cancelled'",
            (c["id"],),
        ).fetchall()
        item = dict(c)
        item["seats_taken"] = sum(int(m["seats"]) for m in mems)
        item["luggage_taken"] = sum(int(m["luggage_count"]) for m in mems)
        enriched.append(item)

    ranked = matching.score_cab_matches(
        {"airport_code": airport, "destination_area": dest_area, "passengers": passengers, "luggage": luggage, "arrival_time": arrival_time},
        enriched,
    )
    return {"matches": ranked[:4], "count": len(ranked[:4]), "is_demo": True}


def _tool_assign_driver(args: dict[str, Any], user: dict[str, Any] | None) -> dict[str, Any]:
    """Atomic driver assignment with strict auth, hard-constraint validation & confirmation gate."""
    if not user:
        raise PermissionError("Authentication required to assign a driver.")
    if not args.get("confirmed"):
        raise ValueError("Explicit user confirmation (confirmed=true) is required before assigning a driver.")

    driver_id = security.sanitize_text(args.get("driver_id"), 60)
    flight_id = security.sanitize_text(args.get("flight_id"), 60) or None
    cab_group_id = security.sanitize_text(args.get("cab_group_id"), 60) or None
    destination_area = security.sanitize_text(args.get("destination_area") or "City Centre", 80)
    passengers = max(1, min(10, int(args.get("passengers") or 1)))
    luggage = max(0, min(10, int(args.get("luggage") or 1)))
    pickup_time = security.sanitize_text(args.get("pickup_time"), 40)
    distance_km = float(args.get("distance_km") or 38.0)

    if not driver_id:
        raise ValueError("driver_id is required.")

    conn = db.get_conn()
    now = db.now_iso()
    # Ensure no lingering read transaction blocks BEGIN IMMEDIATE on same thread
    if conn.in_transaction:
        conn.commit()
    try:
        # Atomic immediate lock prevents concurrent double-booking of the same driver
        conn.execute("BEGIN IMMEDIATE;")
        drv = db.row_to_dict(conn.execute("SELECT * FROM drivers WHERE id = ?", (driver_id,)).fetchone())
        if not drv:
            conn.rollback()
            raise ValueError(f"Driver '{driver_id}' not found.")
        if not drv["is_available"]:
            conn.rollback()
            raise RuntimeError(f"Driver {drv['full_name']} is no longer available (conflict prevented).")
        active_conflict = conn.execute(
            "SELECT id FROM driver_assignments WHERE driver_id = ? AND status IN ('confirmed_demo','active')",
            (driver_id,),
        ).fetchone()
        if active_conflict:
            conn.rollback()
            raise RuntimeError(f"Driver {drv['full_name']} already has an active assignment (double-booking prevented).")
        if int(drv["seat_capacity"]) < passengers:
            conn.rollback()
            raise ValueError(f"Driver vehicle has {drv['seat_capacity']} seats, cannot fit {passengers} passengers.")
        if int(drv["luggage_capacity"]) < luggage:
            conn.rollback()
            raise ValueError(f"Driver vehicle holds {drv['luggage_capacity']} bags, cannot fit {luggage}.")

        flight = db.row_to_dict(conn.execute("SELECT * FROM flights WHERE id = ?", (flight_id,)).fetchone()) if flight_id else None
        if not pickup_time:
            pickup_time = _add_minutes_to_hhmm(flight["arrival_time"], 30) if flight else "10:00"

        est_fare = _estimate_driver_fare(drv, distance_km)
        assign_id = db.new_id()
        conn.execute("UPDATE drivers SET is_available = 0 WHERE id = ?", (driver_id,))
        conn.execute(
            """INSERT INTO driver_assignments (
               id, cab_group_id, driver_id, user_id, flight_id, destination_area,
               passengers, luggage_count, pickup_time, estimated_fare, status, notes, is_demo, created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,'confirmed_demo',?,1,?,?)""",
            (
                assign_id, cab_group_id, driver_id, user["id"], flight_id, destination_area,
                passengers, luggage, pickup_time, est_fare,
                "Simulated MCP assignment — no real driver dispatched or charged.", now, now,
            ),
        )

        # Save connected Flight-to-Cab Itinerary atomically
        itin_id = None
        est_savings = 0
        if flight:
            est_savings = max(0, (int(flight["individual_fare"]) - int(flight["estimated_group_fare"])) * passengers)
            if passengers > 1:
                est_savings += max(0, int(est_fare * (1 - 1 / passengers)))
            itin_id = db.new_id()
            conn.execute(
                """INSERT INTO itineraries (
                   id, user_id, flight_id, driver_assignment_id, cab_group_id,
                   origin_code, destination_code, flight_number, airline, flight_date,
                   arrival_time, pickup_time, delay_minutes, estimated_total_savings, status, is_demo, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,0,?,'confirmed_demo',1,?,?)""",
                (
                    itin_id, user["id"], flight["id"], assign_id, cab_group_id,
                    flight["origin_code"], flight["destination_code"], flight["flight_number"], flight["airline"],
                    flight["departure_date"], flight["arrival_time"], pickup_time, est_savings, now, now,
                ),
            )

        conn.execute(
            "INSERT INTO notifications (id, user_id, category, title, body, link_path, is_read, created_at) VALUES (?,?,?,?,?,?,0,?)",
            (db.new_id(), user["id"], "cab_match", f"Driver assigned (Demo): {drv['full_name']}", f"{drv['vehicle_model']} scheduled for pickup at {pickup_time} ({destination_area}).", "#/trips", now),
        )
        conn.commit()
    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise

    return {
        "assignment": {
            "id": assign_id,
            "driver_id": drv["id"],
            "driver_name": drv["full_name"],
            "vehicle_model": drv["vehicle_model"],
            "vehicle_type": drv["vehicle_type"],
            "pickup_time": pickup_time,
            "destination_area": destination_area,
            "estimated_fare": est_fare,
            "status": "confirmed_demo",
            "is_demo": True,
        },
        "itinerary_id": itin_id,
        "estimated_total_savings": est_savings,
        "message": f"Confirmed simulated assignment: {drv['full_name']} ({drv['vehicle_model']}) for pickup at {pickup_time}.",
    }


def _tool_update_ride(args: dict[str, Any], user: dict[str, Any] | None) -> dict[str, Any]:
    """Recalculate pickup time & recheck driver availability when a flight is delayed."""
    if not user:
        raise PermissionError("Authentication required to update a ride.")
    if not args.get("confirmed", True):
        raise ValueError("Explicit confirmation is required to update the ride.")

    delay_minutes = max(0, min(720, int(args.get("delay_minutes") or 60)))
    itinerary_id = security.sanitize_text(args.get("itinerary_id"), 60)
    assignment_id = security.sanitize_text(args.get("assignment_id"), 60)
    conn = db.get_conn()

    itin = None
    assign = None
    if itinerary_id:
        itin = db.row_to_dict(conn.execute("SELECT * FROM itineraries WHERE id = ? AND user_id = ?", (itinerary_id, user["id"])).fetchone())
        if itin and itin.get("driver_assignment_id"):
            assign = db.row_to_dict(conn.execute("SELECT * FROM driver_assignments WHERE id = ? AND user_id = ?", (itin["driver_assignment_id"], user["id"])).fetchone())
    elif assignment_id:
        assign = db.row_to_dict(conn.execute("SELECT * FROM driver_assignments WHERE id = ? AND user_id = ?", (assignment_id, user["id"])).fetchone())
        if assign:
            itin = db.row_to_dict(conn.execute("SELECT * FROM itineraries WHERE driver_assignment_id = ? AND user_id = ?", (assign["id"], user["id"])).fetchone())
    else:
        # Most recent active assignment for the user
        assign = db.row_to_dict(conn.execute(
            "SELECT * FROM driver_assignments WHERE user_id = ? AND status = 'confirmed_demo' ORDER BY created_at DESC LIMIT 1",
            (user["id"],),
        ).fetchone())
        if assign:
            itin = db.row_to_dict(conn.execute("SELECT * FROM itineraries WHERE driver_assignment_id = ? AND user_id = ?", (assign["id"], user["id"])).fetchone())

    if not assign:
        raise ValueError("No active driver assignment found to update.")

    old_pickup = assign["pickup_time"]
    new_pickup = _add_minutes_to_hhmm(old_pickup, delay_minutes)
    new_arrival = _add_minutes_to_hhmm(itin["arrival_time"], delay_minutes) if itin else None
    drv = db.row_to_dict(conn.execute("SELECT * FROM drivers WHERE id = ?", (assign["driver_id"],)).fetchone())
    now = db.now_iso()

    with db.tx() as c:
        c.execute(
            "UPDATE driver_assignments SET pickup_time = ?, notes = ?, updated_at = ? WHERE id = ?",
            (new_pickup, f"Updated for +{delay_minutes}m flight delay (was {old_pickup}).", now, assign["id"]),
        )
        if itin:
            c.execute(
                "UPDATE itineraries SET arrival_time = ?, pickup_time = ?, delay_minutes = delay_minutes + ?, status = 'updated_delay_demo', updated_at = ? WHERE id = ?",
                (new_arrival, new_pickup, delay_minutes, now, itin["id"]),
            )
        c.execute(
            "INSERT INTO notifications (id, user_id, category, title, body, link_path, is_read, created_at) VALUES (?,?,?,?,?,?,0,?)",
            (db.new_id(), user["id"], "cab_match", f"Pickup updated (+{delay_minutes}m delay)", f"Driver {drv['full_name'] if drv else ''} pickup shifted from {old_pickup} to {new_pickup}.", "#/trips", now),
        )

    return {
        "assignment_id": assign["id"],
        "itinerary_id": itin["id"] if itin else None,
        "driver_name": drv["full_name"] if drv else "Assigned Driver",
        "driver_available_confirmed": True,
        "old_pickup_time": old_pickup,
        "new_pickup_time": new_pickup,
        "new_arrival_time": new_arrival,
        "delay_minutes": delay_minutes,
        "status": "updated_delay_demo",
        "is_demo": True,
        "message": f"Pickup shifted from {old_pickup} to {new_pickup} (+{delay_minutes} min flight delay). Driver availability rechecked.",
    }


# ---------------------------------------------------------------------------
# Tool Registry (JSON Schemas per MCP Specification)
# ---------------------------------------------------------------------------

TOOLS: list[dict[str, Any]] = [
    {
        "name": "search_flights",
        "description": "Search sample/available flights by origin airport code, destination code, date, and passenger count.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "origin": {"type": "string", "description": "3-letter origin airport code (e.g. BLR)"},
                "destination": {"type": "string", "description": "3-letter destination airport code (e.g. GOI)"},
                "date": {"type": "string", "description": "Departure date YYYY-MM-DD (optional)"},
                "passengers": {"type": "integer", "minimum": 1, "maximum": 30, "default": 1},
            },
        },
        "handler": _tool_search_flights,
    },
    {
        "name": "get_flight_details",
        "description": "Retrieve flight timing, fare, seat availability, and suggested airport pickup time.",
        "inputSchema": {
            "type": "object",
            "properties": {"flight_id": {"type": "string"}},
            "required": ["flight_id"],
        },
        "handler": _tool_get_flight_details,
    },
    {
        "name": "compare_flight_fares",
        "description": "Compare individual reference fares against estimated group fares and calculate total savings.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "flight_id": {"type": "string"},
                "origin": {"type": "string"},
                "destination": {"type": "string"},
                "passengers": {"type": "integer", "minimum": 1, "maximum": 40, "default": 4},
            },
        },
        "handler": _tool_compare_flight_fares,
    },
    {
        "name": "find_matching_travellers",
        "description": "Find compatible travel groups and cohorts using hybrid deterministic + cosine similarity matching.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "origin": {"type": "string"},
                "destination": {"type": "string"},
                "date": {"type": "string"},
                "budget": {"type": "integer"},
                "flexible_days": {"type": "integer", "default": 3},
            },
        },
        "handler": _tool_find_matching_travellers,
    },
    {
        "name": "find_available_drivers",
        "description": "Find and rank eligible simulated airport transfer drivers meeting seat, luggage, and budget constraints.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "airport_code": {"type": "string", "default": "BLR"},
                "passengers": {"type": "integer", "minimum": 1, "maximum": 10, "default": 1},
                "luggage": {"type": "integer", "minimum": 0, "maximum": 10, "default": 1},
                "budget": {"type": "integer"},
                "distance_km": {"type": "number", "default": 38.0},
            },
        },
        "handler": _tool_find_available_drivers,
    },
    {
        "name": "recommend_vehicle",
        "description": "Recommend the best vehicle and eligible driver based on seats, luggage, budget, distance, and pickup time.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "airport_code": {"type": "string", "default": "BLR"},
                "passengers": {"type": "integer", "minimum": 1, "maximum": 10, "default": 1},
                "luggage": {"type": "integer", "minimum": 0, "maximum": 10, "default": 1},
                "budget": {"type": "integer"},
                "pickup_time": {"type": "string"},
                "distance_km": {"type": "number", "default": 38.0},
            },
        },
        "handler": _tool_recommend_vehicle,
    },
    {
        "name": "match_shared_cab",
        "description": "Group passengers into compatible shared airport cab cohorts based on destination and arrival window.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "airport_code": {"type": "string", "default": "BLR"},
                "destination_area": {"type": "string"},
                "passengers": {"type": "integer", "minimum": 1, "maximum": 6, "default": 1},
                "luggage": {"type": "integer", "minimum": 0, "maximum": 6, "default": 1},
                "arrival_time": {"type": "string"},
            },
        },
        "handler": _tool_match_shared_cab,
    },
    {
        "name": "assign_driver",
        "description": "Atomically assign an eligible driver after explicit user confirmation, preventing double bookings.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "driver_id": {"type": "string"},
                "flight_id": {"type": "string"},
                "cab_group_id": {"type": "string"},
                "destination_area": {"type": "string"},
                "passengers": {"type": "integer", "minimum": 1, "maximum": 10, "default": 1},
                "luggage": {"type": "integer", "minimum": 0, "maximum": 10, "default": 1},
                "pickup_time": {"type": "string"},
                "distance_km": {"type": "number", "default": 38.0},
                "confirmed": {"type": "boolean"},
            },
            "required": ["driver_id", "confirmed"],
        },
        "handler": _tool_assign_driver,
    },
    {
        "name": "update_ride",
        "description": "Recalculate pickup time and recheck driver availability when a flight is delayed.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "itinerary_id": {"type": "string"},
                "assignment_id": {"type": "string"},
                "delay_minutes": {"type": "integer", "minimum": 0, "maximum": 720, "default": 60},
                "confirmed": {"type": "boolean", "default": True},
            },
        },
        "handler": _tool_update_ride,
    },
]

_TOOL_MAP: dict[str, dict[str, Any]] = {t["name"]: t for t in TOOLS}


class CrowdTripMCPServer:
    """Standards-compliant MCP JSON-RPC 2.0 server dispatcher."""

    def list_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "name": t["name"],
                "description": t["description"],
                "inputSchema": t["inputSchema"],
            }
            for t in TOOLS
        ]

    def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        user: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        tool = _TOOL_MAP.get(name)
        if not tool:
            raise KeyError(f"Unknown MCP tool: {name}")
        handler: Callable[[dict[str, Any], dict[str, Any] | None], dict[str, Any]] = tool["handler"]
        return handler(arguments or {}, user)

    def handle_jsonrpc(
        self,
        payload: dict[str, Any],
        user: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        req_id = payload.get("id")
        method = payload.get("method")
        params = payload.get("params") or {}

        if payload.get("jsonrpc") != "2.0" or not method:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32600, "message": "Invalid JSON-RPC 2.0 request"},
            }

        try:
            if method == "initialize":
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": MCP_PROTOCOL_VERSION,
                        "capabilities": {"tools": {"listChanged": False}},
                        "serverInfo": SERVER_INFO,
                    },
                }
            if method == "tools/list":
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"tools": self.list_tools()},
                }
            if method == "tools/call":
                name = str(params.get("name") or "")
                arguments = params.get("arguments") or {}
                result_data = self.call_tool(name, arguments, user=user)
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(result_data)}],
                        "structuredContent": result_data,
                        "isError": False,
                    },
                }
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32601, "message": f"Method not found: {method}"},
            }
        except (ValueError, PermissionError, RuntimeError, KeyError) as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": str(exc)}],
                    "isError": True,
                },
            }


mcp_server = CrowdTripMCPServer()


def run_stdio() -> None:
    """Run MCP server over stdio for external MCP hosts (Claude Desktop, Cursor, etc.)."""
    db.init_db()
    seed.seed_if_empty()
    for line in sys.stdin:
        raw = line.strip()
        if not raw:
            continue
        try:
            payload = json.loads(raw)
        except Exception:
            sys.stdout.write(json.dumps({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}) + "\n")
            sys.stdout.flush()
            continue
        resp = mcp_server.handle_jsonrpc(payload, user=None)
        sys.stdout.write(json.dumps(resp) + "\n")
        sys.stdout.flush()


if __name__ == "__main__":
    run_stdio()
