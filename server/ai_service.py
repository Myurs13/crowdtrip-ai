"""AI Travel Assistant & Group Chat AI Coordinator.

Uses the live Gemini API when GEMINI_API_KEY is configured on the server.
When unconfigured, clearly indicates Demo AI Mode and produces grounded,
structured responses strictly from database rows the user is authorised to access.
"""
from __future__ import annotations

import re
from typing import Any

import httpx

from . import config
from .matching import compute_group_intelligence
from .mcp_client import mcp_client


def is_gemini_configured() -> bool:
    return bool(config.GEMINI_API_KEY)


async def _call_gemini(system_prompt: str, user_prompt: str) -> str | None:
    if not config.GEMINI_API_KEY:
        return None
    url = (
        f"https://generativelanguage.googleapis.com/v1beta/models/"
        f"{config.GEMINI_MODEL}:generateContent"
    )
    payload = {
        "system_instruction": {"parts": [{"text": system_prompt}]},
        "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
        "generationConfig": {"temperature": 0.55, "maxOutputTokens": 900},
    }
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            resp = await client.post(
                url,
                params={"key": config.GEMINI_API_KEY},
                json=payload,
            )
            if resp.status_code != 200:
                return None
            data = resp.json()
            candidates = data.get("candidates") or []
            if not candidates:
                return None
            parts = candidates[0].get("content", {}).get("parts") or []
            return "".join(p.get("text", "") for p in parts).strip() or None
    except Exception:
        return None


async def answer_assistant(
    prompt: str,
    groups: list[dict[str, Any]],
    cabs: list[dict[str, Any]],
    user: dict[str, Any],
) -> dict[str, Any]:
    """Return structured AI travel assistant reply with grounded cards & honest mode flag."""
    lower = (prompt or "").lower()
    cards: list[dict[str, Any]] = []
    suggestions: list[str] = []
    tool_calls: list[str] = []
    pending_action: dict[str, Any] | None = None

    # Ground cards against real database records
    dest_keywords = {
        "goa": "GOI",
        "delhi": "DEL",
        "mumbai": "BOM",
        "hyderabad": "HYD",
        "chennai": "MAA",
        "kochi": "COK",
        "jaipur": "JAI",
        "pune": "PNQ",
        "kolkata": "CCU",
    }
    matched_dest_code = next((code for kw, code in dest_keywords.items() if kw in lower), None)

    # ---- MCP Tool-Powered Flows (TripPilot) ----
    pax_match = re.search(r"\b(\d+|one|two|three|four|five|six)\s*(?:passenger|passengers|people|traveller|travellers|pax|seats?)\b", lower)
    word_num = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6}
    req_pax = word_num.get(pax_match.group(1), int(pax_match.group(1))) if (pax_match and pax_match.group(1) in word_num) else (int(pax_match.group(1)) if pax_match else 1)

    # 1. Delayed flight pickup update via MCP `update_ride`
    if "delay" in lower or ("delayed" in lower and ("pickup" in lower or "cab" in lower or "flight" in lower)):
        delay_mins = 60
        hr_match = re.search(r"(\d+)\s*(?:hour|hr|hours|hrs)", lower)
        min_match = re.search(r"(\d+)\s*(?:min|minute|minutes)", lower)
        if hr_match:
            delay_mins = int(hr_match.group(1)) * 60
        elif min_match:
            delay_mins = int(min_match.group(1))
        elif "one hour" in lower:
            delay_mins = 60
        try:
            upd = mcp_client.call_tool("update_ride", {"delay_minutes": delay_mins, "confirmed": True}, user=user)
            tool_calls.append("update_ride")
            reply = (
                f"I updated your airport transfer via MCP **`update_ride`** for a **+{delay_mins} min flight delay**.\n\n"
                f"• **Driver:** {upd['driver_name']} (availability rechecked)\n"
                f"• **Previous pickup:** {upd['old_pickup_time']}\n"
                f"• **New pickup:** **{upd['new_pickup_time']}**\n\n"
                f"_Simulated demo update — no real dispatch was modified._"
            )
            cards.append({
                "type": "itinerary",
                "title": f"Pickup Shifted to {upd['new_pickup_time']}",
                "subtitle": f"Driver {upd['driver_name']} • +{delay_mins}m delay handled",
                "metric": f"Was {upd['old_pickup_time']} → Now {upd['new_pickup_time']}",
                "badge": "MCP update_ride",
                "meta": "Driver availability rechecked (Demo)",
                "action_route": "#/trips",
            })
            return {
                "mode": "demo",
                "mode_label": "TripPilot • MCP Tools",
                "reply": reply,
                "spoken_text": re.sub(r"[*_`]+", "", reply).replace("\n", " "),
                "navigate_to": None,
                "cards": cards,
                "tool_calls": tool_calls,
                "pending_action": None,
                "suggestions": ["Open my trips.", "Find a cheap flight from Bengaluru to Goa."],
            }
        except Exception as exc:
            return {
                "mode": "demo",
                "mode_label": "TripPilot • MCP Tools",
                "reply": f"I called MCP **`update_ride`**, but couldn't update a ride: {exc}. First assign a driver from a flight recommendation or on the Cab Sharing page.",
                "spoken_text": "No active driver assignment was found to update yet. Please confirm a driver assignment first.",
                "navigate_to": None,
                "cards": [],
                "tool_calls": ["update_ride"],
                "pending_action": None,
                "suggestions": ["Assign the best available driver after my flight lands."],
            }

    # 2. Automatic driver recommendation / assignment (requires explicit confirmation!)
    if ("assign" in lower and "driver" in lower) or ("best available driver" in lower) or ("recommend" in lower and ("vehicle" in lower or "driver" in lower)):
        dest_code = matched_dest_code or "GOI"
        flights_res = mcp_client.call_tool("search_flights", {"origin": "BLR", "destination": dest_code, "passengers": max(1, req_pax)}, user=user)
        tool_calls.append("search_flights")
        chosen_flight = flights_res["flights"][0] if flights_res.get("flights") else None
        pickup_time = "08:35"
        if chosen_flight:
            det = mcp_client.call_tool("get_flight_details", {"flight_id": chosen_flight["id"]}, user=user)
            tool_calls.append("get_flight_details")
            pickup_time = det["flight"]["suggested_pickup_time"]
        rec = mcp_client.call_tool(
            "recommend_vehicle",
            {"airport_code": dest_code if dest_code in ("BLR", "GOI", "DEL", "BOM", "HYD", "MAA") else "BLR", "passengers": max(1, req_pax), "luggage": max(1, req_pax), "pickup_time": pickup_time},
            user=user,
        )
        tool_calls.append("recommend_vehicle")
        top = rec.get("recommended")
        if top:
            pending_action = {
                "type": "confirm_driver_assignment",
                "driver_id": top["id"],
                "driver_name": top["full_name"],
                "vehicle_model": top["vehicle_model"],
                "flight_id": chosen_flight["id"] if chosen_flight else None,
                "flight_label": f"{chosen_flight['airline']} {chosen_flight['flight_number']} ({chosen_flight['origin_code']}→{chosen_flight['destination_code']})" if chosen_flight else "Airport Transfer",
                "arrival_time": chosen_flight["arrival_time"] if chosen_flight else "",
                "pickup_time": pickup_time,
                "destination_area": "Calangute / North Goa" if dest_code == "GOI" else "City Centre",
                "passengers": max(1, req_pax),
                "luggage": max(1, req_pax),
                "estimated_fare": top["estimated_fare"],
                "distance_km": 38.0,
            }
            cards.append({
                "type": "cab",
                "title": f"{top['full_name']} • {top['vehicle_model']}",
                "subtitle": f"Pickup {pickup_time} • {top['seat_capacity']} seats, {top['luggage_capacity']} bags • ETA {top['eta_mins']} min",
                "metric": f"₹{top['estimated_fare']:,} est. (Dispatch Score {top['dispatch_score']}/100)",
                "badge": "Simulated Driver Match",
                "meta": "Awaiting your explicit confirmation before saving assignment.",
                "action_route": "#/trips",
            })
            reply = (
                f"Using MCP tools (`{'`, `'.join(tool_calls)}`), I matched flight "
                f"**{pending_action['flight_label']}** arriving at **{pending_action['arrival_time'] or 'TBD'}** "
                f"and recommend **{top['full_name']}** driving a **{top['vehicle_model']}** for pickup at **{pickup_time}**.\n\n"
                f"Please click **Confirm Driver Assignment** below to atomically reserve this simulated driver and save the complete Flight → Cab itinerary."
            )
        else:
            reply = f"I checked simulated drivers via MCP, but none meet the seat/luggage constraints right now: {rec.get('reason', '')}"
        return {
            "mode": "demo",
            "mode_label": "TripPilot • MCP Tools",
            "reply": reply,
            "spoken_text": re.sub(r"[*_`]+", "", reply).replace("\n", " "),
            "navigate_to": None,
            "cards": cards,
            "tool_calls": tool_calls,
            "pending_action": pending_action,
            "suggestions": ["My flight is delayed by one hour. Update my pickup.", "Open my trips."],
        }

    # 3. Cheap flight search via MCP `search_flights` + `compare_flight_fares`
    if "flight" in lower or ("cheap" in lower and matched_dest_code):
        dest_code = matched_dest_code or "GOI"
        fl_res = mcp_client.call_tool("search_flights", {"origin": "BLR", "destination": dest_code, "passengers": max(1, req_pax)}, user=user)
        tool_calls.append("search_flights")
        if fl_res["flights"]:
            cmp_res = mcp_client.call_tool("compare_flight_fares", {"flight_id": fl_res["flights"][0]["id"], "passengers": max(2, req_pax)}, user=user)
            tool_calls.append("compare_flight_fares")
            for f in fl_res["flights"][:3]:
                cards.append({
                    "type": "group",
                    "title": f"{f['airline']} {f['flight_number']} ({f['origin_code']}→{f['destination_code']})",
                    "subtitle": f"{f['departure_date']} • {f['departure_time']} → {f['arrival_time']} • {f['seats_available']} seats",
                    "metric": f"₹{f['estimated_group_fare']:,} est. group fare",
                    "meta": f"Solo est. ₹{f['individual_fare']:,} • Save ₹{f['estimated_savings_per_person']:,}/person (Sample Demo)",
                    "badge": "MCP search_flights",
                    "action_route": "#/explore",
                })
            reply = (
                f"I searched simulated flights via MCP **`search_flights`** & **`compare_flight_fares`** and found "
                f"**{len(fl_res['flights'])} option(s)** on **BLR → {dest_code}**. Lowest sample fare is "
                f"**{cmp_res['airline']} {cmp_res['flight_number']}** at **₹{cmp_res['individual_fare_per_person']:,}** solo "
                f"(or **₹{cmp_res['estimated_group_fare_per_person']:,}** est. group fare, saving ~**₹{cmp_res['estimated_savings_per_person']:,}/person**).\n\n"
                f"_Want me to recommend & assign a pickup driver after landing? Just ask!_"
            )
            return {
                "mode": "demo",
                "mode_label": "TripPilot • MCP Tools",
                "reply": reply,
                "spoken_text": re.sub(r"[*_`]+", "", reply).replace("\n", " "),
                "navigate_to": None,
                "cards": cards,
                "tool_calls": tool_calls,
                "pending_action": None,
                "suggestions": ["Assign the best available driver after my flight lands.", "Find a shared cab for four passengers."],
            }

    # Budget filter support (e.g. "budget trips under ₹5,000")
    budget_cap = None
    under_match = re.search(r"(?:under|below|within|less than)\s*(?:₹|rs\.?|inr)?\s*(\d[\d,]{2,5})", lower)
    if under_match:
        budget_cap = int(under_match.group(1).replace(",", ""))

    matched_groups = [
        g for g in groups
        if (not matched_dest_code or g.get("destination_code") == matched_dest_code)
        and (budget_cap is None or g.get("group_fare_estimate", 999999) <= budget_cap)
    ][:3]

    # Navigation intent support (e.g. "Open my trips", "Open cab sharing")
    navigate_to = None
    if any(p in lower for p in ("open my trips", "show my trips", "go to my trips")):
        navigate_to = "#/trips"
    elif any(p in lower for p in ("open explore", "show explore")):
        navigate_to = "#/explore"
    elif any(p in lower for p in ("open cab", "open cab sharing")):
        navigate_to = "#/cabs"
    elif any(p in lower for p in ("open messages", "open chat")):
        navigate_to = "#/messages"

    matched_cabs = [
        c for c in cabs
        if any(tok in lower for tok in ("cab", "airport", "electronic city", "koramangala", "whitefield", "indiranagar", "ride", "taxi"))
        and (
            c.get("destination_area", "").lower() in lower
            or "electronic city" not in lower
            or "electronic" in c.get("destination_area", "").lower()
        )
    ][:3]

    # Build structured cards from live DB data
    if any(k in lower for k in ("cab", "taxi", "ride", "airport", "electronic city")):
        target_cabs = matched_cabs or cabs[:2]
        for c in target_cabs:
            seats_left = max(0, int(c["max_seats"]) - int(c.get("seats_taken", 0)))
            next_split = int(round(c["estimated_total_fare"] / max(1, int(c.get("seats_taken", 0)) + 1)))
            cards.append({
                "type": "cab",
                "id": c["id"],
                "title": f"{c['airport_code']} → {c['destination_area']}",
                "subtitle": f"{c['vehicle_type']} • {seats_left} seat(s) open",
                "metric": f"₹{next_split:,} / person est.",
                "meta": f"Solo est. ₹{c['estimated_total_fare']:,} • Save ₹{max(0, c['estimated_total_fare'] - next_split):,}",
                "badge": "Smart Cab Match",
                "action_route": "#/cabs",
            })

    if "itinerary" in lower or "3-day" in lower or "three-day" in lower or "trip within" in lower or "plan a" in lower:
        budget_match = re.search(r"(?:₹|rs\.?|inr)?\s*(\d[\d,]{3,5})", lower)
        budget_num = int(budget_match.group(1).replace(",", "")) if budget_match else 8000
        itin_dest = "Goa"
        dest_phrase = re.search(r"(?:trip to|visit|in|for)\s+([a-zA-Z]{3,20})", prompt or "", re.IGNORECASE)
        if dest_phrase and dest_phrase.group(1).lower() not in ("the", "this", "next", "within"):
            itin_dest = dest_phrase.group(1).title()
        cards.append({
            "type": "itinerary",
            "title": f"Sample 3-Day {itin_dest} Budget Plan",
            "subtitle": f"Target envelope: ₹{budget_num:,} per person (excl. personal shopping)",
            "badge": "AI Itinerary Draft",
            "days": [
                {"day": "Day 1", "plan": f"Arrive near {itin_dest} → Shared cab/transfer with cohort → Local landmark sunset & group dinner (~₹1,900)"},
                {"day": "Day 2", "plan": f"Morning sightseeing & local cafes in {itin_dest} → Shared scooter/cab loop → Cultural market walk (~₹2,100)"},
                {"day": "Day 3", "plan": f"Relaxed brunch → Souvenir stop → Shared return transfer with departing cohort (~₹1,600)"},
            ],
            "meta": "Sample itinerary estimate — pair with a travel group to lower transit costs.",
            "action_route": "#/explore",
        })

    if not cards or any(k in lower for k in ("group", "save", "travel", "goa", "delhi", "mumbai", "hyderabad", "chennai", "people", "fare", "book")):
        for g in matched_groups:
            intel = compute_group_intelligence(g)
            cards.append({
                "type": "group",
                "id": g["id"],
                "title": f"{g['origin_city']} → {g['destination_city']}",
                "subtitle": f"{g['departure_date']} • {intel['member_count']}/{intel['required_members']} members",
                "metric": f"₹{intel['estimated_group_fare']:,} est. group fare",
                "meta": f"Est. savings ₹{intel['estimated_savings_per_person']:,}/person • {intel['target_likelihood_pct']}% fill likelihood",
                "badge": "Demo Estimate" if g.get("is_demo") else "Active Group",
                "action_route": f"#/groups/{g['id']}",
            })

    # Optional Gemini call when configured
    mode = "demo"
    reply_text = None
    if is_gemini_configured():
        context_summary = "\n".join(
            f"- Group {g['origin_city']}→{g['destination_city']} on {g['departure_date']}: "
            f"{g.get('member_count', 0)}/{g['required_members']} members, est indiv ₹{g['individual_fare_estimate']}, "
            f"est group ₹{g['group_fare_estimate']} (sample estimate, not confirmed airline discount)."
            for g in matched_groups
        )
        cab_summary = "\n".join(
            f"- Cab {c['airport_code']}→{c['destination_area']} ({c['vehicle_type']}): "
            f"{c.get('seats_taken', 0)}/{c['max_seats']} filled, est total ₹{c['estimated_total_fare']}."
            for c in cabs[:4]
        )
        sys_prompt = (
            "You are CrowdTrip AI, an intelligent group travel companion. "
            "Be concise, helpful, and structured. NEVER claim an airline has approved a discount "
            "or fabricate live real-time ticket prices; always label sample prices as estimates. "
            "Use INR (₹) formatting.\n\n"
            f"Current user: {user.get('full_name', 'Traveller')}.\n"
            f"Available groups:\n{context_summary}\n\nAvailable cabs:\n{cab_summary}"
        )
        reply_text = await _call_gemini(sys_prompt, prompt)
        if reply_text:
            mode = "gemini"

    if not reply_text:
        mode = "demo"
        if any(k in lower for k in ("cab", "airport", "electronic city", "ride", "taxi")):
            c0 = (matched_cabs or cabs)[0] if (matched_cabs or cabs) else None
            if c0:
                seats_left = max(0, int(c0["max_seats"]) - int(c0.get("seats_taken", 0)))
                split = int(round(c0["estimated_total_fare"] / max(1, int(c0.get("seats_taken", 0)) + 1)))
                reply_text = (
                    f"I found **{len(matched_cabs or cabs)} matching shared cab option(s)** departing from "
                    f"**{c0['airport_name']}** towards **{c0['destination_area']}**. "
                    f"Joining the top SUV ride drops your estimated share from **₹{c0['estimated_total_fare']:,}** solo "
                    f"to roughly **₹{split:,}/person** ({seats_left} seat(s) currently open).\n\n"
                    f"_Note: Running in Demo AI Mode — no cab is booked automatically without your confirmation._"
                )
            else:
                reply_text = "I couldn't find an open cab group matching that corridor yet. You can create one on the Cab Sharing page."
        elif any(k in lower for k in ("20 people", "save", "bulk", "discount", "how much")):
            sample_indiv = 5000
            sample_grp = 4300
            total_20 = (sample_indiv - sample_grp) * 20
            reply_text = (
                f"For a typical domestic route like **Bengaluru → Goa** with a sample individual fare of **₹{sample_indiv:,}**, "
                f"a 20-traveller cohort targets an **estimated group fare of ~₹{sample_grp:,}/person**.\n\n"
                f"• **Estimated saving per person:** ₹{sample_indiv - sample_grp:,} (~14%)\n"
                f"• **Combined cohort savings (20 travellers):** ~₹{total_20:,}\n"
                f"• **Bonus airport cab savings:** Splitting a 4-seater/SUV cuts transfer costs by ~60–75%.\n\n"
                f"_Important: These are illustrative sample estimates, not guaranteed or airline-approved discounts. "
                f"Exact group quotations are issued only when an organiser submits a request to a booking provider._"
            )
        elif "how many" in lower and ("joined" in lower or "members" in lower) and matched_groups:
            g0 = matched_groups[0]
            rem = max(0, int(g0["required_members"]) - int(g0.get("member_count", 0)))
            reply_text = (
                f"The **{g0['origin_city']} → {g0['destination_city']}** group ({g0['departure_date']}) "
                f"currently has **{g0.get('member_count', 0)} of {g0['required_members']} travellers** joined"
                + (f" ({rem} more needed to reach the target)." if rem else " — target reached!")
                + f" Estimated group fare is **₹{g0['group_fare_estimate']:,}/person** vs ₹{g0['individual_fare_estimate']:,} solo estimate."
            )
        elif navigate_to:
            page_name = navigate_to.replace("#/", "").replace("-", " ").title()
            reply_text = f"Opening **{page_name}** for you now."
        elif "itinerary" in lower or "three-day" in lower or "3-day" in lower or "plan a" in lower:
            reply_text = (
                "Here is a sample **3-day budget itinerary** designed around group-friendly stays and shared transfers. "
                "Pairing with an active travel cohort and splitting airport cabs keeps ground costs predictable.\n\n"
                "_Running in Demo AI Mode using structured planning heuristics. Configure `GEMINI_API_KEY` for live Gemini generation._"
            )
        else:
            count_people = sum(int(g.get("member_count", 0)) for g in matched_groups)
            dest_label = matched_groups[0]["destination_city"] if matched_dest_code and matched_groups else "top destinations"
            budget_note = f" under ₹{budget_cap:,}" if budget_cap else ""
            if not matched_groups:
                reply_text = f"I couldn't find any active travel groups{budget_note} matching that query. You can create a new group anytime."
            else:
                reply_text = (
                    f"I matched **{len(matched_groups)} active travel group(s)**{budget_note} representing **{count_people} travellers** "
                    f"heading to **{dest_label}**. Each card below shows live cohort progress, estimated group fare vs. "
                    f"individual reference fare, and fill likelihood.\n\n"
                    f"_Running in Demo AI Mode — configure `GEMINI_API_KEY` in `.env` to enable live Gemini responses._"
                )

    suggestions = [
        "Find people travelling to Goa next weekend.",
        "How much could I save if 20 people book together?",
        "Find a shared cab from Bengaluru airport to Electronic City.",
        "Suggest a three-day Goa trip within ₹8,000.",
    ]

    spoken_text = re.sub(r"[*_`]+", "", reply_text or "").replace("\n", " ").strip()

    return {
        "mode": mode,
        "mode_label": "Live Gemini AI" if mode == "gemini" else "Demo AI Mode",
        "reply": reply_text,
        "spoken_text": spoken_text,
        "navigate_to": navigate_to,
        "cards": cards,
        "tool_calls": tool_calls,
        "pending_action": pending_action,
        "suggestions": suggestions,
    }


async def summarize_group_chat(
    group: dict[str, Any],
    messages: list[dict[str, Any]],
    polls: list[dict[str, Any]],
    cab_count: int = 0,
) -> dict[str, Any]:
    """AI Travel Coordinator: summarizes authorised group chat messages & polls."""
    if not messages:
        return {
            "mode": "demo",
            "mode_label": "Demo AI Mode",
            "summary": f"No messages yet in **{group['title']}**. Start a conversation or create a pickup poll so the AI Coordinator can track decisions.",
            "decisions": [],
            "cab_interested": [],
            "pickup_details": "Not agreed yet",
            "itinerary_tip": f"Coordinate arrival window for {group['destination_city']} and confirm airport cab sharing early.",
        }

    # Extract real facts from message history (only messages passed in from authorized query)
    cab_users: set[str] = set()
    pickup_mentions: list[str] = []
    time_mentions: list[str] = []
    time_re = re.compile(r"\b(\d{1,2}(?::\d{2})?\s*(?:am|pm))\b", re.IGNORECASE)

    for m in messages:
        body = m.get("body", "")
        low = body.lower()
        sender = m.get("sender_name") or "Member"
        if any(k in low for k in ("cab", "taxi", "suv", "share", "uber", "split", "ride")):
            cab_users.add(sender)
        if any(k in low for k in ("gate", "terminal", "pillar", "pickup", "t1", "t2", "counter", "arrival")):
            pickup_mentions.append(f"{sender}: “{body[:110]}”")
        found_times = time_re.findall(body)
        if found_times:
            time_mentions.extend(found_times)

    poll_decisions: list[str] = []
    for p in polls:
        opts = p.get("options") or []
        if opts:
            top = max(opts, key=lambda o: o.get("votes", 0))
            if top.get("votes", 0) > 0:
                poll_decisions.append(f"Poll “{p['question']}” → leading: {top['option_text']} ({top['votes']} votes)")

    transcript = "\n".join(f"{m.get('sender_name', 'System')}: {m.get('body', '')}" for m in messages[-25:])
    mode = "demo"
    summary = None

    if is_gemini_configured():
        sys_prompt = (
            "You are CrowdTrip AI Travel Coordinator inside an authorised group chat. "
            "Summarise the chat accurately in 3-4 short bullet points covering decisions, "
            "cab-sharing interest, pickup time/place, and next steps. Do not invent facts."
        )
        summary = await _call_gemini(sys_prompt, f"Group: {group['title']}\nMessages:\n{transcript}")
        if summary:
            mode = "gemini"

    if not summary:
        parts = [
            f"Reviewed **{len(messages)} message(s)** in **{group['origin_city']} → {group['destination_city']}** ({group['departure_date']})."
        ]
        if cab_users:
            parts.append(f"**{len(cab_users)} traveller(s)** mentioned airport cab sharing ({', '.join(sorted(cab_users))}).")
        if time_mentions:
            parts.append(f"Suggested time(s) mentioned: **{', '.join(dict.fromkeys(time_mentions[:3]))}**.")
        if poll_decisions:
            parts.append(f"Active poll leader: {poll_decisions[0]}.")
        summary = " ".join(parts)

    return {
        "mode": mode,
        "mode_label": "Live Gemini AI" if mode == "gemini" else "Demo AI Mode",
        "summary": summary,
        "decisions": poll_decisions or ["No final vote locked yet — consider pinning a pickup time poll."],
        "cab_interested": sorted(cab_users),
        "pickup_details": pickup_mentions[-1] if pickup_mentions else "Not explicitly agreed yet",
        "suggested_times": list(dict.fromkeys(time_mentions[:4])),
        "linked_cabs": cab_count,
        "itinerary_tip": (
            f"Once {group['title']} locks its flight quote, align everyone's baggage count "
            f"before confirming a shared SUV from {group['destination_code']} airport."
        ),
    }
