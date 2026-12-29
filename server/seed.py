"""Realistic hackathon demo seed data for CrowdTrip AI.

All seeded fares, quotes, and bookings are clearly tagged as demo/sample records.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

from . import config, db, security


def _iso_offset(hours: float = 0) -> str:
    return (datetime.now(timezone.utc) + timedelta(hours=hours)).isoformat(timespec="seconds")


def seed_drivers_if_empty() -> None:
    """Idempotent seed for simulated airport transfer drivers (MCP dispatch inventory)."""
    conn = db.get_conn()
    existing = conn.execute("SELECT COUNT(*) AS cnt FROM drivers").fetchone()
    if existing and existing["cnt"] > 0:
        return

    drivers_seed = [
        # Bengaluru (BLR)
        ("drv-blr-1", "Karthik Gowda", "Toyota Innova Crysta", "SUV (6-seater)", 6, 6, "BLR", 2.4, 8, 22.0, 4.9, 1),
        ("drv-blr-2", "Mahesh Babu R", "Maruti Ertiga", "MPV (6-seater)", 6, 4, "BLR", 3.1, 11, 18.5, 4.8, 1),
        ("drv-blr-3", "Suresh Kumar", "Honda City", "Sedan (4-seater)", 4, 3, "BLR", 1.8, 6, 15.0, 4.7, 1),
        ("drv-blr-4", "Imran Shaikh", "Hyundai Aura", "Sedan (4-seater)", 4, 2, "BLR", 4.5, 14, 14.0, 4.6, 1),
        ("drv-blr-5", "Prakash Naik", "Force Traveller Mini", "XL Van (8-seater)", 8, 8, "BLR", 5.2, 16, 28.0, 4.8, 1),
        # Goa (GOI)
        ("drv-goi-1", "Dinesh Dessai", "Toyota Innova Hycross", "SUV (6-seater)", 6, 6, "GOI", 2.1, 7, 23.0, 4.9, 1),
        ("drv-goi-2", "Ramesh Gaonkar", "Maruti Dzire", "Sedan (4-seater)", 4, 3, "GOI", 1.6, 5, 16.0, 4.7, 1),
        ("drv-goi-3", "Xavier Fernandes", "Kia Carens", "MPV (6-seater)", 6, 5, "GOI", 3.8, 12, 20.0, 4.8, 1),
        # Delhi (DEL)
        ("drv-del-1", "Rajesh Sharma", "Toyota Innova Crysta", "SUV (6-seater)", 6, 5, "DEL", 2.9, 9, 21.0, 4.8, 1),
        ("drv-del-2", "Amit Verma", "Maruti Ciaz", "Sedan (4-seater)", 4, 3, "DEL", 2.2, 7, 15.5, 4.7, 1),
        # Mumbai (BOM)
        ("drv-bom-1", "Santosh Pawar", "Toyota Innova Crysta", "SUV (6-seater)", 6, 5, "BOM", 3.0, 10, 22.5, 4.8, 1),
        # Hyderabad (HYD)
        ("drv-hyd-1", "Venkat Rao", "Maruti Ertiga", "MPV (6-seater)", 6, 4, "HYD", 2.5, 8, 18.0, 4.7, 1),
        # Chennai (MAA)
        ("drv-maa-1", "Senthil Murugan", "Honda Amaze", "Sedan (4-seater)", 4, 3, "MAA", 2.0, 7, 15.0, 4.8, 1),
    ]
    with db.tx() as c:
        for row in drivers_seed:
            c.execute(
                """INSERT INTO drivers (id, full_name, vehicle_model, vehicle_type, seat_capacity, luggage_capacity,
                   airport_code, distance_km, eta_mins, base_fare_per_km, rating, is_available, is_demo)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1)""",
                row,
            )


def seed_india_flights_if_missing() -> None:
    """Idempotently add pan-India sample flights so flight search covers all Indian hubs."""
    conn = db.get_conn()
    now = db.now_iso()
    india_flights = [
        ("fl-11", "AI-865", "Air India", "AI", "DEL", "BOM", "2027-01-18", "07:00", "09:15", 135, 0, 5600, 4790),
        ("fl-12", "6E-5109", "IndiGo", "6E", "BOM", "GOI", "2027-01-15", "09:30", "10:45", 75, 0, 4100, 3520),
        ("fl-13", "UK-870", "Vistara", "UK", "HYD", "DEL", "2027-01-20", "06:40", "09:00", 140, 0, 5900, 5050),
        ("fl-14", "6E-408", "IndiGo", "6E", "MAA", "CCU", "2027-01-21", "11:15", "13:35", 140, 0, 5400, 4620),
        ("fl-15", "QP-1122", "Akasa Air", "QP", "DEL", "GOI", "2027-01-16", "14:20", "16:55", 155, 0, 6200, 5290),
        ("fl-16", "AI-682", "Air India", "AI", "COK", "BOM", "2027-01-23", "08:45", "10:50", 125, 0, 4950, 4250),
        ("fl-17", "6E-2104", "IndiGo", "6E", "JAI", "DEL", "2027-01-25", "16:10", "17:15", 65, 0, 3300, 2820),
        ("fl-18", "IX-1180", "Air India Express", "IX", "CCU", "BLR", "2027-01-26", "19:00", "21:40", 160, 0, 5800, 4950),
        ("fl-19", "6E-6122", "IndiGo", "6E", "PNQ", "DEL", "2027-01-27", "10:05", "12:15", 130, 0, 5100, 4380),
        ("fl-20", "QP-1409", "Akasa Air", "QP", "BLR", "COK", "2027-01-28", "07:20", "08:30", 70, 0, 3600, 3080),
    ]
    with db.tx() as c:
        for fid, fnum, airline, code, orig, dest, dt, dep, arr, dur, stops, indiv, grp in india_flights:
            exists = c.execute("SELECT 1 FROM flights WHERE id = ?", (fid,)).fetchone()
            if not exists and orig in config.CITIES and dest in config.CITIES:
                c.execute(
                    """INSERT INTO flights (id, flight_number, airline, airline_code, origin_code, origin_city,
                       destination_code, destination_city, departure_date, departure_time, arrival_time,
                       duration_minutes, stops, cabin_class, individual_fare, estimated_group_fare,
                       baggage_kg, seats_available, data_source, created_at)
                       VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,'Economy',?,?,15,32,'sample_demo',?)""",
                    (fid, fnum, airline, code, orig, config.CITIES[orig]["city"], dest, config.CITIES[dest]["city"], dt, dep, arr, dur, stops, indiv, grp, now),
                )


def seed_citywide_cabs_if_missing() -> None:
    """Idempotently add Bengaluru city-wide cab corridors across East, South, North, and West."""
    conn = db.get_conn()
    now = db.now_iso()
    extra = [
        ("cab-wf-ecity", "u-nisha", "Whitefield (ITPL)", "Electronic City Phase 1", 12.9698, 77.7500, 12.8452, 77.6602, 23.4, 820, "Sedan (4-seater)", 4, 3, 19.0, [("u-nisha", "creator"), ("u-priya", "passenger")]),
        ("cab-yel-kora", "u-dev", "Yelahanka New Town", "Koramangala 4th Block", 13.1007, 77.5963, 12.9352, 77.6245, 22.8, 790, "SUV (6-seater)", 5, 5, 20.5, [("u-dev", "creator"), ("u-kabir", "passenger")]),
        ("cab-heb-mara", "u-rohan", "Hebbal Flyover", "Marathahalli Bridge", 13.0358, 77.5970, 12.9591, 77.6974, 18.6, 660, "Sedan (4-seater)", 4, 3, 21.5, [("u-rohan", "creator"), ("u-vikram", "passenger")]),
        ("cab-raj-hsr", "u-meera", "Rajajinagar Metro", "HSR Layout Sector 2", 12.9982, 77.5530, 12.9121, 77.6446, 17.9, 640, "Sedan (4-seater)", 4, 3, 23.0, [("u-meera", "creator"), ("u-sneha", "passenger")]),
    ]
    with db.tx() as c:
        for cid, creator, pickup, area, olat, olng, dlat, dlng, dist, fare, vtype, max_s, lug, hrs, mems in extra:
            if not c.execute("SELECT 1 FROM cab_groups WHERE id = ?", (cid,)).fetchone():
                c.execute(
                    """INSERT INTO cab_groups (id, creator_id, airport_code, airport_name, pickup_point, destination_area,
                       arrival_time, departure_window_mins, vehicle_type, max_seats, luggage_capacity, distance_km,
                       estimated_total_fare, origin_lat, origin_lng, dest_lat, dest_lng, status, notes, is_demo, created_at)
                       VALUES (?,?,?,?,?,?,?,30,?,?,?,?,?,?,?,?,?,'open',?,1,?)""",
                    (
                        cid, creator, "BLR", "Bengaluru City Corridor", pickup, area,
                        _iso_offset(hrs), vtype, max_s, lug, dist, fare, olat, olng, dlat, dlng,
                        f"City-wide Bengaluru shared cab corridor ({pickup} → {area}). Demo estimate.", now,
                    ),
                )
                for uid, role in mems:
                    c.execute(
                        "INSERT INTO cab_members (id, cab_group_id, user_id, role, seats, luggage_count, status, joined_at) VALUES (?,?,?,?,1,1,'joined',?)",
                        (db.new_id(), cid, uid, role, now),
                    )


def seed_if_empty() -> None:
    conn = db.get_conn()
    existing = conn.execute("SELECT COUNT(*) AS cnt FROM users").fetchone()
    if existing and existing["cnt"] > 0:
        seed_drivers_if_empty()
        seed_india_flights_if_missing()
        seed_citywide_cabs_if_missing()
        return

    now = db.now_iso()
    demo_pw = security.hash_password("CrowdTrip2027")

    # Seed traveller profiles (realistic Indian travellers, SVG-safe avatar initials via UI)
    users_data = [
        ("u-arjun", "arjun@crowdtrip.demo", "Arjun Mehta", "+91 98450 00101", 1, 1, "Bengaluru", ["beaches", "cafes", "budget", "photography"], "verified", "Product designer from Indiranagar who loves weekend group trips and splitting airport cabs."),
        ("u-priya", "priya@crowdtrip.demo", "Priya Sharma", "+91 98450 00102", 1, 1, "Bengaluru", ["beaches", "food", "nightlife", "adventure"], "verified", "Software engineer at Electronic City. Frequent flyer on the BLR–GOI corridor."),
        ("u-rohan", "rohan@crowdtrip.demo", "Rohan Kulkarni", "+91 98450 00103", 1, 1, "Bengaluru", ["photography", "heritage", "budget", "roadtrips"], "verified", "Startup ops lead organising community trips and shared airport rides."),
        ("u-ananya", "ananya@crowdtrip.demo", "Ananya Rao", "+91 98450 00104", 0, 1, "Bengaluru", ["cafes", "wellness", "beaches", "culture"], "email_pending", "UX researcher travelling solo often—always looking for verified flight cohorts."),
        ("u-kabir", "kabir@crowdtrip.demo", "Kabir Verma", "+91 98450 00105", 1, 1, "Bengaluru", ["adventure", "mountains", "heritage", "food"], "verified", "Data analyst in Koramangala planning winter escapes across India."),
        ("u-meera", "meera@crowdtrip.demo", "Meera Nair", "+91 98450 00106", 1, 1, "Bengaluru", ["food", "culture", "budget", "shopping"], "verified", "Consultant travelling frequently between BLR, BOM, and HYD."),
        ("u-vikram", "vikram@crowdtrip.demo", "Vikram Reddy", "+91 98450 00107", 0, 1, "Bengaluru", ["nightlife", "beaches", "music", "roadtrips"], "email_pending", "Music producer heading to Goa every January with new travel buddies."),
        ("u-sneha", "sneha@crowdtrip.demo", "Sneha Iyer", "+91 98450 00108", 1, 1, "Bengaluru", ["wellness", "cafes", "photography", "nature"], "verified", "Architect passionate about heritage cities and sustainable shared travel."),
        ("u-dev", "dev@crowdtrip.demo", "Dev Patel", "+91 98450 00109", 1, 1, "Bengaluru", ["tech", "food", "budget", "business"], "verified", "Cloud engineer flying BLR–DEL monthly and sharing Kempegowda airport cabs."),
        ("u-nisha", "nisha@crowdtrip.demo", "Nisha Kapoor", "+91 98450 00110", 1, 1, "Bengaluru", ["beaches", "food", "wellness", "budget"], "verified", "Marketing lead in Whitefield who prefers morning non-stop flights."),
    ]
    # Extra anonymous-named cohort members so BLR->GOI accurately has 16/20 REAL rows in group_members!
    extra_names = [
        ("u-m11", "siddharth@crowdtrip.demo", "Siddharth Joshi", "Bengaluru"),
        ("u-m12", "kavya@crowdtrip.demo", "Kavya Menon", "Bengaluru"),
        ("u-m13", "aditya@crowdtrip.demo", "Aditya Bhat", "Bengaluru"),
        ("u-m14", "tanya@crowdtrip.demo", "Tanya Sengupta", "Bengaluru"),
        ("u-m15", "nikhil@crowdtrip.demo", "Nikhil Deshmukh", "Bengaluru"),
        ("u-m16", "ishita@crowdtrip.demo", "Ishita Banerjee", "Bengaluru"),
        ("u-m17", "varun@crowdtrip.demo", "Varun Hegde", "Bengaluru"),
        ("u-m18", "pooja@crowdtrip.demo", "Pooja Shetty", "Bengaluru"),
    ]

    with db.tx() as conn:
        for uid, email, name, phone, pv, ev, city, interests, ver, bio in users_data:
            conn.execute(
                """INSERT INTO users (id, email, password_hash, full_name, phone, phone_verified, email_verified,
                   avatar_url, bio, home_city, travel_interests, verification_status, onboarding_completed, is_demo, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1,1,?,?)""",
                (uid, email, demo_pw, name, phone, pv, ev, "", bio, city, db.json_dumps(interests), ver, now, now),
            )
            conn.execute(
                """INSERT INTO user_preferences (user_id, preferred_budget_min, preferred_budget_max, date_flexibility_days,
                   preferred_time_window, travel_style, updated_at) VALUES (?,?,?,?,?,?,?)""",
                (uid, 3500, 9500, 2, "morning", "balanced", now),
            )

        for uid, email, name, city in extra_names:
            conn.execute(
                """INSERT INTO users (id, email, password_hash, full_name, phone, phone_verified, email_verified,
                   avatar_url, bio, home_city, travel_interests, verification_status, onboarding_completed, is_demo, created_at, updated_at)
                   VALUES (?,?,?,?,?,1,1,'',?,?,?,'verified',1,1,?,?)""",
                (uid, email, demo_pw, name, "+91 98450 00999", f"CrowdTrip verified traveller based in {city}.", city, db.json_dumps(["budget", "beaches"]), now, now),
            )
            conn.execute(
                "INSERT INTO user_preferences (user_id, updated_at) VALUES (?,?)",
                (uid, now),
            )

        # Seed travel groups (matching spec examples)
        groups_spec = [
            {
                "id": "grp-blr-goi-15",
                "organiser_id": "u-priya",
                "title": "Bengaluru → Goa Long Weekend Cohort",
                "origin_code": "BLR", "destination_code": "GOI",
                "departure_date": "2027-01-15", "return_date": "2027-01-18",
                "preferred_time_window": "morning",
                "required_members": 20, "preferred_airline": "IndiGo",
                "budget_per_person": 5000,
                "individual_fare_estimate": 5000, "group_fare_estimate": 4300,
                "price_status": "estimated", "status": "forming",
                "preferences": ["beaches", "cafes", "budget", "nightlife"],
                "description": "Direct morning flight cohort from Kempegowda (BLR) to Dabolim (GOI). Once we hit 20 members, we request a negotiated group quotation. Optional shared SUVs to North Goa!",
                "members": [
                    ("u-priya", "organiser"), ("u-rohan", "member"), ("u-ananya", "member"),
                    ("u-vikram", "member"), ("u-nisha", "member"), ("u-kabir", "member"),
                    ("u-meera", "member"), ("u-sneha", "member"), ("u-m11", "member"),
                    ("u-m12", "member"), ("u-m13", "member"), ("u-m14", "member"),
                    ("u-m15", "member"), ("u-m16", "member"), ("u-m17", "member"), ("u-m18", "member"),
                ],
            },
            {
                "id": "grp-blr-goi-16",
                "organiser_id": "u-rohan",
                "title": "Goa Sunset & Cafes Flex Group",
                "origin_code": "BLR", "destination_code": "GOI",
                "departure_date": "2027-01-16", "return_date": "2027-01-19",
                "preferred_time_window": "afternoon",
                "required_members": 15, "preferred_airline": "Air India Express",
                "budget_per_person": 4800,
                "individual_fare_estimate": 5200, "group_fare_estimate": 4450,
                "price_status": "estimated", "status": "forming",
                "preferences": ["cafes", "beaches", "photography", "budget"],
                "description": "Flexible Saturday departure cohort ideal for travellers missing Friday morning flights. Aiming for 15 seats to unlock group fare quote review.",
                "members": [
                    ("u-rohan", "organiser"), ("u-sneha", "member"), ("u-ananya", "member"),
                    ("u-m11", "member"), ("u-m12", "member"), ("u-m13", "member"),
                    ("u-m14", "member"), ("u-m15", "member"), ("u-m16", "member"),
                ],
            },
            {
                "id": "grp-blr-del-22",
                "organiser_id": "u-dev",
                "title": "Bengaluru → Delhi Winter Heritage Cohort",
                "origin_code": "BLR", "destination_code": "DEL",
                "departure_date": "2027-01-22", "return_date": "2027-01-26",
                "preferred_time_window": "early_morning",
                "required_members": 12, "preferred_airline": "Air India",
                "budget_per_person": 7200,
                "individual_fare_estimate": 7400, "group_fare_estimate": 6350,
                "price_status": "quoted", "status": "quoted",
                "preferences": ["heritage", "food", "photography", "culture"],
                "description": "Target reached! Demo group quotation received for review — members can confirm participation before booking coordination.",
                "members": [
                    ("u-dev", "organiser"), ("u-arjun", "member"), ("u-kabir", "member"),
                    ("u-meera", "member"), ("u-priya", "member"), ("u-rohan", "member"),
                    ("u-sneha", "member"), ("u-nisha", "member"), ("u-m11", "member"),
                    ("u-m12", "member"), ("u-m13", "member"), ("u-m14", "member"),
                ],
            },
            {
                "id": "grp-blr-bom-18",
                "organiser_id": "u-meera",
                "title": "Bengaluru → Mumbai Weekend Flyers",
                "origin_code": "BLR", "destination_code": "BOM",
                "departure_date": "2027-01-18", "return_date": "2027-01-20",
                "preferred_time_window": "evening",
                "required_members": 16, "preferred_airline": "Vistara",
                "budget_per_person": 4900,
                "individual_fare_estimate": 5100, "group_fare_estimate": 4380,
                "price_status": "estimated", "status": "forming",
                "preferences": ["food", "shopping", "business", "culture"],
                "description": "Evening departure ideal after work on Friday. Great for founders, students, and weekend explorers heading to Mumbai.",
                "members": [
                    ("u-meera", "organiser"), ("u-arjun", "member"), ("u-dev", "member"),
                    ("u-priya", "member"), ("u-m11", "member"), ("u-m12", "member"),
                    ("u-m13", "member"), ("u-m15", "member"), ("u-m17", "member"), ("u-m18", "member"),
                ],
            },
            {
                "id": "grp-blr-hyd-19",
                "organiser_id": "u-kabir",
                "title": "Bengaluru → Hyderabad Food & Tech Run",
                "origin_code": "BLR", "destination_code": "HYD",
                "departure_date": "2027-01-19", "return_date": "2027-01-21",
                "preferred_time_window": "morning",
                "required_members": 12, "preferred_airline": "IndiGo",
                "budget_per_person": 3800,
                "individual_fare_estimate": 3950, "group_fare_estimate": 3350,
                "price_status": "estimated", "status": "forming",
                "preferences": ["food", "tech", "budget"],
                "description": "Short non-stop hop to Rajiv Gandhi International Airport (HYD). Shared cabs coordinated to HITEC City & Banjara Hills.",
                "members": [
                    ("u-kabir", "organiser"), ("u-dev", "member"), ("u-rohan", "member"),
                    ("u-m12", "member"), ("u-m14", "member"), ("u-m16", "member"), ("u-m18", "member"),
                ],
            },
            {
                "id": "grp-blr-maa-24",
                "organiser_id": "u-sneha",
                "title": "Bengaluru → Chennai Coastal Express",
                "origin_code": "BLR", "destination_code": "MAA",
                "departure_date": "2027-01-24", "return_date": "2027-01-26",
                "preferred_time_window": "morning",
                "required_members": 10, "preferred_airline": "IndiGo",
                "budget_per_person": 3200,
                "individual_fare_estimate": 3400, "group_fare_estimate": 2880,
                "price_status": "estimated", "status": "forming",
                "preferences": ["culture", "food", "beaches", "wellness"],
                "description": "Quick 60-minute flight to Chennai with a side trip planned to Mahabalipuram and ECR cafes.",
                "members": [
                    ("u-sneha", "organiser"), ("u-nisha", "member"), ("u-ananya", "member"),
                    ("u-m13", "member"), ("u-m15", "member"), ("u-m17", "member"),
                ],
            },
            {
                "id": "grp-blr-jai-29",
                "organiser_id": "u-arjun",
                "title": "Bengaluru → Jaipur Pink City Escape",
                "origin_code": "BLR", "destination_code": "JAI",
                "departure_date": "2027-01-29", "return_date": "2027-02-02",
                "preferred_time_window": "morning",
                "required_members": 15, "preferred_airline": "Akasa Air",
                "budget_per_person": 6800,
                "individual_fare_estimate": 7100, "group_fare_estimate": 6050,
                "price_status": "estimated", "status": "forming",
                "preferences": ["heritage", "photography", "architecture", "food"],
                "description": "Winter architecture & fort-hopping trip to Jaipur. Organiser-led group quotation will trigger at 15 confirmed members.",
                "members": [
                    ("u-arjun", "organiser"), ("u-sneha", "member"), ("u-priya", "member"),
                    ("u-kabir", "member"), ("u-ananya", "member"), ("u-m14", "member"),
                    ("u-m16", "member"), ("u-m18", "member"),
                ],
            },
        ]

        for g in groups_spec:
            orig = config.CITIES[g["origin_code"]]
            dest = config.CITIES[g["destination_code"]]
            conn.execute(
                """INSERT INTO travel_groups (
                   id, organiser_id, title, origin_city, origin_code, destination_city, destination_code,
                   departure_date, return_date, preferred_time_window, required_members, preferred_airline,
                   budget_per_person, individual_fare_estimate, group_fare_estimate, price_status, status,
                   preferences, description, origin_lat, origin_lng, dest_lat, dest_lng, is_demo, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?)""",
                (
                    g["id"], g["organiser_id"], g["title"], orig["city"], orig["code"],
                    dest["city"], dest["code"], g["departure_date"], g["return_date"],
                    g["preferred_time_window"], g["required_members"], g["preferred_airline"],
                    g["budget_per_person"], g["individual_fare_estimate"], g["group_fare_estimate"],
                    g["price_status"], g["status"], db.json_dumps(g["preferences"]), g["description"],
                    orig["airport_lat"], orig["airport_lng"], dest["airport_lat"], dest["airport_lng"],
                    now, now,
                ),
            )
            for uid, role in g["members"]:
                conn.execute(
                    """INSERT INTO group_members (id, group_id, user_id, role, participation_status, flexible_days, joined_at)
                       VALUES (?,?,?,?,'joined',1,?)""",
                    (db.new_id(), g["id"], uid, role, now),
                )

            # Create dedicated group conversation
            conv_id = f"conv-{g['id']}"
            conn.execute(
                """INSERT INTO conversations (id, type, group_id, title, created_by, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?)""",
                (conv_id, "group", g["id"], g["title"], g["organiser_id"], now, now),
            )
            for uid, _ in g["members"]:
                conn.execute(
                    """INSERT INTO conversation_members (id, conversation_id, user_id, member_status, unread_count, joined_at)
                       VALUES (?,?,?,'accepted',0,?)""",
                    (db.new_id(), conv_id, uid, now),
                )

        # Sample flights catalog (clearly labeled sample_demo)
        flights_seed = [
            ("fl-1", "6E-6241", "IndiGo", "6E", "BLR", "GOI", "2027-01-15", "06:45", "08:05", 80, 0, 5000, 4300),
            ("fl-2", "IX-1842", "Air India Express", "IX", "BLR", "GOI", "2027-01-15", "10:20", "11:45", 85, 0, 4850, 4220),
            ("fl-3", "QP-1312", "Akasa Air", "QP", "BLR", "GOI", "2027-01-15", "15:10", "16:30", 80, 0, 5150, 4420),
            ("fl-4", "IX-1844", "Air India Express", "IX", "BLR", "GOI", "2027-01-16", "13:15", "14:40", 85, 0, 5200, 4450),
            ("fl-5", "AI-505", "Air India", "AI", "BLR", "DEL", "2027-01-22", "06:10", "09:05", 175, 0, 7400, 6350),
            ("fl-6", "6E-2134", "IndiGo", "6E", "BLR", "DEL", "2027-01-22", "08:30", "11:20", 170, 0, 7650, 6520),
            ("fl-7", "UK-854", "Vistara", "UK", "BLR", "BOM", "2027-01-18", "18:40", "20:25", 105, 0, 5100, 4380),
            ("fl-8", "6E-512", "IndiGo", "6E", "BLR", "HYD", "2027-01-19", "07:50", "09:05", 75, 0, 3950, 3350),
            ("fl-9", "6E-6711", "IndiGo", "6E", "BLR", "MAA", "2027-01-24", "08:15", "09:20", 65, 0, 3400, 2880),
            ("fl-10", "QP-1604", "Akasa Air", "QP", "BLR", "JAI", "2027-01-29", "09:00", "11:45", 165, 0, 7100, 6050),
        ]
        for fid, fnum, airline, code, orig, dest, dt, dep, arr, dur, stops, indiv, grp in flights_seed:
            conn.execute(
                """INSERT INTO flights (id, flight_number, airline, airline_code, origin_code, origin_city,
                   destination_code, destination_city, departure_date, departure_time, arrival_time,
                   duration_minutes, stops, cabin_class, individual_fare, estimated_group_fare,
                   baggage_kg, seats_available, data_source, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,'Economy',?,?,15,32,'sample_demo',?)""",
                (fid, fnum, airline, code, orig, config.CITIES[orig]["city"], dest, config.CITIES[dest]["city"], dt, dep, arr, dur, stops, indiv, grp, now),
            )

        # Sample group quotation for Delhi target-reached group (clearly demo!)
        conn.execute(
            """INSERT INTO group_quotes (id, group_id, flight_id, requested_by, airline, quoted_fare_per_person,
               individual_reference_fare, min_passengers, valid_until, quote_state, provider_reference, notes, is_demo, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,1,?)""",
            (
                "qt-del-demo-1", "grp-blr-del-22", "fl-5", "u-dev", "Air India (Demo Quote)",
                6350, 7400, 10, _iso_offset(96), "received_demo", "DEMO-AI-GRP-2201",
                "Simulated hackathon quotation — 15kg check-in + seat block hold for 48 hours. No payment processed.",
                now,
            ),
        )

        # Sample booking record for Arjun (Delhi group pending confirmation)
        conn.execute(
            """INSERT INTO bookings (id, group_id, quote_id, user_id, pnr_reference, passengers, unit_fare, total_amount, booking_status, is_demo, created_at)
               VALUES (?,?,?,?,?,?,?,?,?,1,?)""",
            ("bk-arjun-del", "grp-blr-del-22", "qt-del-demo-1", "u-arjun", "DEMO-CT-8842", 1, 6350, 6350, "pending_confirmation", now),
        )

        # Sample rich messages in Goa group & Delhi group
        goa_msgs = [
            ("u-priya", "announcement", "Welcome everyone! We're at 16/20 travellers for our 15 Jan 2027 Goa cohort. Once we hit 20, I'll submit the group fare request.", -26),
            ("u-rohan", "text", "Awesome! Anyone arriving at BLR T1 around 5:00 AM? I'd love to share a cab from Indiranagar.", -20),
            ("u-vikram", "text", "Count me in for cab sharing! Leaving from Koramangala around 4:45 AM with 1 cabin bag.", -14),
            ("u-ananya", "text", "Pickup at Terminal 1 Departure Gate 4 sounds easiest. Should we lock that in a poll?", -8),
            ("u-nisha", "text", "Yes! Also let's check shared SUV from Dabolim (GOI) airport straight to Calangute after we land at 8:05 AM.", -3),
        ]
        for sender, mtype, body, h_off in goa_msgs:
            conn.execute(
                """INSERT INTO messages (id, conversation_id, sender_id, message_type, body, created_at)
                   VALUES (?,?,?,?,?,?)""",
                (db.new_id(), "conv-grp-blr-goi-15", sender, mtype, body, _iso_offset(h_off)),
            )

        del_msgs = [
            ("u-dev", "announcement", "Demo group quotation received at ₹6,350/person (vs ₹7,400 individual estimate). Please review in the Flight & Quote tab!", -12),
            ("u-arjun", "text", "Looks solid! That's ₹1,050 estimated savings each. Happy to split an SUV from DEL T3 Gate 5 to Connaught Place.", -6),
            ("u-kabir", "text", "I'm in for the DEL airport cab share too — arriving on the same 9:05 AM flight.", -2),
        ]
        for sender, mtype, body, h_off in del_msgs:
            conn.execute(
                """INSERT INTO messages (id, conversation_id, sender_id, message_type, body, created_at)
                   VALUES (?,?,?,?,?,?)""",
                (db.new_id(), "conv-grp-blr-del-22", sender, mtype, body, _iso_offset(h_off)),
            )

        # Sample direct conversation (Arjun <-> Priya)
        conn.execute(
            """INSERT INTO conversations (id, type, group_id, title, created_by, created_at, updated_at)
               VALUES ('conv-dm-arjun-priya','direct',NULL,'Priya Sharma','u-priya',?,?)""",
            (now, now),
        )
        conn.execute(
            "INSERT INTO conversation_members (id, conversation_id, user_id, member_status, unread_count, joined_at) VALUES (?,'conv-dm-arjun-priya','u-arjun','accepted',1,?)",
            (db.new_id(), now),
        )
        conn.execute(
            "INSERT INTO conversation_members (id, conversation_id, user_id, member_status, unread_count, joined_at) VALUES (?,'conv-dm-arjun-priya','u-priya','accepted',0,?)",
            (db.new_id(), now),
        )
        conn.execute(
            "INSERT INTO messages (id, conversation_id, sender_id, message_type, body, created_at) VALUES (?,'conv-dm-arjun-priya','u-priya','text',?,?)",
            (db.new_id(), "Hey Arjun! Saw your Jaipur group — thinking of joining with 2 friends. Also our Goa group has 4 seats left if you want in!", _iso_offset(-4)),
        )

        # Sample pending message request (Rohan -> Arjun)
        conn.execute(
            """INSERT INTO conversations (id, type, group_id, title, created_by, created_at, updated_at)
               VALUES ('conv-dm-req-rohan','direct',NULL,'Rohan Kulkarni','u-rohan',?,?)""",
            (now, now),
        )
        conn.execute(
            "INSERT INTO conversation_members (id, conversation_id, user_id, member_status, unread_count, joined_at) VALUES (?,'conv-dm-req-rohan','u-arjun','request_pending',1,?)",
            (db.new_id(), now),
        )
        conn.execute(
            "INSERT INTO conversation_members (id, conversation_id, user_id, member_status, unread_count, joined_at) VALUES (?,'conv-dm-req-rohan','u-rohan','accepted',0,?)",
            (db.new_id(), now),
        )
        conn.execute(
            "INSERT INTO messages (id, conversation_id, sender_id, message_type, body, created_at) VALUES (?,'conv-dm-req-rohan','u-rohan','text',?,?)",
            (db.new_id(), "Hi Arjun! Are you still looking for a shared cab from BLR T1 to Indiranagar after the Delhi return?", _iso_offset(-1)),
        )

        # Sample Polls inside Goa & Delhi groups
        conn.execute(
            """INSERT INTO polls (id, group_id, conversation_id, created_by, question, is_closed, created_at)
               VALUES ('poll-goa-1','grp-blr-goi-15','conv-grp-blr-goi-15','u-priya','Which airport pickup point should we meet at (BLR T1)?',0,?)""",
            (now,),
        )
        for idx, (oid, text, voters) in enumerate([
            ("opt-goa-1a", "T1 Departure Gate 4", ["u-priya", "u-ananya", "u-vikram", "u-nisha", "u-m11"]),
            ("opt-goa-1b", "T1 Coffee Counter (Near Check-in)", ["u-rohan", "u-kabir", "u-m12"]),
            ("opt-goa-1c", "Meet directly at Boarding Gate", ["u-meera", "u-m13"]),
        ]):
            conn.execute("INSERT INTO poll_options (id, poll_id, option_text, sort_order) VALUES (?,?,?,?)", (oid, "poll-goa-1", text, idx))
            for v in voters:
                conn.execute("INSERT INTO poll_votes (id, poll_id, option_id, user_id, voted_at) VALUES (?,?,?,?,?)", (db.new_id(), "poll-goa-1", oid, v, now))

        conn.execute(
            """INSERT INTO polls (id, group_id, conversation_id, created_by, question, is_closed, created_at)
               VALUES ('poll-del-1','grp-blr-del-22','conv-grp-blr-del-22','u-dev','Which shared cab departure time from DEL T3 is better?',0,?)""",
            (now,),
        )
        for idx, (oid, text, voters) in enumerate([
            ("opt-del-1a", "09:45 AM (Right after baggage)", ["u-dev", "u-arjun", "u-kabir"]),
            ("opt-del-1b", "10:15 AM (Quick coffee buffer)", ["u-meera", "u-priya"]),
        ]):
            conn.execute("INSERT INTO poll_options (id, poll_id, option_text, sort_order) VALUES (?,?,?,?)", (oid, "poll-del-1", text, idx))
            for v in voters:
                conn.execute("INSERT INTO poll_votes (id, poll_id, option_id, user_id, voted_at) VALUES (?,?,?,?,?)", (db.new_id(), "poll-del-1", oid, v, now))

        # Smart Cab Sharing groups (Kempegowda BLR airport corridors)
        blr = config.CITIES["BLR"]
        cabs_seed = [
            ("cab-ecity", "u-priya", "Electronic City", "T1 Arrivals Pillar P12", 18.5, "SUV (6-seater)", 4, 5, [("u-priya", "creator"), ("u-rohan", "passenger"), ("u-dev", "passenger")]),
            ("cab-kora", "u-kabir", "Koramangala", "T1 Arrivals Cab Lane 2", 20.0, "Sedan (4-seater)", 4, 3, [("u-kabir", "creator"), ("u-vikram", "passenger")]),
            ("cab-indi", "u-arjun", "Indiranagar", "T2 Arrivals Zone B", 21.0, "Sedan (4-seater)", 4, 3, [("u-arjun", "creator"), ("u-sneha", "passenger")]),
            ("cab-white", "u-nisha", "Whitefield", "T2 Arrivals Gate 3", 22.5, "SUV (6-seater)", 5, 6, [("u-nisha", "creator"), ("u-meera", "passenger"), ("u-ananya", "passenger")]),
        ]
        for cid, creator, area, pickup, hours_ahead, vtype, max_s, lug, members in cabs_seed:
            info = config.BENGALURU_AREAS[area]
            conn.execute(
                """INSERT INTO cab_groups (id, creator_id, airport_code, airport_name, pickup_point, destination_area,
                   arrival_time, departure_window_mins, vehicle_type, max_seats, luggage_capacity, distance_km,
                   estimated_total_fare, origin_lat, origin_lng, dest_lat, dest_lng, status, notes, is_demo, created_at)
                   VALUES (?,?,?,?,?,?,?,30,?,?,?,?,?,?,?,?,?,'open',?,1,?)""",
                (
                    cid, creator, "BLR", blr["airport"], pickup, area,
                    _iso_offset(hours_ahead), vtype, max_s, lug, info["distance_km"], info["base_fare"],
                    blr["airport_lat"], blr["airport_lng"], info["lat"], info["lng"],
                    f"AI-clustered airport ride toward {area}. Fare split is illustrative — confirm together before booking.",
                    now,
                ),
            )
            for uid, role in members:
                conn.execute(
                    "INSERT INTO cab_members (id, cab_group_id, user_id, role, seats, luggage_count, status, joined_at) VALUES (?,?,?,?,1,1,'joined',?)",
                    (db.new_id(), cid, uid, role, now),
                )

        # Notifications for Arjun
        notifs = [
            ("u-arjun", "ai_match", "AI found 25 travellers heading to Goa", "Two cohorts around 15–16 Jan 2027 match your budget and beach/cafe preferences.", "#/explore"),
            ("u-arjun", "quote_update", "Demo group quote ready for Delhi", "Air India (Demo Quote) received at ₹6,350/person vs ₹7,400 individual estimate.", "#/groups/grp-blr-del-22"),
            ("u-arjun", "cab_match", "Shared cab match: BLR → Electronic City", "3 travellers arriving in your window need 1 more rider to split ₹1,650 down to ₹413 est.", "#/cabs"),
            ("u-arjun", "direct_message", "New message from Priya Sharma", "Hey Arjun! Saw your Jaipur group — thinking of joining with 2 friends.", "#/messages"),
            ("u-arjun", "poll", "Poll live in Delhi Heritage Cohort", "Vote on your preferred shared cab departure time from DEL T3.", "#/groups/grp-blr-del-22"),
        ]
        for uid, cat, title, body, link in notifs:
            conn.execute(
                "INSERT INTO notifications (id, user_id, category, title, body, link_path, is_read, created_at) VALUES (?,?,?,?,?,?,0,?)",
                (db.new_id(), uid, cat, title, body, link, now),
            )
    seed_drivers_if_empty()
    seed_india_flights_if_missing()
    seed_citywide_cabs_if_missing()
