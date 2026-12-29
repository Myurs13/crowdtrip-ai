"""Hybrid AI Traveller Matching, Group Booking Intelligence & Smart Cab Matching.

Combines deterministic multi-factor algorithms with scikit-learn cosine similarity
so exact constraints (route, date, seats, budget) are never hallucinated by an LLM.
"""
from __future__ import annotations

from datetime import date, datetime
from math import radians, sin, cos, sqrt, atan2
from typing import Any

import numpy as np
from sklearn.metrics.pairwise import cosine_similarity

TIME_ORDER = {
    "early_morning": 0.0,
    "morning": 0.25,
    "afternoon": 0.5,
    "evening": 0.75,
    "night": 1.0,
    "any": 0.5,
}


def parse_iso_date(val: str | None) -> date | None:
    if not val:
        return None
    try:
        return date.fromisoformat(str(val)[:10])
    except Exception:
        return None


def parse_iso_dt(val: str | None) -> datetime | None:
    if not val:
        return None
    try:
        return datetime.fromisoformat(str(val).replace("Z", "+00:00"))
    except Exception:
        return None


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    r = 6371.0
    p1, p2 = radians(lat1), radians(lat2)
    dp = radians(lat2 - lat1)
    dl = radians(lng2 - lng1)
    a = sin(dp / 2) ** 2 + cos(p1) * cos(p2) * sin(dl / 2) ** 2
    return r * 2 * atan2(sqrt(a), sqrt(1 - a))


def _feature_vector(
    budget: float,
    time_window: str,
    interests: list[str],
    vocab: list[str],
) -> np.ndarray:
    budget_norm = min(max(budget / 15000.0, 0.0), 1.5)
    time_norm = TIME_ORDER.get(time_window or "any", 0.5)
    interest_set = {i.strip().lower() for i in (interests or [])}
    vec = [budget_norm, time_norm] + [1.0 if term in interest_set else 0.0 for term in vocab]
    return np.array(vec, dtype=float).reshape(1, -1)


def score_group_matches(
    query: dict[str, Any],
    groups: list[dict[str, Any]],
    user_interests: list[str] | None = None,
) -> list[dict[str, Any]]:
    """Rank travel groups using deterministic filters + cosine similarity vector scoring."""
    origin = (query.get("origin_code") or "").strip().upper()
    dest = (query.get("destination_code") or "").strip().upper()
    q_date = parse_iso_date(query.get("departure_date"))
    flex_days = int(query.get("flexible_days", 3) or 3)
    budget = float(query.get("budget") or 6000)
    time_window = (query.get("preferred_time_window") or "any").strip().lower()
    interests = user_interests or []

    # Build shared interest vocabulary
    vocab_set = {i.strip().lower() for i in interests if i}
    for g in groups:
        for p in g.get("preferences") or []:
            if p:
                vocab_set.add(str(p).strip().lower())
    vocab = sorted(vocab_set)

    q_vec = _feature_vector(budget, time_window, interests, vocab)
    results: list[dict[str, Any]] = []

    for g in groups:
        if g.get("status") in ("cancelled", "completed"):
            continue
        reasons: list[str] = []
        score = 0.0

        # 1. Origin & Destination matching (45 points)
        g_origin = (g.get("origin_code") or "").upper()
        g_dest = (g.get("destination_code") or "").upper()
        if dest and g_dest == dest:
            score += 30.0
            reasons.append(f"Same destination ({g['destination_city']})")
        elif dest and dest in g.get("destination_city", "").upper():
            score += 24.0
            reasons.append(f"Matches destination ({g['destination_city']})")
        elif not dest:
            score += 18.0

        if origin and g_origin == origin:
            score += 15.0
            reasons.append(f"Same departure hub ({g['origin_city']})")
        elif not origin:
            score += 10.0

        # 2. Date proximity (25 points)
        g_date = parse_iso_date(g.get("departure_date"))
        if q_date and g_date:
            diff = abs((g_date - q_date).days)
            if diff == 0:
                score += 25.0
                reasons.append("Exact travel date match")
            elif diff <= flex_days:
                pts = max(8.0, 25.0 - diff * 4.5)
                score += pts
                reasons.append(f"Within {diff} day{'s' if diff > 1 else ''} of your date")
            elif diff <= 7:
                score += 5.0
                reasons.append(f"{diff} days from your target date")
        else:
            score += 14.0

        # 3. Budget compatibility (15 points)
        group_fare = float(g.get("group_fare_estimate") or g.get("budget_per_person") or 5000)
        if budget > 0:
            ratio = group_fare / budget
            if ratio <= 1.0:
                score += 15.0
                reasons.append(f"Estimated fare ₹{int(group_fare):,} fits your budget")
            elif ratio <= 1.15:
                score += 10.0
                reasons.append("Slightly above budget (+≤15%)")
            else:
                score += max(2.0, 10.0 - (ratio - 1.15) * 20)

        # 4. Cosine similarity over preferences / time / budget vector (10 points)
        g_vec = _feature_vector(
            float(g.get("budget_per_person") or group_fare),
            g.get("preferred_time_window") or "morning",
            g.get("preferences") or [],
            vocab,
        )
        cos_sim = float(cosine_similarity(q_vec, g_vec)[0][0])
        score += cos_sim * 10.0

        # 5. Group momentum bonus (5 points)
        member_count = int(g.get("member_count") or 0)
        required = max(1, int(g.get("required_members") or 10))
        fill_ratio = min(member_count / required, 1.0)
        if member_count < required:
            score += 2.0 + fill_ratio * 3.0
            remaining = required - member_count
            if remaining <= 4:
                reasons.append(f"High momentum: only {remaining} more needed for target")
        else:
            score += 4.5
            reasons.append("Target reached — ready for group quotation")

        match_score = int(round(min(max(score, 12.0), 99.0)))
        if not reasons:
            reasons.append("Active group on CrowdTrip AI")

        item = dict(g)
        item["match_score"] = match_score
        item["match_reasons"] = reasons[:4]
        item["cosine_similarity"] = round(cos_sim, 3)
        results.append(item)

    results.sort(key=lambda x: (x["match_score"], x.get("member_count", 0)), reverse=True)
    return results


def compute_group_intelligence(group: dict[str, Any], related_groups: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Generate honest AI Group Booking Intelligence metrics for a travel group."""
    members = int(group.get("member_count") or 0)
    required = max(2, int(group.get("required_members") or 10))
    indiv = int(group.get("individual_fare_estimate") or 5000)
    grp_est = int(group.get("group_fare_estimate") or int(indiv * 0.86))
    savings_pp = max(0, indiv - grp_est)
    total_group_savings = savings_pp * members
    remaining = max(0, required - members)
    progress_pct = min(100, int(round((members / required) * 100)))

    # Predict likelihood of reaching target before departure
    g_date = parse_iso_date(group.get("departure_date"))
    days_left = max(1, (g_date - date.today()).days) if g_date else 30
    fill_ratio = members / required
    raw_prob = 32 + fill_ratio * 52 + min(days_left, 45) * 0.35
    if remaining == 0:
        likelihood = 100
    else:
        likelihood = int(round(min(max(raw_prob, 20), 96)))

    # Nearby similar-date demand estimate
    nearby_matches = 0
    if related_groups:
        for rg in related_groups:
            if rg["id"] == group["id"]:
                continue
            if rg.get("destination_code") == group.get("destination_code"):
                d1 = parse_iso_date(group.get("departure_date"))
                d2 = parse_iso_date(rg.get("departure_date"))
                if d1 and d2 and abs((d1 - d2).days) <= 4:
                    nearby_matches += int(rg.get("member_count") or 0)

    # Optimal group size tiers (estimated ranges, never guaranteed airline discounts)
    recommended_size = 15 if indiv < 6000 else 20
    if members >= required:
        status_note = (
            f"Target reached ({members}/{required}). The organiser can now request a group fare quotation "
            f"from supported airlines/providers."
        )
        ready_for_quote = True
    else:
        extra = f" Similar travel dates show ~{nearby_matches} additional matching travellers." if nearby_matches else ""
        status_note = (
            f"Your {group['destination_city']} group currently has {members} members. "
            f"{remaining} more traveller{'s are' if remaining != 1 else ' is'} needed to reach your target of {required}.{extra}"
        )
        ready_for_quote = members >= max(8, int(required * 0.75))

    return {
        "member_count": members,
        "required_members": required,
        "remaining_needed": remaining,
        "progress_pct": progress_pct,
        "individual_fare_estimate": indiv,
        "estimated_group_fare": grp_est,
        "estimated_savings_per_person": savings_pp,
        "estimated_group_savings_total": total_group_savings,
        "target_likelihood_pct": likelihood,
        "days_until_departure": days_left,
        "recommended_group_size": recommended_size,
        "ready_for_quote": ready_for_quote,
        "nearby_date_travellers": nearby_matches,
        "headline_recommendation": status_note,
        "alternative_dates": [
            {"label": "1 day earlier", "note": "Check off-peak morning departures for potentially lower group quotes"},
            {"label": "1 day later", "note": "Combines flexibly with adjacent traveller cohorts"},
        ],
        "disclaimer": (
            "Estimated group fares are illustrative projections based on typical bulk tiers, "
            "not approved airline discounts or live ticket prices."
        ),
    }


def score_cab_matches(query: dict[str, Any], cab_groups: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Score shared airport cab rides by location, arrival time, seats, luggage & distance."""
    airport = (query.get("airport_code") or "").strip().upper()
    dest_area = (query.get("destination_area") or "").strip().lower()
    arrival_dt = parse_iso_dt(query.get("arrival_time"))
    needed_seats = int(query.get("passengers") or 1)
    needed_luggage = int(query.get("luggage") or 1)

    ranked: list[dict[str, Any]] = []
    for c in cab_groups:
        if c.get("status") in ("cancelled", "completed"):
            continue
        used_seats = int(c.get("seats_taken") or 0)
        max_seats = int(c.get("max_seats") or 4)
        avail_seats = max(0, max_seats - used_seats)
        used_luggage = int(c.get("luggage_taken") or 0)
        avail_luggage = max(0, int(c.get("luggage_capacity") or 4) - used_luggage)

        score = 0.0
        reasons: list[str] = []

        if airport and c.get("airport_code", "").upper() == airport:
            score += 25
            reasons.append(f"Same airport ({airport})")
        elif not airport:
            score += 15

        c_dest = (c.get("destination_area") or "").lower()
        if dest_area and (dest_area in c_dest or c_dest in dest_area):
            score += 35
            reasons.append(f"Same drop zone ({c['destination_area']})")
        elif dest_area:
            score += 10
        else:
            score += 20

        c_dt = parse_iso_dt(c.get("arrival_time"))
        if arrival_dt and c_dt:
            mins = abs((c_dt - arrival_dt).total_seconds()) / 60.0
            if mins <= 20:
                score += 25
                reasons.append(f"Arrivals within {int(mins)} min")
            elif mins <= 45:
                score += 18
                reasons.append(f"Arrivals within {int(mins)} min window")
            elif mins <= 90:
                score += 8
        else:
            score += 15

        if avail_seats >= needed_seats:
            score += 10
            reasons.append(f"{avail_seats} seat{'s' if avail_seats != 1 else ''} open")
        else:
            score -= 25

        if avail_luggage >= needed_luggage:
            score += 5
        else:
            score -= 10

        projected_riders = max(1, used_seats + (needed_seats if avail_seats >= needed_seats else 0))
        total_fare = int(c.get("estimated_total_fare") or 1200)
        per_person = int(round(total_fare / max(1, used_seats or 1)))
        projected_split = int(round(total_fare / projected_riders))

        item = dict(c)
        item["seats_available"] = avail_seats
        item["luggage_available"] = avail_luggage
        item["per_person_current"] = per_person
        item["per_person_if_joined"] = projected_split
        item["estimated_savings_vs_solo"] = max(0, total_fare - projected_split)
        item["cab_match_score"] = int(round(min(max(score, 5), 99)))
        item["match_reasons"] = reasons[:3]
        ranked.append(item)

    ranked.sort(key=lambda x: (x["cab_match_score"], x["seats_available"]), reverse=True)
    return ranked
