"""CrowdTrip AI — Complete Async REST + WebSocket Backend (aiohttp)."""
from __future__ import annotations

import json
import mimetypes
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import httpx
from aiohttp import web

from . import ai_service, config, db, matching, seed, security
from .mcp_client import mcp_client
from .mcp_server import mcp_server
from .realtime import hub

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("image/svg+xml", ".svg")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _json_err(message: str, status: int = 400) -> web.Response:
    return web.json_response({"error": message}, status=status)


def _client_ip(request: web.Request) -> str:
    return request.headers.get("X-Forwarded-For", request.remote or "local").split(",")[0].strip()


async def _parse_json(request: web.Request) -> dict[str, Any]:
    try:
        data = await request.json()
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _get_current_user(request: web.Request) -> dict[str, Any] | None:
    token = request.cookies.get(config.SESSION_COOKIE_NAME)
    if not token:
        auth = request.headers.get("Authorization", "")
        if auth.lower().startswith("bearer "):
            token = auth[7:].strip()
    uid = security.verify_session_token(token)
    if not uid:
        return None
    conn = db.get_conn()
    row = conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone()
    return db.row_to_dict(row)


def _require_user(request: web.Request) -> dict[str, Any]:
    user = _get_current_user(request)
    if not user:
        raise web.HTTPUnauthorized(
            text=json.dumps({"error": "Authentication required. Please log in."}),
            content_type="application/json",
        )
    return user


def _set_session_cookie(resp: web.Response, user_id: str) -> None:
    token = security.create_session_token(user_id)
    resp.set_cookie(
        config.SESSION_COOKIE_NAME,
        token,
        max_age=config.SESSION_TTL_SECONDS,
        httponly=True,
        samesite="Lax",
        secure=config.COOKIE_SECURE,
        path="/",
    )


def _enrich_group(row: dict[str, Any], user_id: str | None = None) -> dict[str, Any]:
    conn = db.get_conn()
    gid = row["id"]
    cnt = conn.execute(
        "SELECT COUNT(*) AS c FROM group_members WHERE group_id = ? AND participation_status <> 'left'",
        (gid,),
    ).fetchone()["c"]
    org = conn.execute("SELECT full_name, verification_status FROM users WHERE id = ?", (row["organiser_id"],)).fetchone()
    conv = conn.execute("SELECT id FROM conversations WHERE group_id = ?", (gid,)).fetchone()

    is_member = False
    member_role = None
    if user_id:
        mem = conn.execute(
            "SELECT role, participation_status FROM group_members WHERE group_id = ? AND user_id = ?",
            (gid, user_id),
        ).fetchone()
        if mem and mem["participation_status"] != "left":
            is_member = True
            member_role = mem["role"]

    indiv = int(row["individual_fare_estimate"])
    grp_est = int(row["group_fare_estimate"])
    savings = max(0, indiv - grp_est)
    req = max(1, int(row["required_members"]))
    progress_pct = min(100, int(round((cnt / req) * 100)))

    return {
        "id": gid,
        "organiser_id": row["organiser_id"],
        "organiser_name": org["full_name"] if org else "Organiser",
        "organiser_verified": bool(org and org["verification_status"] == "verified"),
        "title": row["title"],
        "origin_city": row["origin_city"],
        "origin_code": row["origin_code"],
        "destination_city": row["destination_city"],
        "destination_code": row["destination_code"],
        "departure_date": row["departure_date"],
        "return_date": row["return_date"],
        "preferred_time_window": row["preferred_time_window"],
        "required_members": req,
        "member_count": int(cnt),
        "remaining_needed": max(0, req - int(cnt)),
        "progress_pct": progress_pct,
        "preferred_airline": row["preferred_airline"] or "Any",
        "budget_per_person": int(row["budget_per_person"]),
        "individual_fare_estimate": indiv,
        "group_fare_estimate": grp_est,
        "estimated_savings_pp": savings,
        "price_status": row["price_status"],
        "status": row["status"],
        "preferences": db.json_loads(row["preferences"], []),
        "description": row["description"] or "",
        "origin_lat": row["origin_lat"],
        "origin_lng": row["origin_lng"],
        "dest_lat": row["dest_lat"],
        "dest_lng": row["dest_lng"],
        "conversation_id": conv["id"] if conv else None,
        "is_member": is_member,
        "member_role": member_role,
        "is_demo": bool(row["is_demo"]),
        "created_at": row["created_at"],
    }


def _enrich_cab(row: dict[str, Any], user_id: str | None = None) -> dict[str, Any]:
    conn = db.get_conn()
    cid = row["id"]
    mems = conn.execute(
        """SELECT cm.*, u.full_name, u.home_city, u.verification_status
           FROM cab_members cm JOIN users u ON u.id = cm.user_id
           WHERE cm.cab_group_id = ? AND cm.status <> 'cancelled'""",
        (cid,),
    ).fetchall()
    seats_taken = sum(int(m["seats"]) for m in mems)
    luggage_taken = sum(int(m["luggage_count"]) for m in mems)
    is_member = any(m["user_id"] == user_id for m in mems) if user_id else False
    my_status = next((m["status"] for m in mems if m["user_id"] == user_id), None) if user_id else None
    max_s = int(row["max_seats"])
    total_fare = int(row["estimated_total_fare"])
    per_person = int(round(total_fare / max(1, seats_taken or 1)))
    next_split = int(round(total_fare / max(1, seats_taken + 1 if seats_taken < max_s else seats_taken)))

    return {
        "id": cid,
        "creator_id": row["creator_id"],
        "airport_code": row["airport_code"],
        "airport_name": row["airport_name"],
        "pickup_point": row["pickup_point"],
        "destination_area": row["destination_area"],
        "arrival_time": row["arrival_time"],
        "departure_window_mins": int(row["departure_window_mins"]),
        "vehicle_type": row["vehicle_type"],
        "max_seats": max_s,
        "seats_taken": seats_taken,
        "seats_available": max(0, max_s - seats_taken),
        "luggage_capacity": int(row["luggage_capacity"]),
        "luggage_taken": luggage_taken,
        "distance_km": float(row["distance_km"]),
        "estimated_total_fare": total_fare,
        "per_person_estimate": per_person,
        "per_person_if_joined": next_split,
        "origin_lat": row["origin_lat"],
        "origin_lng": row["origin_lng"],
        "dest_lat": row["dest_lat"],
        "dest_lng": row["dest_lng"],
        "status": row["status"],
        "notes": row["notes"] or "",
        "is_demo": bool(row["is_demo"]),
        "is_member": is_member,
        "my_status": my_status,
        "passengers": [
            {
                "id": m["user_id"],
                "full_name": m["full_name"],
                "home_city": m["home_city"],
                "verification_status": m["verification_status"],
                "role": m["role"],
                "seats": int(m["seats"]),
                "luggage_count": int(m["luggage_count"]),
                "status": m["status"],
            }
            for m in mems
        ],
    }


def _create_notification(user_id: str, category: str, title: str, body: str, link_path: str = "") -> dict[str, Any]:
    nid = db.new_id()
    now = db.now_iso()
    with db.tx() as conn:
        conn.execute(
            "INSERT INTO notifications (id, user_id, category, title, body, link_path, is_read, created_at) VALUES (?,?,?,?,?,?,0,?)",
            (nid, user_id, category, title, body, link_path, now),
        )
    return {"id": nid, "category": category, "title": title, "body": body, "link_path": link_path, "is_read": False, "created_at": now}


def _load_group_polls(group_id: str, user_id: str | None = None) -> list[dict[str, Any]]:
    conn = db.get_conn()
    polls = conn.execute(
        "SELECT p.*, u.full_name AS creator_name FROM polls p JOIN users u ON u.id = p.created_by WHERE p.group_id = ? ORDER BY p.created_at DESC",
        (group_id,),
    ).fetchall()
    out = []
    for p in polls:
        opts = conn.execute("SELECT * FROM poll_options WHERE poll_id = ? ORDER BY sort_order ASC", (p["id"],)).fetchall()
        votes = conn.execute("SELECT option_id, user_id FROM poll_votes WHERE poll_id = ?", (p["id"],)).fetchall()
        counts: dict[str, int] = {}
        my_vote = None
        for v in votes:
            counts[v["option_id"]] = counts.get(v["option_id"], 0) + 1
            if user_id and v["user_id"] == user_id:
                my_vote = v["option_id"]
        total_votes = len(votes)
        out.append({
            "id": p["id"],
            "group_id": p["group_id"],
            "question": p["question"],
            "creator_name": p["creator_name"],
            "is_closed": bool(p["is_closed"]),
            "total_votes": total_votes,
            "my_vote": my_vote,
            "created_at": p["created_at"],
            "options": [
                {
                    "id": o["id"],
                    "option_text": o["option_text"],
                    "votes": counts.get(o["id"], 0),
                    "pct": int(round((counts.get(o["id"], 0) / total_votes) * 100)) if total_votes else 0,
                }
                for o in opts
            ],
        })
    return out


# ---------------------------------------------------------------------------
# Public Config & Auth Endpoints
# ---------------------------------------------------------------------------

async def api_public_config(request: web.Request) -> web.Response:
    return web.json_response({
        "app_name": "CrowdTrip AI",
        "tagline": "Travel Together. Save Together.",
        "gemini_configured": ai_service.is_gemini_configured(),
        "ai_mode_label": "Live Gemini AI" if ai_service.is_gemini_configured() else "Demo AI Mode",
        "mapbox_token": config.MAPBOX_TOKEN or "",
        "maptiler_key": config.MAPTILER_KEY or "",
        "supabase_configured": bool(config.SUPABASE_URL),
        "cities": list(config.CITIES.values()),
        "bengaluru_areas": list(config.BENGALURU_AREAS.keys()),
        "bengaluru_landmarks": config.BENGALURU_LANDMARKS,
    })


async def api_auth_register(request: web.Request) -> web.Response:
    if not security.check_rate_limit(f"reg:{_client_ip(request)}", 12, 60):
        return _json_err("Too many attempts. Please wait a minute.", 429)
    data = await _parse_json(request)
    full_name = security.sanitize_text(data.get("full_name"), 80)
    email = security.sanitize_text(data.get("email"), 120).lower()
    password = str(data.get("password") or "")
    phone = security.sanitize_text(data.get("phone"), 24)
    home_city = security.sanitize_text(data.get("home_city") or "Bengaluru", 60)
    avatar_url = security.sanitize_text(data.get("avatar_url"), 200000)  # optional small data URL

    if len(full_name) < 2:
        return _json_err("Please enter your full name (at least 2 characters).")
    if not security.validate_email(email):
        return _json_err("Please enter a valid email address.")
    pw_err = security.validate_password_strength(password)
    if pw_err:
        return _json_err(pw_err)
    if not security.validate_phone(phone):
        return _json_err("Please enter a valid phone number.")
    if avatar_url and not (avatar_url.startswith("data:image/") or avatar_url.startswith("https://")):
        avatar_url = ""

    conn = db.get_conn()
    if conn.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone():
        return _json_err("An account with this email already exists.", 409)

    uid = db.new_id()
    now = db.now_iso()
    pw_hash = security.hash_password(password)
    with db.tx() as c:
        c.execute(
            """INSERT INTO users (id, email, password_hash, full_name, phone, phone_verified, email_verified,
               avatar_url, bio, home_city, travel_interests, verification_status, onboarding_completed, is_demo, created_at, updated_at)
               VALUES (?,?,?,?,?,0,0,?,'',?,'[]','email_pending',0,0,?,?)""",
            (uid, email, pw_hash, full_name, phone, avatar_url, home_city, now, now),
        )
        c.execute("INSERT INTO user_preferences (user_id, updated_at) VALUES (?,?)", (uid, now))
        c.execute(
            "INSERT INTO notifications (id, user_id, category, title, body, link_path, is_read, created_at) VALUES (?,?,?,?,?,?,0,?)",
            (db.new_id(), uid, "ai_match", "Welcome to CrowdTrip AI!", "Complete your travel preferences so our matching engine can recommend the best cohorts.", "#/explore", now),
        )

    row = db.row_to_dict(conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone())
    resp = web.json_response({"user": security.mask_user_private(row), "message": "Account created! Verification email flow is simulated in demo mode."}, status=201)
    _set_session_cookie(resp, uid)
    return resp


async def api_auth_login(request: web.Request) -> web.Response:
    if not security.check_rate_limit(f"login:{_client_ip(request)}", 20, 60):
        return _json_err("Too many login attempts. Please wait a minute.", 429)
    data = await _parse_json(request)
    email = security.sanitize_text(data.get("email"), 120).lower()
    password = str(data.get("password") or "")
    if not email or not password:
        return _json_err("Email and password are required.")

    conn = db.get_conn()
    row = db.row_to_dict(conn.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone())
    if not row or not security.verify_password(row["password_hash"], password):
        return _json_err("Invalid email or password.", 401)

    resp = web.json_response({"user": security.mask_user_private(row)})
    _set_session_cookie(resp, row["id"])
    return resp


async def api_auth_logout(request: web.Request) -> web.Response:
    resp = web.json_response({"ok": True})
    resp.del_cookie(config.SESSION_COOKIE_NAME, path="/")
    return resp


async def api_auth_me(request: web.Request) -> web.Response:
    user = _get_current_user(request)
    if not user:
        return web.json_response({"user": None}, status=200)
    conn = db.get_conn()
    unread_notif = conn.execute("SELECT COUNT(*) AS c FROM notifications WHERE user_id = ? AND is_read = 0", (user["id"],)).fetchone()["c"]
    unread_msg = conn.execute(
        "SELECT COALESCE(SUM(unread_count), 0) AS c FROM conversation_members WHERE user_id = ? AND member_status <> 'blocked'",
        (user["id"],),
    ).fetchone()["c"]
    prefs = db.row_to_dict(conn.execute("SELECT * FROM user_preferences WHERE user_id = ?", (user["id"],)).fetchone())
    return web.json_response({
        "user": security.mask_user_private(user),
        "unread_notifications": int(unread_notif),
        "unread_messages": int(unread_msg),
        "preferences": prefs,
    })


async def api_auth_forgot_password(request: web.Request) -> web.Response:
    data = await _parse_json(request)
    email = security.sanitize_text(data.get("email"), 120).lower()
    if not security.validate_email(email):
        return _json_err("Please enter a valid email address.")
    # Honest demo response — never reveals whether an email exists
    return web.json_response({
        "message": "If an account exists for that email, a password reset link would be dispatched. (Demo mode: email delivery is not configured.)"
    })


async def api_auth_onboarding(request: web.Request) -> web.Response:
    user = _require_user(request)
    data = await _parse_json(request)
    home_city = security.sanitize_text(data.get("home_city") or user["home_city"], 60)
    interests = [security.sanitize_text(x, 30).lower() for x in (data.get("travel_interests") or []) if str(x).strip()][:8]
    budget_min = max(1000, min(50000, int(data.get("preferred_budget_min") or 3000)))
    budget_max = max(budget_min, min(100000, int(data.get("preferred_budget_max") or 10000)))
    time_win = security.sanitize_text(data.get("preferred_time_window") or "morning", 20)
    style = security.sanitize_text(data.get("travel_style") or "balanced", 20)
    now = db.now_iso()

    with db.tx() as conn:
        conn.execute(
            "UPDATE users SET home_city = ?, travel_interests = ?, onboarding_completed = 1, updated_at = ? WHERE id = ?",
            (home_city, db.json_dumps(interests), now, user["id"]),
        )
        conn.execute(
            """UPDATE user_preferences SET preferred_budget_min = ?, preferred_budget_max = ?,
               preferred_time_window = ?, travel_style = ?, updated_at = ? WHERE user_id = ?""",
            (budget_min, budget_max, time_win, style, now, user["id"]),
        )
    row = db.row_to_dict(db.get_conn().execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone())
    return web.json_response({"user": security.mask_user_private(row)})


async def api_auth_change_password(request: web.Request) -> web.Response:
    user = _require_user(request)
    data = await _parse_json(request)
    current_pw = str(data.get("current_password") or "")
    new_pw = str(data.get("new_password") or "")
    if not security.verify_password(user["password_hash"], current_pw):
        return _json_err("Current password is incorrect.", 403)
    err = security.validate_password_strength(new_pw)
    if err:
        return _json_err(err)
    with db.tx() as conn:
        conn.execute("UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?", (security.hash_password(new_pw), db.now_iso(), user["id"]))
    return web.json_response({"message": "Password updated successfully."})


# ---------------------------------------------------------------------------
# Dashboard & Groups
# ---------------------------------------------------------------------------

async def api_dashboard(request: web.Request) -> web.Response:
    user = _get_current_user(request)
    uid = user["id"] if user else None
    conn = db.get_conn()
    raw_groups = db.rows_to_dicts(conn.execute("SELECT * FROM travel_groups ORDER BY departure_date ASC").fetchall())
    groups = [_enrich_group(g, uid) for g in raw_groups]

    raw_cabs = db.rows_to_dicts(conn.execute("SELECT * FROM cab_groups WHERE status <> 'cancelled' ORDER BY arrival_time ASC").fetchall())
    cabs = [_enrich_cab(c, uid) for c in raw_cabs]

    user_interests = db.json_loads(user["travel_interests"], []) if user else []
    recommended = matching.score_group_matches(
        {"origin_code": "BLR", "budget": 6500, "flexible_days": 5},
        groups,
        user_interests,
    )[:4]

    total_travellers = sum(g["member_count"] for g in groups)
    total_est_savings = sum(g["estimated_savings_pp"] * g["member_count"] for g in groups)
    flights = db.rows_to_dicts(conn.execute("SELECT * FROM flights ORDER BY individual_fare ASC").fetchall())

    return web.json_response({
        "groups": groups,
        "recommended": recommended,
        "cabs": cabs,
        "flights": flights,
        "stats": {
            "active_groups": len(groups),
            "total_travellers": total_travellers,
            "open_cabs": sum(1 for c in cabs if c["seats_available"] > 0),
            "estimated_network_savings": total_est_savings,
        },
        "destinations": list(config.CITIES.values()),
        "landmarks": config.BENGALURU_LANDMARKS,
        "ai_mode_label": "Live Gemini AI" if ai_service.is_gemini_configured() else "Demo AI Mode",
    })


async def api_groups_list(request: web.Request) -> web.Response:
    user = _get_current_user(request)
    uid = user["id"] if user else None
    q = request.query
    origin = q.get("origin", "").strip().upper()
    dest = q.get("destination", "").strip().upper()
    dep_date = q.get("date", "").strip()
    max_budget = q.get("max_budget", "").strip()
    min_members = q.get("min_members", "").strip()
    status = q.get("status", "").strip().lower()
    search = q.get("q", "").strip().lower()

    conn = db.get_conn()
    raw = db.rows_to_dicts(conn.execute("SELECT * FROM travel_groups ORDER BY departure_date ASC").fetchall())
    groups = [_enrich_group(g, uid) for g in raw]

    filtered = []
    for g in groups:
        if origin and g["origin_code"] != origin and origin.lower() not in g["origin_city"].lower():
            continue
        if dest and g["destination_code"] != dest and dest.lower() not in g["destination_city"].lower():
            continue
        if dep_date and g["departure_date"] != dep_date:
            continue
        if max_budget:
            try:
                if g["group_fare_estimate"] > int(max_budget):
                    continue
            except ValueError:
                pass
        if min_members:
            try:
                if g["member_count"] < int(min_members):
                    continue
            except ValueError:
                pass
        if status and status != "all" and g["status"] != status:
            continue
        if search:
            blob = f"{g['title']} {g['origin_city']} {g['destination_city']} {g['origin_code']} {g['destination_code']} {g['preferred_airline']}".lower()
            if search not in blob:
                continue
        filtered.append(g)

    user_interests = db.json_loads(user["travel_interests"], []) if user else []
    ranked = matching.score_group_matches(
        {"origin_code": origin, "destination_code": dest, "departure_date": dep_date, "budget": int(max_budget) if max_budget.isdigit() else 6500},
        filtered,
        user_interests,
    )
    return web.json_response({"groups": ranked, "total": len(ranked)})


async def api_group_detail(request: web.Request) -> web.Response:
    user = _get_current_user(request)
    uid = user["id"] if user else None
    gid = request.match_info["id"]
    conn = db.get_conn()
    row = db.row_to_dict(conn.execute("SELECT * FROM travel_groups WHERE id = ?", (gid,)).fetchone())
    if not row:
        return _json_err("Travel group not found.", 404)

    group = _enrich_group(row, uid)

    # Members (safe public profiles — no private phone/email)
    mem_rows = conn.execute(
        """SELECT u.*, gm.role, gm.participation_status, gm.joined_at,
           (SELECT COUNT(*) FROM group_members gm2 WHERE gm2.user_id = u.id AND gm2.participation_status <> 'left') AS groups_joined
           FROM group_members gm JOIN users u ON u.id = gm.user_id
           WHERE gm.group_id = ? AND gm.participation_status <> 'left'
           ORDER BY CASE WHEN gm.role = 'organiser' THEN 0 ELSE 1 END, gm.joined_at ASC""",
        (gid,),
    ).fetchall()
    members = []
    for r in mem_rows:
        p = security.mask_user_public(dict(r))
        p["role"] = r["role"]
        p["participation_status"] = r["participation_status"]
        p["groups_joined"] = int(r["groups_joined"])
        members.append(p)

    # Matching sample flights
    flights = db.rows_to_dicts(conn.execute(
        "SELECT * FROM flights WHERE origin_code = ? AND destination_code = ? ORDER BY individual_fare ASC",
        (group["origin_code"], group["destination_code"]),
    ).fetchall())

    # Quotes & polls only visible to joined members (organiser/member access control)
    quotes = []
    polls = []
    my_booking = None
    if group["is_member"]:
        quotes = db.rows_to_dicts(conn.execute(
            "SELECT * FROM group_quotes WHERE group_id = ? ORDER BY created_at DESC",
            (gid,),
        ).fetchall())
        polls = _load_group_polls(gid, uid)
        b_row = conn.execute("SELECT * FROM bookings WHERE group_id = ? AND user_id = ? ORDER BY created_at DESC LIMIT 1", (gid, uid)).fetchone()
        my_booking = db.row_to_dict(b_row)

    all_raw = db.rows_to_dicts(conn.execute("SELECT * FROM travel_groups").fetchall())
    all_enriched = [_enrich_group(g, uid) for g in all_raw]
    intelligence = matching.compute_group_intelligence(group, all_enriched)

    return web.json_response({
        "group": group,
        "members": members,
        "flights": flights,
        "quotes": quotes,
        "polls": polls,
        "my_booking": my_booking,
        "intelligence": intelligence,
    })


async def api_group_create(request: web.Request) -> web.Response:
    user = _require_user(request)
    data = await _parse_json(request)
    orig_code = security.sanitize_text(data.get("origin_code") or "BLR", 5).upper()
    dest_code = security.sanitize_text(data.get("destination_code") or "GOI", 5).upper()
    if orig_code not in config.CITIES or dest_code not in config.CITIES:
        return _json_err("Please select valid departure and destination cities.")
    if orig_code == dest_code:
        return _json_err("Departure and destination must be different.")

    dep_date = security.sanitize_text(data.get("departure_date"), 12)
    if not matching.parse_iso_date(dep_date):
        return _json_err("Please enter a valid departure date (YYYY-MM-DD).")
    ret_date = security.sanitize_text(data.get("return_date"), 12) or None

    try:
        required_members = int(data.get("required_members") or 12)
        budget = int(data.get("budget_per_person") or 5000)
    except ValueError:
        return _json_err("Traveller count and budget must be valid numbers.")
    required_members = max(2, min(60, required_members))
    budget = max(1500, min(100000, budget))

    orig = config.CITIES[orig_code]
    dest = config.CITIES[dest_code]
    title = security.sanitize_text(data.get("title"), 90) or f"{orig['city']} → {dest['city']} Group Trip"
    airline = security.sanitize_text(data.get("preferred_airline"), 40)
    time_win = security.sanitize_text(data.get("preferred_time_window") or "morning", 20)
    prefs = [security.sanitize_text(x, 28).lower() for x in (data.get("preferences") or []) if str(x).strip()][:8]
    desc = security.sanitize_text(data.get("description"), 600)

    # Illustrative fare estimate (clearly marked estimated)
    indiv_est = int(round(budget * 1.04 / 50) * 50)
    grp_est = int(round(indiv_est * (0.86 if required_members >= 15 else 0.89) / 50) * 50)

    gid = db.new_id()
    conv_id = db.new_id()
    now = db.now_iso()

    with db.tx() as conn:
        conn.execute(
            """INSERT INTO travel_groups (
               id, organiser_id, title, origin_city, origin_code, destination_city, destination_code,
               departure_date, return_date, preferred_time_window, required_members, preferred_airline,
               budget_per_person, individual_fare_estimate, group_fare_estimate, price_status, status,
               preferences, description, origin_lat, origin_lng, dest_lat, dest_lng, is_demo, created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'estimated','forming',?,?,?,?,?,?,0,?,?)""",
            (
                gid, user["id"], title, orig["city"], orig["code"], dest["city"], dest["code"],
                dep_date, ret_date, time_win, required_members, airline, budget, indiv_est, grp_est,
                db.json_dumps(prefs), desc, orig["airport_lat"], orig["airport_lng"],
                dest["airport_lat"], dest["airport_lng"], now, now,
            ),
        )
        conn.execute(
            "INSERT INTO group_members (id, group_id, user_id, role, participation_status, flexible_days, joined_at) VALUES (?,?,?,'organiser','joined',1,?)",
            (db.new_id(), gid, user["id"], now),
        )
        conn.execute(
            "INSERT INTO conversations (id, type, group_id, title, created_by, created_at, updated_at) VALUES (?,'group',?,?,?,?,?)",
            (conv_id, gid, title, user["id"], now, now),
        )
        conn.execute(
            "INSERT INTO conversation_members (id, conversation_id, user_id, member_status, unread_count, joined_at) VALUES (?,?,?,'accepted',0,?)",
            (db.new_id(), conv_id, user["id"], now),
        )
        conn.execute(
            "INSERT INTO messages (id, conversation_id, sender_id, message_type, body, created_at) VALUES (?,?,?,'system',?,?)",
            (db.new_id(), conv_id, user["id"], f"Group created by {user['full_name']}. Share this cohort with fellow {dest['city']} travellers to reach {required_members} members!", now),
        )

    _create_notification(user["id"], "group_join", f"Group created: {orig['city']} → {dest['city']}", f"You're the organiser of {title}. Invite travellers to hit {required_members} members.", f"#/groups/{gid}")
    row = db.row_to_dict(db.get_conn().execute("SELECT * FROM travel_groups WHERE id = ?", (gid,)).fetchone())
    enriched = _enrich_group(row, user["id"])
    await hub.broadcast_global({"type": "group_updated", "group": enriched})
    return web.json_response({"group": enriched}, status=201)


async def api_group_update(request: web.Request) -> web.Response:
    user = _require_user(request)
    gid = request.match_info["id"]
    conn = db.get_conn()
    row = db.row_to_dict(conn.execute("SELECT * FROM travel_groups WHERE id = ?", (gid,)).fetchone())
    if not row:
        return _json_err("Group not found.", 404)
    if row["organiser_id"] != user["id"]:
        return _json_err("Only the group organiser can update group details.", 403)
    data = await _parse_json(request)
    title = security.sanitize_text(data.get("title") or row["title"], 90)
    desc = security.sanitize_text(data.get("description") if "description" in data else row["description"], 600)
    req_m = max(2, min(60, int(data.get("required_members") or row["required_members"])))
    airline = security.sanitize_text(data.get("preferred_airline") if "preferred_airline" in data else row["preferred_airline"], 40)
    with db.tx() as c:
        c.execute(
            "UPDATE travel_groups SET title = ?, description = ?, required_members = ?, preferred_airline = ?, updated_at = ? WHERE id = ?",
            (title, desc, req_m, airline, db.now_iso(), gid),
        )
    updated = _enrich_group(db.row_to_dict(conn.execute("SELECT * FROM travel_groups WHERE id = ?", (gid,)).fetchone()), user["id"])
    return web.json_response({"group": updated})


async def api_group_join(request: web.Request) -> web.Response:
    user = _require_user(request)
    gid = request.match_info["id"]
    conn = db.get_conn()
    row = db.row_to_dict(conn.execute("SELECT * FROM travel_groups WHERE id = ?", (gid,)).fetchone())
    if not row:
        return _json_err("Travel group not found.", 404)

    existing = conn.execute(
        "SELECT id, participation_status FROM group_members WHERE group_id = ? AND user_id = ?",
        (gid, user["id"]),
    ).fetchone()
    if existing and existing["participation_status"] != "left":
        return _json_err("You have already joined this travel group.", 409)

    conv = conn.execute("SELECT id FROM conversations WHERE group_id = ?", (gid,)).fetchone()
    now = db.now_iso()
    with db.tx() as c:
        if existing:
            c.execute("UPDATE group_members SET participation_status = 'joined', joined_at = ? WHERE id = ?", (now, existing["id"]))
        else:
            c.execute(
                "INSERT INTO group_members (id, group_id, user_id, role, participation_status, flexible_days, joined_at) VALUES (?,?,?,'member','joined',1,?)",
                (db.new_id(), gid, user["id"], now),
            )
        if conv:
            cm = c.execute("SELECT id FROM conversation_members WHERE conversation_id = ? AND user_id = ?", (conv["id"], user["id"])).fetchone()
            if cm:
                c.execute("UPDATE conversation_members SET member_status = 'accepted' WHERE id = ?", (cm["id"],))
            else:
                c.execute(
                    "INSERT INTO conversation_members (id, conversation_id, user_id, member_status, unread_count, joined_at) VALUES (?,?,?,'accepted',0,?)",
                    (db.new_id(), conv["id"], user["id"], now),
                )
            c.execute(
                "INSERT INTO messages (id, conversation_id, sender_id, message_type, body, created_at) VALUES (?,?,?,'system',?,?)",
                (db.new_id(), conv["id"], user["id"], f"{user['full_name']} joined the group!", now),
            )

    updated = _enrich_group(row, user["id"])
    if updated["member_count"] >= updated["required_members"] and row["status"] == "forming":
        with db.tx() as c:
            c.execute("UPDATE travel_groups SET status = 'target_reached', updated_at = ? WHERE id = ?", (now, gid))
        updated["status"] = "target_reached"
        _create_notification(row["organiser_id"], "target_progress", f"Target reached: {updated['title']}", "Your cohort reached its target size — ready to request a group fare quote!", f"#/groups/{gid}")

    if row["organiser_id"] != user["id"]:
        _create_notification(row["organiser_id"], "group_join", f"{user['full_name']} joined {updated['origin_city']} → {updated['destination_city']}", f"Cohort is now at {updated['member_count']}/{updated['required_members']} travellers.", f"#/groups/{gid}")

    notif = _create_notification(user["id"], "group_join", f"Joined {updated['origin_city']} → {updated['destination_city']}", "You now have access to the group chat, polls, and fare updates.", f"#/groups/{gid}")
    await hub.notify_user(user["id"], {"type": "notification", "notification": notif})
    await hub.broadcast_global({"type": "group_updated", "group": updated})
    return web.json_response({"group": updated, "message": f"Joined {updated['title']}!"})


async def api_group_leave(request: web.Request) -> web.Response:
    user = _require_user(request)
    gid = request.match_info["id"]
    conn = db.get_conn()
    mem = conn.execute("SELECT * FROM group_members WHERE group_id = ? AND user_id = ?", (gid, user["id"])).fetchone()
    if not mem or mem["participation_status"] == "left":
        return _json_err("You are not a member of this group.", 404)
    if mem["role"] == "organiser":
        return _json_err("Organisers cannot leave their own group directly.", 400)
    with db.tx() as c:
        c.execute("UPDATE group_members SET participation_status = 'left' WHERE id = ?", (mem["id"],))
    row = db.row_to_dict(conn.execute("SELECT * FROM travel_groups WHERE id = ?", (gid,)).fetchone())
    updated = _enrich_group(row, user["id"])
    return web.json_response({"group": updated, "message": "You have left the group."})


# ---------------------------------------------------------------------------
# AI Matching, Intelligence, Assistant & Coordinator
# ---------------------------------------------------------------------------

async def api_ai_match(request: web.Request) -> web.Response:
    user = _get_current_user(request)
    data = await _parse_json(request)
    conn = db.get_conn()
    raw = db.rows_to_dicts(conn.execute("SELECT * FROM travel_groups").fetchall())
    groups = [_enrich_group(g, user["id"] if user else None) for g in raw]
    interests = db.json_loads(user["travel_interests"], []) if user else []
    ranked = matching.score_group_matches(data, groups, interests)
    dest_code = (data.get("destination_code") or "").upper()
    total_matching = sum(g["member_count"] for g in ranked if not dest_code or g["destination_code"] == dest_code)
    return web.json_response({
        "matches": ranked[:8],
        "summary": f"AI found {total_matching} travellers matching your criteria across {len(ranked)} active group(s).",
        "method": "Hybrid deterministic multi-factor + scikit-learn cosine similarity",
    })


async def api_group_intelligence(request: web.Request) -> web.Response:
    user = _get_current_user(request)
    gid = request.match_info["id"]
    conn = db.get_conn()
    row = db.row_to_dict(conn.execute("SELECT * FROM travel_groups WHERE id = ?", (gid,)).fetchone())
    if not row:
        return _json_err("Group not found.", 404)
    all_raw = db.rows_to_dicts(conn.execute("SELECT * FROM travel_groups").fetchall())
    uid = user["id"] if user else None
    all_enriched = [_enrich_group(g, uid) for g in all_raw]
    group = next(g for g in all_enriched if g["id"] == gid)
    intel = matching.compute_group_intelligence(group, all_enriched)
    return web.json_response({"intelligence": intel})


async def api_ai_assistant(request: web.Request) -> web.Response:
    user = _require_user(request)
    if not security.check_rate_limit(f"ai:{user['id']}", 20, 60):
        return _json_err("AI rate limit reached. Please wait a moment.", 429)
    data = await _parse_json(request)
    prompt = security.sanitize_text(data.get("prompt"), 800)
    if not prompt:
        return _json_err("Please enter a travel question.")
    conn = db.get_conn()
    groups = [_enrich_group(g, user["id"]) for g in db.rows_to_dicts(conn.execute("SELECT * FROM travel_groups").fetchall())]
    cabs = [_enrich_cab(c, user["id"]) for c in db.rows_to_dicts(conn.execute("SELECT * FROM cab_groups WHERE status <> 'cancelled'").fetchall())]
    result = await ai_service.answer_assistant(prompt, groups, cabs, user)
    return web.json_response(result)


async def api_group_coordinator(request: web.Request) -> web.Response:
    user = _require_user(request)
    gid = request.match_info["id"]
    conn = db.get_conn()
    # Strict membership verification — AI Coordinator ONLY accesses authorized chat
    mem = conn.execute(
        "SELECT id FROM group_members WHERE group_id = ? AND user_id = ? AND participation_status <> 'left'",
        (gid, user["id"]),
    ).fetchone()
    if not mem:
        return _json_err("Only joined group members can run the AI Coordinator on this group chat.", 403)
    row = db.row_to_dict(conn.execute("SELECT * FROM travel_groups WHERE id = ?", (gid,)).fetchone())
    conv = conn.execute("SELECT id FROM conversations WHERE group_id = ?", (gid,)).fetchone()
    msgs = []
    if conv:
        msgs = db.rows_to_dicts(conn.execute(
            """SELECT m.*, u.full_name AS sender_name FROM messages m
               LEFT JOIN users u ON u.id = m.sender_id
               WHERE m.conversation_id = ? ORDER BY m.created_at ASC""",
            (conv["id"],),
        ).fetchall())
    polls = _load_group_polls(gid, user["id"])
    cab_cnt = conn.execute("SELECT COUNT(*) AS c FROM cab_groups WHERE airport_code = ? AND status = 'open'", (row["origin_code"],)).fetchone()["c"]
    result = await ai_service.summarize_group_chat(_enrich_group(row, user["id"]), msgs, polls, int(cab_cnt))
    return web.json_response(result)


# ---------------------------------------------------------------------------
# Flights, Group Quotations & Bookings
# ---------------------------------------------------------------------------

async def api_flights_list(request: web.Request) -> web.Response:
    orig = request.query.get("origin", "").upper()
    dest = request.query.get("destination", "").upper()
    conn = db.get_conn()
    sql = "SELECT * FROM flights WHERE 1=1"
    params: list[Any] = []
    if orig:
        sql += " AND origin_code = ?"
        params.append(orig)
    if dest:
        sql += " AND destination_code = ?"
        params.append(dest)
    sql += " ORDER BY departure_date ASC, individual_fare ASC"
    return web.json_response({"flights": db.rows_to_dicts(conn.execute(sql, params).fetchall())})


async def api_quote_request(request: web.Request) -> web.Response:
    user = _require_user(request)
    gid = request.match_info["id"]
    data = await _parse_json(request)
    conn = db.get_conn()
    row = db.row_to_dict(conn.execute("SELECT * FROM travel_groups WHERE id = ?", (gid,)).fetchone())
    if not row:
        return _json_err("Group not found.", 404)
    if row["organiser_id"] != user["id"]:
        return _json_err("Only the group organiser can request a group quotation.", 403)
    flight_id = security.sanitize_text(data.get("flight_id"), 60) or None
    flight = db.row_to_dict(conn.execute("SELECT * FROM flights WHERE id = ?", (flight_id,)).fetchone()) if flight_id else None
    airline = (flight["airline"] if flight else row["preferred_airline"] or "Partner Airline") + " (Demo Quote)"
    indiv = int(flight["individual_fare"] if flight else row["individual_fare_estimate"])
    quoted = int(flight["estimated_group_fare"] if flight else row["group_fare_estimate"])
    qid = db.new_id()
    now = db.now_iso()
    valid_until = (datetime.now(timezone.utc) + timedelta(hours=72)).isoformat(timespec="seconds")

    with db.tx() as c:
        c.execute(
            """INSERT INTO group_quotes (id, group_id, flight_id, requested_by, airline, quoted_fare_per_person,
               individual_reference_fare, min_passengers, valid_until, quote_state, provider_reference, notes, is_demo, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,'received_demo',?,?,1,?)""",
            (
                qid, gid, flight_id, user["id"], airline, quoted, indiv,
                max(6, int(row["required_members"] * 0.75)), valid_until,
                f"DEMO-QT-{qid[:6].upper()}",
                "Simulated demo quotation for hackathon walkthrough. No real airline hold or payment is made.",
                now,
            ),
        )
        c.execute("UPDATE travel_groups SET status = 'quoted', price_status = 'quoted', updated_at = ? WHERE id = ?", (now, gid))
        # Notify all members
        mems = c.execute("SELECT user_id FROM group_members WHERE group_id = ? AND participation_status <> 'left'", (gid,)).fetchall()
        for m in mems:
            c.execute(
                "INSERT INTO notifications (id, user_id, category, title, body, link_path, is_read, created_at) VALUES (?,?,?,?,?,?,0,?)",
                (db.new_id(), m["user_id"], "quote_update", f"Demo quote received: {row['origin_city']} → {row['destination_city']}", f"{airline} quoted ₹{quoted:,}/person (vs ₹{indiv:,} individual est.). Review & confirm participation.", f"#/groups/{gid}", now),
            )
    quote = db.row_to_dict(conn.execute("SELECT * FROM group_quotes WHERE id = ?", (qid,)).fetchone())
    return web.json_response({"quote": quote, "message": "Demo quotation generated for review (clearly labeled sample transaction)."}, status=201)


async def api_quote_confirm(request: web.Request) -> web.Response:
    user = _require_user(request)
    gid = request.match_info["id"]
    qid = request.match_info["qid"]
    conn = db.get_conn()
    mem = conn.execute(
        "SELECT * FROM group_members WHERE group_id = ? AND user_id = ? AND participation_status <> 'left'",
        (gid, user["id"]),
    ).fetchone()
    if not mem:
        return _json_err("Join this group before confirming a quotation.", 403)
    quote = db.row_to_dict(conn.execute("SELECT * FROM group_quotes WHERE id = ? AND group_id = ?", (qid, gid)).fetchone())
    if not quote:
        return _json_err("Quotation not found.", 404)

    existing = conn.execute("SELECT * FROM bookings WHERE group_id = ? AND user_id = ? AND booking_status <> 'cancelled'", (gid, user["id"])).fetchone()
    if existing:
        with db.tx() as c:
            c.execute("UPDATE bookings SET booking_status = 'confirmed_demo', quote_id = ?, unit_fare = ?, total_amount = ? WHERE id = ?", (qid, quote["quoted_fare_per_person"], quote["quoted_fare_per_person"], existing["id"]))
            c.execute("UPDATE group_members SET participation_status = 'confirmed_quote' WHERE id = ?", (mem["id"],))
        bid = existing["id"]
    else:
        bid = db.new_id()
        with db.tx() as c:
            c.execute(
                """INSERT INTO bookings (id, group_id, quote_id, user_id, pnr_reference, passengers, unit_fare, total_amount, booking_status, is_demo, created_at)
                   VALUES (?,?,?,?,?,1,?,?,'confirmed_demo',1,?)""",
                (bid, gid, qid, user["id"], f"DEMO-CT-{bid[:6].upper()}", quote["quoted_fare_per_person"], quote["quoted_fare_per_person"], db.now_iso()),
            )
            c.execute("UPDATE group_members SET participation_status = 'confirmed_quote' WHERE id = ?", (mem["id"],))

    _create_notification(user["id"], "booking", "Demo participation confirmed!", f"PNR placeholder recorded at ₹{quote['quoted_fare_per_person']:,}. No real payment charged.", "#/trips")
    booking = db.row_to_dict(conn.execute("SELECT * FROM bookings WHERE id = ?", (bid,)).fetchone())
    return web.json_response({"booking": booking, "message": "Demo booking participation confirmed! (No real payment processed.)"})


async def api_trips(request: web.Request) -> web.Response:
    user = _require_user(request)
    uid = user["id"]
    conn = db.get_conn()
    joined_rows = db.rows_to_dicts(conn.execute(
        """SELECT tg.*, gm.role AS my_role, gm.participation_status
           FROM travel_groups tg JOIN group_members gm ON gm.group_id = tg.id
           WHERE gm.user_id = ? AND gm.participation_status <> 'left'
           ORDER BY tg.departure_date ASC""",
        (uid,),
    ).fetchall())
    joined = []
    created = []
    for r in joined_rows:
        g = _enrich_group(r, uid)
        g["participation_status"] = r["participation_status"]
        joined.append(g)
        if r["organiser_id"] == uid:
            created.append(g)

    bookings = db.rows_to_dicts(conn.execute(
        """SELECT b.*, tg.title, tg.origin_city, tg.destination_city, tg.departure_date, tg.origin_code, tg.destination_code
           FROM bookings b JOIN travel_groups tg ON tg.id = b.group_id
           WHERE b.user_id = ? ORDER BY b.created_at DESC""",
        (uid,),
    ).fetchall())

    cab_rows = db.rows_to_dicts(conn.execute(
        """SELECT cg.* FROM cab_groups cg JOIN cab_members cm ON cm.cab_group_id = cg.id
           WHERE cm.user_id = ? AND cm.status <> 'cancelled' ORDER BY cg.arrival_time ASC""",
        (uid,),
    ).fetchall())
    cabs = [_enrich_cab(c, uid) for c in cab_rows]

    today_str = datetime.now(timezone.utc).date().isoformat()
    return web.json_response({
        "upcoming": [g for g in joined if g["departure_date"] >= today_str and g["status"] != "completed"],
        "joined": joined,
        "created": created,
        "bookings": bookings,
        "cabs": cabs,
        "completed": [g for g in joined if g["departure_date"] < today_str or g["status"] == "completed"],
    })


# ---------------------------------------------------------------------------
# Messaging, DMs, Message Requests, Block/Report & Polls
# ---------------------------------------------------------------------------

async def api_conversations_list(request: web.Request) -> web.Response:
    user = _require_user(request)
    uid = user["id"]
    conn = db.get_conn()
    rows = conn.execute(
        """SELECT c.*, cm.member_status, cm.unread_count
           FROM conversations c JOIN conversation_members cm ON cm.conversation_id = c.id
           WHERE cm.user_id = ? ORDER BY c.updated_at DESC""",
        (uid,),
    ).fetchall()
    out = []
    for r in rows:
        last = conn.execute(
            """SELECT m.body, m.created_at, m.message_type, u.full_name AS sender_name
               FROM messages m LEFT JOIN users u ON u.id = m.sender_id
               WHERE m.conversation_id = ? ORDER BY m.created_at DESC LIMIT 1""",
            (r["id"],),
        ).fetchone()
        other_user = None
        if r["type"] == "direct":
            ou = conn.execute(
                """SELECT u.* FROM conversation_members cm JOIN users u ON u.id = cm.user_id
                   WHERE cm.conversation_id = ? AND cm.user_id <> ? LIMIT 1""",
                (r["id"], uid),
            ).fetchone()
            if ou:
                other_user = security.mask_user_public(dict(ou))
        mem_cnt = conn.execute("SELECT COUNT(*) AS c FROM conversation_members WHERE conversation_id = ?", (r["id"],)).fetchone()["c"]
        out.append({
            "id": r["id"],
            "type": r["type"],
            "group_id": r["group_id"],
            "title": other_user["full_name"] if other_user else r["title"],
            "member_status": r["member_status"],
            "unread_count": int(r["unread_count"]),
            "member_count": int(mem_cnt),
            "other_user": other_user,
            "last_message": dict(last) if last else None,
            "updated_at": r["updated_at"],
        })
    return web.json_response({"conversations": out})


async def api_conversation_start_dm(request: web.Request) -> web.Response:
    user = _require_user(request)
    data = await _parse_json(request)
    target_id = security.sanitize_text(data.get("target_user_id"), 60)
    if not target_id or target_id == user["id"]:
        return _json_err("Invalid recipient.")
    conn = db.get_conn()
    target = conn.execute("SELECT * FROM users WHERE id = ?", (target_id,)).fetchone()
    if not target:
        return _json_err("Traveller not found.", 404)

    existing = conn.execute(
        """SELECT c.id FROM conversations c
           JOIN conversation_members m1 ON m1.conversation_id = c.id AND m1.user_id = ?
           JOIN conversation_members m2 ON m2.conversation_id = c.id AND m2.user_id = ?
           WHERE c.type = 'direct' LIMIT 1""",
        (user["id"], target_id),
    ).fetchone()
    if existing:
        return web.json_response({"conversation_id": existing["id"]})

    cid = db.new_id()
    now = db.now_iso()
    with db.tx() as c:
        c.execute("INSERT INTO conversations (id, type, group_id, title, created_by, created_at, updated_at) VALUES (?,'direct',NULL,?,?,?,?)", (cid, target["full_name"], user["id"], now, now))
        c.execute("INSERT INTO conversation_members (id, conversation_id, user_id, member_status, unread_count, joined_at) VALUES (?,?,?,'accepted',0,?)", (db.new_id(), cid, user["id"], now))
        c.execute("INSERT INTO conversation_members (id, conversation_id, user_id, member_status, unread_count, joined_at) VALUES (?,?,?,'request_pending',0,?)", (db.new_id(), cid, target_id, now))
    return web.json_response({"conversation_id": cid}, status=201)


async def api_conversation_messages(request: web.Request) -> web.Response:
    user = _require_user(request)
    cid = request.match_info["id"]
    conn = db.get_conn()
    mem = conn.execute("SELECT * FROM conversation_members WHERE conversation_id = ? AND user_id = ?", (cid, user["id"])).fetchone()
    if not mem:
        return _json_err("Unauthorized: you are not a member of this conversation.", 403)
    if mem["member_status"] == "blocked":
        return _json_err("You have blocked this conversation.", 403)

    rows = conn.execute(
        """SELECT m.*, u.full_name AS sender_name, u.verification_status AS sender_verified
           FROM messages m LEFT JOIN users u ON u.id = m.sender_id
           WHERE m.conversation_id = ? ORDER BY m.created_at ASC LIMIT 200""",
        (cid,),
    ).fetchall()
    conv = db.row_to_dict(conn.execute("SELECT * FROM conversations WHERE id = ?", (cid,)).fetchone())
    polls = _load_group_polls(conv["group_id"], user["id"]) if conv and conv.get("group_id") else []
    with db.tx() as c:
        c.execute("UPDATE conversation_members SET unread_count = 0, last_read_at = ? WHERE conversation_id = ? AND user_id = ?", (db.now_iso(), cid, user["id"]))
    return web.json_response({
        "messages": [dict(r) for r in rows],
        "polls": polls,
        "conversation": conv,
        "member_status": mem["member_status"],
    })


async def api_conversation_send(request: web.Request) -> web.Response:
    user = _require_user(request)
    cid = request.match_info["id"]
    data = await _parse_json(request)
    body = security.sanitize_text(data.get("body"), 2000)
    mtype = security.sanitize_text(data.get("message_type") or "text", 20)
    if mtype not in ("text", "announcement"):
        mtype = "text"
    if not body:
        return _json_err("Message cannot be empty.")
    conn = db.get_conn()
    mem = conn.execute("SELECT * FROM conversation_members WHERE conversation_id = ? AND user_id = ?", (cid, user["id"])).fetchone()
    if not mem or mem["member_status"] != "accepted":
        return _json_err("You cannot send messages in this conversation.", 403)

    mid = db.new_id()
    now = db.now_iso()
    with db.tx() as c:
        c.execute("INSERT INTO messages (id, conversation_id, sender_id, message_type, body, created_at) VALUES (?,?,?,?,?,?)", (mid, cid, user["id"], mtype, body, now))
        c.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, cid))
        c.execute("UPDATE conversation_members SET unread_count = unread_count + 1 WHERE conversation_id = ? AND user_id <> ? AND member_status <> 'blocked'", (cid, user["id"]))

    msg_obj = {
        "id": mid,
        "conversation_id": cid,
        "sender_id": user["id"],
        "sender_name": user["full_name"],
        "sender_verified": user["verification_status"],
        "message_type": mtype,
        "body": body,
        "created_at": now,
    }
    await hub.broadcast_to_conversation(cid, {"type": "new_message", "message": msg_obj})
    return web.json_response({"message": msg_obj}, status=201)


async def api_conversation_respond(request: web.Request) -> web.Response:
    user = _require_user(request)
    cid = request.match_info["id"]
    data = await _parse_json(request)
    action = data.get("action")
    if action not in ("accept", "block"):
        return _json_err("Action must be 'accept' or 'block'.")
    new_status = "accepted" if action == "accept" else "blocked"
    with db.tx() as c:
        cur = c.execute("UPDATE conversation_members SET member_status = ?, unread_count = 0 WHERE conversation_id = ? AND user_id = ?", (new_status, cid, user["id"]))
        if cur.rowcount == 0:
            return _json_err("Conversation not found.", 404)
    return web.json_response({"member_status": new_status})


async def api_conversation_read(request: web.Request) -> web.Response:
    user = _require_user(request)
    cid = request.match_info["id"]
    with db.tx() as c:
        c.execute("UPDATE conversation_members SET unread_count = 0, last_read_at = ? WHERE conversation_id = ? AND user_id = ?", (db.now_iso(), cid, user["id"]))
    return web.json_response({"ok": True})


async def api_poll_create(request: web.Request) -> web.Response:
    user = _require_user(request)
    gid = request.match_info["id"]
    conn = db.get_conn()
    mem = conn.execute("SELECT id FROM group_members WHERE group_id = ? AND user_id = ? AND participation_status <> 'left'", (gid, user["id"])).fetchone()
    if not mem:
        return _json_err("Only joined group members can create polls.", 403)
    data = await _parse_json(request)
    question = security.sanitize_text(data.get("question"), 160)
    options = [security.sanitize_text(o, 80) for o in (data.get("options") or []) if str(o).strip()][:6]
    if len(question) < 5 or len(options) < 2:
        return _json_err("Please enter a poll question and at least 2 options.")
    conv = conn.execute("SELECT id FROM conversations WHERE group_id = ?", (gid,)).fetchone()
    pid = db.new_id()
    now = db.now_iso()
    with db.tx() as c:
        c.execute("INSERT INTO polls (id, group_id, conversation_id, created_by, question, is_closed, created_at) VALUES (?,?,?,?,?,0,?)", (pid, gid, conv["id"] if conv else None, user["id"], question, now))
        for idx, opt in enumerate(options):
            c.execute("INSERT INTO poll_options (id, poll_id, option_text, sort_order) VALUES (?,?,?,?)", (db.new_id(), pid, opt, idx))
        if conv:
            c.execute("INSERT INTO messages (id, conversation_id, sender_id, message_type, body, created_at) VALUES (?,?,?,'poll_ref',?,?)", (db.new_id(), conv["id"], user["id"], f"New poll: {question}", now))
    polls = _load_group_polls(gid, user["id"])
    if conv:
        await hub.broadcast_to_conversation(conv["id"], {"type": "poll_updated", "group_id": gid})
    return web.json_response({"polls": polls}, status=201)


async def api_poll_vote(request: web.Request) -> web.Response:
    user = _require_user(request)
    pid = request.match_info["id"]
    data = await _parse_json(request)
    oid = security.sanitize_text(data.get("option_id"), 60)
    conn = db.get_conn()
    poll = conn.execute("SELECT * FROM polls WHERE id = ?", (pid,)).fetchone()
    if not poll:
        return _json_err("Poll not found.", 404)
    mem = conn.execute("SELECT id FROM group_members WHERE group_id = ? AND user_id = ? AND participation_status <> 'left'", (poll["group_id"], user["id"])).fetchone()
    if not mem:
        return _json_err("Only group members can vote in this poll.", 403)
    opt = conn.execute("SELECT id FROM poll_options WHERE id = ? AND poll_id = ?", (oid, pid)).fetchone()
    if not opt:
        return _json_err("Invalid poll option.")
    with db.tx() as c:
        existing = c.execute("SELECT id FROM poll_votes WHERE poll_id = ? AND user_id = ?", (pid, user["id"])).fetchone()
        if existing:
            c.execute("UPDATE poll_votes SET option_id = ?, voted_at = ? WHERE id = ?", (oid, db.now_iso(), existing["id"]))
        else:
            c.execute("INSERT INTO poll_votes (id, poll_id, option_id, user_id, voted_at) VALUES (?,?,?,?,?)", (db.new_id(), pid, oid, user["id"], db.now_iso()))
    polls = _load_group_polls(poll["group_id"], user["id"])
    if poll["conversation_id"]:
        await hub.broadcast_to_conversation(poll["conversation_id"], {"type": "poll_updated", "group_id": poll["group_id"]})
    return web.json_response({"polls": polls})


async def api_safety_report(request: web.Request) -> web.Response:
    user = _require_user(request)
    data = await _parse_json(request)
    target_id = security.sanitize_text(data.get("target_user_id"), 60)
    reason = security.sanitize_text(data.get("reason"), 400)
    context = security.sanitize_text(data.get("context") or "messaging", 40)
    if not target_id or not reason:
        return _json_err("Target user and reason are required.")
    with db.tx() as c:
        c.execute("INSERT INTO safety_reports (id, reporter_id, target_user_id, context, reason, created_at) VALUES (?,?,?,?,?,?)", (db.new_id(), user["id"], target_id, context, reason, db.now_iso()))
    return web.json_response({"message": "Report submitted for safety review. Thank you."})


# ---------------------------------------------------------------------------
# Smart Cab Sharing
# ---------------------------------------------------------------------------

async def api_cabs_list(request: web.Request) -> web.Response:
    user = _get_current_user(request)
    uid = user["id"] if user else None
    airport = request.query.get("airport", "").upper()
    area = request.query.get("area", "").strip()
    conn = db.get_conn()
    raw = db.rows_to_dicts(conn.execute("SELECT * FROM cab_groups WHERE status <> 'cancelled' ORDER BY arrival_time ASC").fetchall())
    cabs = [_enrich_cab(c, uid) for c in raw]
    ranked = matching.score_cab_matches({"airport_code": airport, "destination_area": area}, cabs)
    return web.json_response({"cabs": ranked})


async def api_cabs_match(request: web.Request) -> web.Response:
    user = _get_current_user(request)
    data = await _parse_json(request)
    conn = db.get_conn()
    raw = db.rows_to_dicts(conn.execute("SELECT * FROM cab_groups WHERE status <> 'cancelled'").fetchall())
    cabs = [_enrich_cab(c, user["id"] if user else None) for c in raw]
    ranked = matching.score_cab_matches(data, cabs)
    return web.json_response({"matches": ranked})


async def api_cab_create(request: web.Request) -> web.Response:
    user = _require_user(request)
    data = await _parse_json(request)
    airport_code = security.sanitize_text(data.get("airport_code") or "BLR", 5).upper()
    if airport_code not in config.CITIES:
        airport_code = "BLR"
    area = security.sanitize_text(data.get("destination_area") or "Electronic City", 60)
    pickup = security.sanitize_text(data.get("pickup_point") or "T1 Arrivals Gate 2", 80)
    vehicle = security.sanitize_text(data.get("vehicle_type") or "SUV (6-seater)", 40)
    max_seats = max(2, min(6, int(data.get("max_seats") or 4)))
    luggage_cap = max(2, min(8, int(data.get("luggage_capacity") or 4)))
    arrival_time = security.sanitize_text(data.get("arrival_time"), 40) or (datetime.now(timezone.utc) + timedelta(hours=12)).isoformat(timespec="seconds")
    notes = security.sanitize_text(data.get("notes"), 300)

    city = config.CITIES[airport_code]
    area_info = config.BENGALURU_AREAS.get(area, {"lat": city["lat"], "lng": city["lng"], "distance_km": 32.0, "base_fare": 1150})
    orig_coord = _valid_coord(data.get("origin_lat"), data.get("origin_lng"))
    dest_coord = _valid_coord(data.get("dest_lat"), data.get("dest_lng"))
    olat, olng = orig_coord if orig_coord else (city["airport_lat"], city["airport_lng"])
    dlat, dlng = dest_coord if dest_coord else (area_info["lat"], area_info["lng"])
    dist_km = float(data.get("distance_km") or round(max(3.0, matching.haversine_km(olat, olng, dlat, dlng) * 1.25), 1))
    est_fare = int(data.get("estimated_total_fare") or round((180 + dist_km * 24) / 10) * 10)

    cid = db.new_id()
    now = db.now_iso()
    with db.tx() as c:
        c.execute(
            """INSERT INTO cab_groups (id, creator_id, airport_code, airport_name, pickup_point, destination_area,
               arrival_time, departure_window_mins, vehicle_type, max_seats, luggage_capacity, distance_km,
               estimated_total_fare, origin_lat, origin_lng, dest_lat, dest_lng, status, notes, is_demo, created_at)
               VALUES (?,?,?,?,?,?,?,30,?,?,?,?,?,?,?,?,?,'open',?,0,?)""",
            (
                cid, user["id"], airport_code, city["airport"], pickup, area, arrival_time,
                vehicle, max_seats, luggage_cap, dist_km, est_fare,
                olat, olng, dlat, dlng,
                notes or f"Created by {user['full_name']}. Confirm ride split together before booking externally.", now,
            ),
        )
        c.execute(
            "INSERT INTO cab_members (id, cab_group_id, user_id, role, seats, luggage_count, status, joined_at) VALUES (?,?,?,'creator',1,1,'joined',?)",
            (db.new_id(), cid, user["id"], now),
        )
    row = db.row_to_dict(db.get_conn().execute("SELECT * FROM cab_groups WHERE id = ?", (cid,)).fetchone())
    return web.json_response({"cab": _enrich_cab(row, user["id"])}, status=201)


async def api_cab_join(request: web.Request) -> web.Response:
    user = _require_user(request)
    cid = request.match_info["id"]
    data = await _parse_json(request)
    seats = max(1, min(3, int(data.get("seats") or 1)))
    luggage = max(0, min(3, int(data.get("luggage_count") or 1)))
    conn = db.get_conn()
    row = db.row_to_dict(conn.execute("SELECT * FROM cab_groups WHERE id = ?", (cid,)).fetchone())
    if not row:
        return _json_err("Cab group not found.", 404)
    cab = _enrich_cab(row, user["id"])
    if cab["is_member"]:
        return _json_err("You already joined this cab group.", 409)
    if cab["seats_available"] < seats:
        return _json_err("Not enough seats available in this cab.", 409)
    with db.tx() as c:
        existing = c.execute("SELECT id FROM cab_members WHERE cab_group_id = ? AND user_id = ?", (cid, user["id"])).fetchone()
        if existing:
            c.execute("UPDATE cab_members SET status = 'joined', seats = ?, luggage_count = ? WHERE id = ?", (seats, luggage, existing["id"]))
        else:
            c.execute("INSERT INTO cab_members (id, cab_group_id, user_id, role, seats, luggage_count, status, joined_at) VALUES (?,?,?,'passenger',?,?,'joined',?)", (db.new_id(), cid, user["id"], seats, luggage, db.now_iso()))
    updated = _enrich_cab(row, user["id"])
    _create_notification(user["id"], "cab_match", f"Joined shared cab to {updated['destination_area']}", f"Estimated share now ₹{updated['per_person_estimate']:,}/person. No cab is booked automatically.", "#/cabs")
    return web.json_response({"cab": updated, "message": "Joined shared cab group!"})


async def api_cab_confirm(request: web.Request) -> web.Response:
    user = _require_user(request)
    cid = request.match_info["id"]
    with db.tx() as c:
        cur = c.execute("UPDATE cab_members SET status = 'confirmed' WHERE cab_group_id = ? AND user_id = ? AND status <> 'cancelled'", (cid, user["id"]))
        if cur.rowcount == 0:
            return _json_err("Join this cab group first.", 403)
    row = db.row_to_dict(db.get_conn().execute("SELECT * FROM cab_groups WHERE id = ?", (cid,)).fetchone())
    return web.json_response({"cab": _enrich_cab(row, user["id"]), "message": "Participation confirmed (demo — book directly via your preferred cab app when everyone is ready)."})


async def api_cab_cancel(request: web.Request) -> web.Response:
    user = _require_user(request)
    cid = request.match_info["id"]
    with db.tx() as c:
        c.execute("UPDATE cab_members SET status = 'cancelled' WHERE cab_group_id = ? AND user_id = ?", (cid, user["id"]))
    row = db.row_to_dict(db.get_conn().execute("SELECT * FROM cab_groups WHERE id = ?", (cid,)).fetchone())
    return web.json_response({"cab": _enrich_cab(row, user["id"]), "message": "Removed from cab group."})


# ---------------------------------------------------------------------------
# Notifications, Profile & Preferences
# ---------------------------------------------------------------------------

async def api_notifications_list(request: web.Request) -> web.Response:
    user = _require_user(request)
    conn = db.get_conn()
    rows = db.rows_to_dicts(conn.execute(
        "SELECT * FROM notifications WHERE user_id = ? ORDER BY created_at DESC LIMIT 80",
        (user["id"],),
    ).fetchall())
    for r in rows:
        r["is_read"] = bool(r["is_read"])
    unread = sum(1 for r in rows if not r["is_read"])
    return web.json_response({"notifications": rows, "unread": unread})


async def api_notifications_read_all(request: web.Request) -> web.Response:
    user = _require_user(request)
    with db.tx() as c:
        c.execute("UPDATE notifications SET is_read = 1 WHERE user_id = ?", (user["id"],))
    return web.json_response({"ok": True})


async def api_notification_read(request: web.Request) -> web.Response:
    user = _require_user(request)
    nid = request.match_info["id"]
    with db.tx() as c:
        c.execute("UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?", (nid, user["id"]))
    return web.json_response({"ok": True})


async def api_user_public(request: web.Request) -> web.Response:
    _require_user(request)
    uid = request.match_info["id"]
    conn = db.get_conn()
    row = db.row_to_dict(conn.execute("SELECT * FROM users WHERE id = ?", (uid,)).fetchone())
    if not row:
        return _json_err("User not found.", 404)
    profile = security.mask_user_public(row)
    profile["groups_joined"] = conn.execute("SELECT COUNT(*) AS c FROM group_members WHERE user_id = ? AND participation_status <> 'left'", (uid,)).fetchone()["c"]
    profile["groups_created"] = conn.execute("SELECT COUNT(*) AS c FROM travel_groups WHERE organiser_id = ?", (uid,)).fetchone()["c"]
    return web.json_response({"profile": profile})


async def api_profile_update(request: web.Request) -> web.Response:
    user = _require_user(request)
    data = await _parse_json(request)
    full_name = security.sanitize_text(data.get("full_name") or user["full_name"], 80)
    bio = security.sanitize_text(data.get("bio") if "bio" in data else user["bio"], 300)
    home_city = security.sanitize_text(data.get("home_city") or user["home_city"], 60)
    phone = security.sanitize_text(data.get("phone") if "phone" in data else user["phone"], 24)
    interests = [security.sanitize_text(x, 30).lower() for x in (data.get("travel_interests") if "travel_interests" in data else db.json_loads(user["travel_interests"], [])) if str(x).strip()][:8]
    if not security.validate_phone(phone):
        return _json_err("Invalid phone number format.")
    with db.tx() as c:
        c.execute(
            "UPDATE users SET full_name = ?, bio = ?, home_city = ?, phone = ?, travel_interests = ?, updated_at = ? WHERE id = ?",
            (full_name, bio, home_city, phone, db.json_dumps(interests), db.now_iso(), user["id"]),
        )
    row = db.row_to_dict(db.get_conn().execute("SELECT * FROM users WHERE id = ?", (user["id"],)).fetchone())
    return web.json_response({"user": security.mask_user_private(row), "message": "Profile updated."})


async def api_preferences_get(request: web.Request) -> web.Response:
    user = _require_user(request)
    prefs = db.row_to_dict(db.get_conn().execute("SELECT * FROM user_preferences WHERE user_id = ?", (user["id"],)).fetchone())
    return web.json_response({"preferences": prefs})


async def api_preferences_update(request: web.Request) -> web.Response:
    user = _require_user(request)
    data = await _parse_json(request)
    allowed_bool = [
        "notify_group_joins", "notify_messages", "notify_ai_matches", "notify_quotes",
        "notify_cabs", "show_profile_public", "allow_message_requests", "share_arrival_window",
    ]
    conn = db.get_conn()
    cur = db.row_to_dict(conn.execute("SELECT * FROM user_preferences WHERE user_id = ?", (user["id"],)).fetchone()) or {}
    updates = {k: (1 if bool(data.get(k)) else 0) if k in data else cur.get(k, 1) for k in allowed_bool}
    bmin = int(data.get("preferred_budget_min", cur.get("preferred_budget_min", 3000)))
    bmax = int(data.get("preferred_budget_max", cur.get("preferred_budget_max", 12000)))
    style = security.sanitize_text(data.get("travel_style", cur.get("travel_style", "balanced")), 20)
    twin = security.sanitize_text(data.get("preferred_time_window", cur.get("preferred_time_window", "any")), 20)
    flex = max(0, min(14, int(data.get("date_flexibility_days", cur.get("date_flexibility_days", 2)))))

    with db.tx() as c:
        c.execute(
            """UPDATE user_preferences SET
               preferred_budget_min=?, preferred_budget_max=?, date_flexibility_days=?, preferred_time_window=?, travel_style=?,
               notify_group_joins=?, notify_messages=?, notify_ai_matches=?, notify_quotes=?, notify_cabs=?,
               show_profile_public=?, allow_message_requests=?, share_arrival_window=?, updated_at=?
               WHERE user_id=?""",
            (
                bmin, max(bmin, bmax), flex, twin, style,
                updates["notify_group_joins"], updates["notify_messages"], updates["notify_ai_matches"],
                updates["notify_quotes"], updates["notify_cabs"], updates["show_profile_public"],
                updates["allow_message_requests"], updates["share_arrival_window"], db.now_iso(), user["id"],
            ),
        )
    prefs = db.row_to_dict(conn.execute("SELECT * FROM user_preferences WHERE user_id = ?", (user["id"],)).fetchone())
    return web.json_response({"preferences": prefs, "message": "Settings saved."})


# ---------------------------------------------------------------------------
# Middleware & Static SPA Serving
# ---------------------------------------------------------------------------

@web.middleware
async def security_headers_middleware(request: web.Request, handler):
    try:
        resp = await handler(request)
    except web.HTTPException as ex:
        resp = ex
    except Exception:
        resp = _json_err("An unexpected server error occurred.", 500)
    resp.headers["X-Content-Type-Options"] = "nosniff"
    resp.headers["X-Frame-Options"] = "SAMEORIGIN"
    resp.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return resp


# ---------------------------------------------------------------------------
# MCP (Model Context Protocol) & Flight-to-Cab Itinerary Endpoints
# ---------------------------------------------------------------------------

async def api_mcp_rpc(request: web.Request) -> web.Response:
    """HTTP JSON-RPC 2.0 MCP endpoint (`POST /mcp`)."""
    user = _get_current_user(request)
    payload = await _parse_json(request)
    if not payload:
        return web.json_response(
            {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Invalid JSON body"}},
            status=400,
        )
    resp = mcp_server.handle_jsonrpc(payload, user=user)
    return web.json_response(resp)


async def api_mcp_tools(request: web.Request) -> web.Response:
    return web.json_response({
        "protocol_version": "2024-11-05",
        "server": "crowdtrip-mcp-server",
        "tools": mcp_client.list_tools(),
    })


async def api_itineraries_list(request: web.Request) -> web.Response:
    user = _require_user(request)
    conn = db.get_conn()
    rows = conn.execute(
        """SELECT i.*, d.full_name AS driver_name, d.vehicle_model, d.vehicle_type,
                  da.estimated_fare AS cab_estimated_fare, da.destination_area
           FROM itineraries i
           LEFT JOIN driver_assignments da ON da.id = i.driver_assignment_id
           LEFT JOIN drivers d ON d.id = da.driver_id
           WHERE i.user_id = ?
           ORDER BY i.created_at DESC""",
        (user["id"],),
    ).fetchall()
    return web.json_response({"itineraries": [dict(r) for r in rows]})


async def api_itinerary_confirm(request: web.Request) -> web.Response:
    user = _require_user(request)
    data = await _parse_json(request)
    try:
        res = mcp_client.call_tool(
            "assign_driver",
            {
                "driver_id": data.get("driver_id"),
                "flight_id": data.get("flight_id"),
                "cab_group_id": data.get("cab_group_id"),
                "destination_area": data.get("destination_area") or "City Centre",
                "passengers": int(data.get("passengers") or 1),
                "luggage": int(data.get("luggage") or 1),
                "pickup_time": data.get("pickup_time") or "",
                "distance_km": float(data.get("distance_km") or 38.0),
                "confirmed": bool(data.get("confirmed", False)),
            },
            user=user,
        )
        return web.json_response(res, status=201)
    except RuntimeError as exc:
        msg = str(exc)
        code = 409 if ("conflict" in msg.lower() or "double-booking" in msg.lower() or "no longer available" in msg.lower()) else 400
        return _json_err(msg, code)


async def api_itinerary_delay(request: web.Request) -> web.Response:
    user = _require_user(request)
    iid = request.match_info["id"]
    data = await _parse_json(request)
    delay_mins = max(0, min(720, int(data.get("delay_minutes") or 60)))
    try:
        res = mcp_client.call_tool(
            "update_ride",
            {"itinerary_id": iid, "delay_minutes": delay_mins, "confirmed": True},
            user=user,
        )
        return web.json_response(res)
    except RuntimeError as exc:
        return _json_err(str(exc), 400)


# ---------------------------------------------------------------------------
# Real Map Integration APIs (Geocoding, OSRM Road Routing, AI Map Assistant)
# ---------------------------------------------------------------------------

def _valid_coord(lat: Any, lng: Any) -> tuple[float, float] | None:
    try:
        la, lo = float(lat), float(lng)
        if -90.0 <= la <= 90.0 and -180.0 <= lo <= 180.0:
            return la, lo
    except (TypeError, ValueError):
        pass
    return None


async def api_map_geocode(request: web.Request) -> web.Response:
    """Real location autocomplete & reverse-geocoding via Photon (OpenStreetMap), with full Bengaluru localities."""
    rev = _valid_coord(request.query.get("lat"), request.query.get("lng"))
    if rev:
        # Reverse-geocode map click to nearest Bengaluru locality or Photon OSM street
        best_name = f"{rev[0]:.4f}, {rev[1]:.4f}"
        best_dist = 999.0
        for name, info in config.BENGALURU_AREAS.items():
            d = matching.haversine_km(rev[0], rev[1], info["lat"], info["lng"])
            if d < best_dist:
                best_dist = d
                best_name = name
        label = best_name if best_dist <= 3.5 else f"Near {best_name} ({rev[0]:.4f}, {rev[1]:.4f})"
        try:
            async with httpx.AsyncClient(timeout=4.0) as client:
                r = await client.get("https://photon.komoot.io/reverse", params={"lat": rev[0], "lon": rev[1]}, headers={"User-Agent": "CrowdTrip-AI/1.0"})
                if r.status_code == 200:
                    feats = (r.json() or {}).get("features") or []
                    if feats:
                        props = feats[0].get("properties") or {}
                        parts = [props.get("name") or props.get("street"), props.get("suburb") or props.get("district") or best_name]
                        lbl = ", ".join(p for p in parts if p)
                        if lbl:
                            label = lbl
        except Exception:
            pass
        return web.json_response({"results": [{"name": label, "short": label.split(",")[0], "lat": rev[0], "lng": rev[1], "source": "map_pick"}]})

    q = security.sanitize_text(request.query.get("q"), 100)
    scope = security.sanitize_text(request.query.get("scope") or "", 20).lower()
    if not q:
        local_list = [
            {"name": f"{name} ({info.get('zone', 'Bengaluru')})", "short": name, "category": info.get("zone", "locality"), "lat": info["lat"], "lng": info["lng"], "source": "bengaluru_catalog"}
            for name, info in config.BENGALURU_AREAS.items()
        ]
        return web.json_response({
            "results": local_list[:14] if scope == "bengaluru" else [{**lm, "source": "bengaluru_landmark"} for lm in config.BENGALURU_LANDMARKS],
            "source": "bengaluru_catalog",
        })

    q_low = q.lower()
    matched_areas = [
        {"name": f"{name} ({info.get('zone', 'Bengaluru')})", "short": name, "category": info.get("zone", "locality"), "lat": info["lat"], "lng": info["lng"], "source": "bengaluru_catalog"}
        for name, info in config.BENGALURU_AREAS.items()
        if q_low in name.lower() or q_low in info.get("zone", "").lower()
    ]
    matched_cities = [] if scope == "bengaluru" else [
        {"name": f"{c['city']} — {c['airport']}", "short": c["city"], "category": "airport", "lat": c["airport_lat"], "lng": c["airport_lng"], "source": "airport_catalog"}
        for c in config.CITIES.values()
        if q_low in c["city"].lower() or q_low in c["code"].lower() or q_low in c["airport"].lower()
    ]

    remote_results: list[dict[str, Any]] = []
    source = "photon_osm"
    try:
        params: dict[str, Any] = {"q": q if "bengaluru" in q_low or scope != "bengaluru" else f"{q}, Bengaluru", "lat": 12.9716, "lon": 77.5946, "limit": 7, "lang": "en"}
        if scope == "bengaluru":
            params["bbox"] = "77.30,12.70,77.95,13.35"
        async with httpx.AsyncClient(timeout=6.0) as client:
            resp = await client.get("https://photon.komoot.io/api/", params=params, headers={"User-Agent": "CrowdTrip-AI/1.0"})
            if resp.status_code == 200:
                feats = (resp.json() or {}).get("features") or []
                for f in feats:
                    coords = (f.get("geometry") or {}).get("coordinates") or []
                    props = f.get("properties") or {}
                    if len(coords) == 2:
                        valid = _valid_coord(coords[1], coords[0])
                        if valid:
                            parts = [props.get("name") or props.get("street"), props.get("suburb") or props.get("city") or props.get("district"), props.get("state")]
                            label = ", ".join(p for p in parts if p)
                            remote_results.append({
                                "name": label or q,
                                "short": props.get("name") or props.get("street") or q,
                                "category": props.get("osm_value") or "place",
                                "lat": valid[0],
                                "lng": valid[1],
                                "source": "photon_osm",
                            })
    except Exception:
        source = "catalog_only"

    combined = []
    seen = set()
    for item in matched_areas + matched_cities + remote_results:
        key = (round(item["lat"], 3), round(item["lng"], 3))
        if key not in seen:
            seen.add(key)
            combined.append(item)
    return web.json_response({"results": combined[:10], "source": source if remote_results else "catalog_only"})


async def api_map_route(request: web.Request) -> web.Response:
    """Real road routing via OSRM supporting alternatives and intermediate shared-cab waypoints."""
    orig = _valid_coord(request.query.get("from_lat"), request.query.get("from_lng"))
    dest = _valid_coord(request.query.get("to_lat"), request.query.get("to_lng"))
    if not orig or not dest:
        return _json_err("Valid from_lat, from_lng, to_lat, to_lng coordinates are required.", 400)

    pts = [f"{orig[1]},{orig[0]}"]
    wp_raw = security.sanitize_text(request.query.get("waypoints") or "", 300)
    if wp_raw:
        for pair in wp_raw.split(";"):
            parts = pair.split(",")
            if len(parts) == 2:
                wp = _valid_coord(parts[0], parts[1])
                if wp:
                    pts.append(f"{wp[1]},{wp[0]}")
    pts.append(f"{dest[1]},{dest[0]}")

    url = f"https://router.project-osrm.org/route/v1/driving/{';'.join(pts)}"
    want_alt = request.query.get("alternatives", "true").lower() != "false" and len(pts) == 2
    try:
        async with httpx.AsyncClient(timeout=8.0) as client:
            resp = await client.get(url, params={"overview": "full", "geometries": "geojson", "alternatives": "true" if want_alt else "false"})
            if resp.status_code != 200:
                return web.json_response({"available": False, "error": f"OSRM routing HTTP {resp.status_code}"}, status=502)
            data = resp.json()
            routes = data.get("routes") or []
            if not routes:
                return web.json_response({"available": False, "error": "No drivable road route returned by OSRM."}, status=404)
            formatted = [
                {
                    "geometry": r["geometry"],
                    "distance_km": round(float(r.get("distance", 0)) / 1000.0, 2),
                    "duration_mins": int(round(float(r.get("duration", 0)) / 60.0)),
                }
                for r in routes[:3]
            ]
            return web.json_response({
                "available": True,
                "source": "osrm_live",
                "geometry": formatted[0]["geometry"],
                "distance_km": formatted[0]["distance_km"],
                "duration_mins": formatted[0]["duration_mins"],
                "alternatives": formatted[1:],
                "attribution": "Road routing © OpenStreetMap / OSRM",
            })
    except Exception as exc:
        return web.json_response({
            "available": False,
            "error": f"Live road routing unavailable right now ({type(exc).__name__}). No synthetic straight-line route is substituted.",
        }, status=503)


async def api_cabs_ai_match(request: web.Request) -> web.Response:
    """AI route matching for Bengaluru cab sharing (proximity + corridor overlap + intermediate pickup suggestions)."""
    user = _get_current_user(request)
    uid = user["id"] if user else None
    data = await _parse_json(request)
    prompt = security.sanitize_text(data.get("prompt"), 400)
    if not prompt:
        return _json_err("Please enter a cab route question.")

    low = prompt.lower()
    conn = db.get_conn()
    raw = db.rows_to_dicts(conn.execute("SELECT * FROM cab_groups WHERE status <> 'cancelled'").fetchall())
    cabs = [_enrich_cab(c, uid) for c in raw]

    # Identify any Bengaluru localities mentioned in order
    found: list[tuple[int, str, dict[str, Any]]] = []
    for name, info in config.BENGALURU_AREAS.items():
        short = name.split(" (")[0].lower()
        idx = low.find(short)
        if idx == -1 and "airport" in short and "bengaluru airport" in low:
            idx = low.find("bengaluru airport")
        if idx != -1:
            found.append((idx, name, info))
    found.sort(key=lambda x: x[0])

    orig_info = found[0] if len(found) >= 2 else None
    dest_info = found[1] if len(found) >= 2 else (found[0] if len(found) == 1 else None)

    scored: list[dict[str, Any]] = []
    for c in cabs:
        score = 40.0
        reasons: list[str] = []
        if orig_info:
            d_orig = matching.haversine_km(orig_info[2]["lat"], orig_info[2]["lng"], c["origin_lat"], c["origin_lng"])
            if d_orig <= 4.5 or orig_info[1].split(" (")[0].lower() in c["pickup_point"].lower():
                score += 28
                reasons.append(f"Pickup near {orig_info[1].split(' (')[0]}")
            elif d_orig <= 10.0:
                score += 12
        if dest_info:
            d_dest = matching.haversine_km(dest_info[2]["lat"], dest_info[2]["lng"], c["dest_lat"], c["dest_lng"])
            if d_dest <= 4.5 or dest_info[1].split(" (")[0].lower() in c["destination_area"].lower():
                score += 30
                reasons.append(f"Drop-off near {dest_info[1].split(' (')[0]}")
            elif d_dest <= 10.0:
                score += 14
                reasons.append(f"Within {d_dest:.1f} km of {dest_info[1].split(' (')[0]}")
        if c["seats_available"] > 0:
            score += 5
            reasons.append(f"{c['seats_available']} seat(s) open")
        item = dict(c)
        item["cab_match_score"] = int(round(min(99, score)))
        item["match_reasons"] = reasons or ["Active Bengaluru shared corridor"]
        scored.append(item)

    scored.sort(key=lambda x: x["cab_match_score"], reverse=True)
    top_matches = scored[:4]

    # Suggest intermediate pickup points along corridor (using real Bengaluru localities near midpoint)
    suggested_pickups: list[dict[str, Any]] = []
    if orig_info and dest_info:
        mid_lat = (orig_info[2]["lat"] + dest_info[2]["lat"]) / 2
        mid_lng = (orig_info[2]["lng"] + dest_info[2]["lng"]) / 2
        nearby = sorted(
            [
                {"name": n, "lat": inf["lat"], "lng": inf["lng"], "dist_km": round(matching.haversine_km(mid_lat, mid_lng, inf["lat"], inf["lng"]), 1)}
                for n, inf in config.BENGALURU_AREAS.items()
                if n not in (orig_info[1], dest_info[1])
            ],
            key=lambda x: x["dist_km"],
        )[:3]
        suggested_pickups = nearby
    elif top_matches:
        c0 = top_matches[0]
        mid_lat = (c0["origin_lat"] + c0["dest_lat"]) / 2
        mid_lng = (c0["origin_lng"] + c0["dest_lng"]) / 2
        suggested_pickups = sorted(
            [{"name": n, "lat": inf["lat"], "lng": inf["lng"], "dist_km": round(matching.haversine_km(mid_lat, mid_lng, inf["lat"], inf["lng"]), 1)} for n, inf in config.BENGALURU_AREAS.items()],
            key=lambda x: x["dist_km"],
        )[:3]

    if "pickup" in low or "suggest" in low:
        names = ", ".join(p["name"] for p in suggested_pickups)
        summary = f"Suggested intermediate shared pickup points along the corridor: {names}."
    elif orig_info and dest_info:
        summary = f"Matched {len(top_matches)} cab group(s) compatible with {orig_info[1].split(' (')[0]} → {dest_info[1].split(' (')[0]}."
    elif dest_info:
        summary = f"Found {len(top_matches)} cab-sharing group(s) near {dest_info[1].split(' (')[0]}."
    else:
        summary = f"Ranked {len(top_matches)} Bengaluru shared cab routes by corridor compatibility."

    return web.json_response({
        "summary": summary,
        "matches": top_matches,
        "highlight_cab_ids": [m["id"] for m in top_matches[:2]],
        "suggested_pickups": suggested_pickups,
        "plan_origin": {"name": orig_info[1], "lat": orig_info[2]["lat"], "lng": orig_info[2]["lng"]} if orig_info else None,
        "plan_dest": {"name": dest_info[1], "lat": dest_info[2]["lat"], "lng": dest_info[2]["lng"]} if dest_info else None,
    })


async def api_map_ai_query(request: web.Request) -> web.Response:
    """Connect the live map to AI + database records + MCP flight search."""
    user = _get_current_user(request)
    uid = user["id"] if user else None
    data = await _parse_json(request)
    prompt = security.sanitize_text(data.get("prompt"), 400)
    if not prompt:
        return _json_err("Please enter a map question.")

    low = prompt.lower()
    conn = db.get_conn()
    raw_groups = db.rows_to_dicts(conn.execute("SELECT * FROM travel_groups").fetchall())
    groups = [_enrich_group(g, uid) for g in raw_groups]
    raw_cabs = db.rows_to_dicts(conn.execute("SELECT * FROM cab_groups WHERE status <> 'cancelled'").fetchall())
    cabs = [_enrich_cab(c, uid) for c in raw_cabs]

    dest_map = {
        "bengaluru": "BLR", "bangalore": "BLR", "goa": "GOI", "delhi": "DEL", "mumbai": "BOM",
        "hyderabad": "HYD", "chennai": "MAA", "kochi": "COK", "jaipur": "JAI", "pune": "PNQ", "kolkata": "CCU",
    }
    mentioned = []
    for kw, code in dest_map.items():
        idx = low.find(kw)
        if idx != -1 and code not in [c for _, c in mentioned]:
            mentioned.append((idx, code))
    mentioned.sort(key=lambda x: x[0])

    origin_code = mentioned[0][1] if len(mentioned) >= 2 else None
    dest_code = mentioned[1][1] if len(mentioned) >= 2 else (mentioned[0][1] if len(mentioned) == 1 else None)

    layers = {"flights": True, "cabs": True, "groups": True, "recommendations": True, "heatmap": False}
    highlight_group_ids: list[str] = []
    highlight_cab_ids: list[str] = []
    highlight_flight_codes: list[str] = []
    camera = {"lng": 78.9629, "lat": 20.5937, "zoom": 4.5, "pitch": 26, "bearing": 0}
    tool_calls: list[str] = []
    message = ""

    if any(k in low for k in ("cab", "airport", "electronic city", "whitefield", "indiranagar", "koramangala", "taxi", "ride")):
        layers = {"flights": False, "cabs": True, "groups": False, "recommendations": False, "heatmap": True}
        cab_res = mcp_client.call_tool("match_shared_cab", {"airport_code": "BLR", "passengers": 1}, user=user)
        tool_calls.append("match_shared_cab")
        highlight_cab_ids = [c["id"] for c in cab_res.get("matches", [])]
        camera = {"lng": 77.67, "lat": 13.02, "zoom": 11.2, "pitch": 54, "bearing": -16}
        message = f"Showing {len(cabs)} shared cab-sharing group(s) near Kempegowda International Airport (BLR) with real road routing."
    elif "flight" in low and dest_code:
        orig = origin_code or "BLR"
        layers = {"flights": True, "cabs": False, "groups": True, "recommendations": False, "heatmap": False}
        fl_res = mcp_client.call_tool("search_flights", {"origin": orig, "destination": dest_code, "passengers": 1}, user=user)
        tool_calls.append("search_flights")
        highlight_flight_codes = [orig, dest_code]
        orig_city = config.CITIES[orig]
        dest_city = config.CITIES[dest_code]
        camera = {
            "lng": (orig_city["airport_lng"] + dest_city["airport_lng"]) / 2,
            "lat": (orig_city["airport_lat"] + dest_city["airport_lat"]) / 2,
            "zoom": 5.2,
            "pitch": 34,
            "bearing": 0,
        }
        highlight_group_ids = [g["id"] for g in groups if g["destination_code"] == dest_code]
        message = f"Found {len(fl_res['flights'])} simulated flight option(s) {orig} → {dest_code}. Curved line shows airport-to-airport connection, not live aircraft tracking."
    elif dest_code:
        matched = [g for g in groups if g["destination_code"] == dest_code]
        highlight_group_ids = [g["id"] for g in matched]
        highlight_flight_codes = [dest_code]
        layers = {"flights": True, "cabs": False, "groups": True, "recommendations": True, "heatmap": True}
        dest_city = config.CITIES[dest_code]
        camera = {
            "lng": (77.7066 + dest_city["airport_lng"]) / 2,
            "lat": (13.1986 + dest_city["airport_lat"]) / 2,
            "zoom": 5.4 if dest_code in ("DEL", "JAI", "CCU") else 6.2,
            "pitch": 40,
            "bearing": 0,
        }
        people = sum(g["member_count"] for g in matched)
        message = f"Highlighted {len(matched)} active group(s) with {people} traveller(s) heading to {dest_city['city']}."
    elif any(k in low for k in ("same destination", "recommend", "match", "for me")):
        mt_res = mcp_client.call_tool("find_matching_travellers", {"origin": "BLR", "budget": 6500}, user=user)
        tool_calls.append("find_matching_travellers")
        highlight_group_ids = [m["id"] for m in mt_res.get("matches", [])[:3]]
        layers = {"flights": True, "cabs": False, "groups": True, "recommendations": True, "heatmap": True}
        camera = {"lng": 77.2, "lat": 17.5, "zoom": 5.2, "pitch": 36, "bearing": 0}
        message = f"AI highlighted your top {len(highlight_group_ids)} recommended travel group(s) based on route, budget, and preferences."
    else:
        message = f"Showing Bengaluru 3D hub with {len(groups)} active travel group(s) and {len(cabs)} airport cab-sharing corridor(s)."

    return web.json_response({
        "message": message,
        "layers": layers,
        "camera": camera,
        "highlight_group_ids": highlight_group_ids,
        "highlight_cab_ids": highlight_cab_ids,
        "highlight_flight_codes": highlight_flight_codes,
        "tool_calls": tool_calls,
        "ai_mode": "Live Gemini AI" if ai_service.is_gemini_configured() else "Demo AI + Real DB",
    })


async def serve_spa(request: web.Request) -> web.Response:
    rel = request.match_info.get("path", "").lstrip("/")
    if rel and ".." not in rel:
        candidate = (config.PUBLIC_DIR / rel).resolve()
        if str(candidate).startswith(str(config.PUBLIC_DIR.resolve())) and candidate.is_file():
            ctype, _ = mimetypes.guess_type(str(candidate))
            return web.FileResponse(candidate, headers={"Content-Type": ctype or "application/octet-stream"})
    index = config.PUBLIC_DIR / "index.html"
    return web.FileResponse(index, headers={"Content-Type": "text/html; charset=utf-8"})


def create_app() -> web.Application:
    db.init_db()
    seed.seed_if_empty()

    app = web.Application(middlewares=[security_headers_middleware], client_max_size=2 * 1024 * 1024)
    app.router.add_get("/api/health", lambda req: web.json_response({"status": "ok", "service": "CrowdTrip AI"}))
    app.router.add_get("/api/config/public", api_public_config)

    # Auth
    app.router.add_post("/api/auth/register", api_auth_register)
    app.router.add_post("/api/auth/login", api_auth_login)
    app.router.add_post("/api/auth/logout", api_auth_logout)
    app.router.add_get("/api/auth/me", api_auth_me)
    app.router.add_post("/api/auth/forgot-password", api_auth_forgot_password)
    app.router.add_post("/api/auth/onboarding", api_auth_onboarding)
    app.router.add_post("/api/auth/change-password", api_auth_change_password)

    # Dashboard & Groups
    app.router.add_get("/api/dashboard", api_dashboard)
    app.router.add_get("/api/groups", api_groups_list)
    app.router.add_post("/api/groups", api_group_create)
    app.router.add_get("/api/groups/{id}", api_group_detail)
    app.router.add_patch("/api/groups/{id}", api_group_update)
    app.router.add_post("/api/groups/{id}/join", api_group_join)
    app.router.add_post("/api/groups/{id}/leave", api_group_leave)

    # AI & Intelligence
    app.router.add_post("/api/ai/match", api_ai_match)
    app.router.add_get("/api/groups/{id}/intelligence", api_group_intelligence)
    app.router.add_post("/api/ai/assistant", api_ai_assistant)
    app.router.add_post("/api/groups/{id}/coordinator", api_group_coordinator)

    # Flights, Quotes & Trips
    app.router.add_get("/api/flights", api_flights_list)
    app.router.add_post("/api/groups/{id}/quotes/request", api_quote_request)
    app.router.add_post("/api/groups/{id}/quotes/{qid}/confirm", api_quote_confirm)
    app.router.add_get("/api/trips", api_trips)

    # Communication & Polls
    app.router.add_get("/api/conversations", api_conversations_list)
    app.router.add_post("/api/conversations/direct", api_conversation_start_dm)
    app.router.add_get("/api/conversations/{id}/messages", api_conversation_messages)
    app.router.add_post("/api/conversations/{id}/messages", api_conversation_send)
    app.router.add_post("/api/conversations/{id}/respond", api_conversation_respond)
    app.router.add_post("/api/conversations/{id}/read", api_conversation_read)
    app.router.add_post("/api/groups/{id}/polls", api_poll_create)
    app.router.add_post("/api/polls/{id}/vote", api_poll_vote)
    app.router.add_post("/api/safety/report", api_safety_report)

    # Smart Cab Sharing
    app.router.add_get("/api/cabs", api_cabs_list)
    app.router.add_post("/api/cabs/match", api_cabs_match)
    app.router.add_post("/api/cabs", api_cab_create)
    app.router.add_post("/api/cabs/{id}/join", api_cab_join)
    app.router.add_post("/api/cabs/{id}/confirm", api_cab_confirm)
    app.router.add_post("/api/cabs/{id}/cancel", api_cab_cancel)

    # Notifications, Profile & Preferences
    app.router.add_get("/api/notifications", api_notifications_list)
    app.router.add_post("/api/notifications/read-all", api_notifications_read_all)
    app.router.add_post("/api/notifications/{id}/read", api_notification_read)
    app.router.add_get("/api/users/{id}", api_user_public)
    app.router.add_patch("/api/profile", api_profile_update)
    app.router.add_get("/api/preferences", api_preferences_get)
    app.router.add_patch("/api/preferences", api_preferences_update)

    # Real-time WebSocket
    app.router.add_get("/ws", hub.handle_ws)

    # MCP (Model Context Protocol) & Flight-to-Cab Itineraries
    app.router.add_post("/mcp", api_mcp_rpc)
    app.router.add_get("/api/mcp/tools", api_mcp_tools)
    app.router.add_get("/api/itineraries", api_itineraries_list)
    app.router.add_post("/api/itineraries/confirm", api_itinerary_confirm)
    app.router.add_post("/api/itineraries/{id}/delay", api_itinerary_delay)

    # Real Map APIs (Geocoding, OSRM road routing, AI map query)
    app.router.add_get("/api/map/geocode", api_map_geocode)
    app.router.add_get("/api/map/route", api_map_route)
    app.router.add_post("/api/map/ai-query", api_map_ai_query)
    app.router.add_post("/api/cabs/ai-match", api_cabs_ai_match)

    # Static SPA routes
    app.router.add_get("/", serve_spa)
    app.router.add_get("/{path:.*}", serve_spa)
    return app
