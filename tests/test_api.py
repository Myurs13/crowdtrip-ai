"""Automated end-to-end API, authorization, matching, and workflow tests for CrowdTrip AI."""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Use isolated temp DB for clean deterministic tests
_tmp = tempfile.TemporaryDirectory()
os.environ["DATABASE_PATH"] = str(Path(_tmp.name) / "test_crowdtrip.db")
os.environ["GEMINI_API_KEY"] = ""

from aiohttp.test_utils import TestClient, TestServer
from server.app import create_app


async def run_all_tests() -> None:
    app = create_app()
    async with TestClient(TestServer(app)) as client:
        # 1. Health & public config (must not leak secrets)
        r = await client.get("/api/health")
        assert r.status == 200
        cfg = await (await client.get("/api/config/public")).json()
        assert cfg["app_name"] == "CrowdTrip AI"
        assert "GEMINI_API_KEY" not in str(cfg)

        # 2. Protected routes block unauthenticated users
        r = await client.get("/api/trips")
        assert r.status == 401
        r = await client.post("/api/groups/grp-blr-goi-15/join")
        assert r.status == 401

        # 3. Demo login
        r = await client.post("/api/auth/login", json={"email": "arjun@crowdtrip.demo", "password": "wrong"})
        assert r.status == 401
        r = await client.post("/api/auth/login", json={"email": "arjun@crowdtrip.demo", "password": "CrowdTrip2027"})
        assert r.status == 200
        arjun = (await r.json())["user"]
        assert "password_hash" not in arjun

        # 4. Dashboard & Goa demo cohort check (16/20, ₹5,000 -> ₹4,300)
        dash = await (await client.get("/api/dashboard")).json()
        assert dash["stats"]["active_groups"] >= 7
        goa = next(g for g in dash["groups"] if g["id"] == "grp-blr-goi-15")
        assert goa["member_count"] == 16
        assert goa["required_members"] == 20
        assert goa["individual_fare_estimate"] == 5000
        assert goa["group_fare_estimate"] == 4300
        assert goa["estimated_savings_pp"] == 700

        # 5. AI Traveller Matching returns ranked matches
        mres = await (await client.post("/api/ai/match", json={
            "origin_code": "BLR", "destination_code": "GOI", "departure_date": "2027-01-15", "budget": 5000
        })).json()
        assert mres["matches"][0]["destination_code"] == "GOI"
        assert mres["matches"][0]["match_score"] >= 80

        # 6. Join Goa group + duplicate prevention
        j1 = await client.post("/api/groups/grp-blr-goi-15/join")
        assert j1.status == 200
        j1_data = await j1.json()
        assert j1_data["group"]["member_count"] == 17
        j2 = await client.post("/api/groups/grp-blr-goi-15/join")
        assert j2.status == 409  # Duplicate prevented!

        # 7. Group chat send & AI Coordinator works for joined member
        conv_id = j1_data["group"]["conversation_id"]
        msg_r = await client.post(f"/api/conversations/{conv_id}/messages", json={"body": "Count me in for shared SUV at Gate 4 around 5:00 AM!"})
        assert msg_r.status == 201
        coord_r = await client.post("/api/groups/grp-blr-goi-15/coordinator")
        assert coord_r.status == 200
        coord = await coord_r.json()
        assert coord["mode"] == "demo"
        assert "Arjun Mehta" in coord["cab_interested"]

        # 8. Create Poll & vote
        poll_r = await client.post("/api/groups/grp-blr-goi-15/polls", json={"question": "Shared cab luggage limit?", "options": ["1 bag", "2 bags"]})
        assert poll_r.status == 201
        polls = (await poll_r.json())["polls"]
        top_poll = polls[0]
        vote_r = await client.post(f"/api/polls/{top_poll['id']}/vote", json={"option_id": top_poll["options"][0]["id"]})
        assert vote_r.status == 200

        # 9. Create new group + request demo quote + confirm demo participation
        cg_r = await client.post("/api/groups", json={
            "title": "Test Kochi Weekend",
            "origin_code": "BLR", "destination_code": "COK",
            "departure_date": "2027-02-10", "required_members": 10, "budget_per_person": 4200,
        })
        assert cg_r.status == 201
        new_gid = (await cg_r.json())["group"]["id"]
        qt_r = await client.post(f"/api/groups/{new_gid}/quotes/request", json={})
        assert qt_r.status == 201
        qid = (await qt_r.json())["quote"]["id"]
        cf_r = await client.post(f"/api/groups/{new_gid}/quotes/{qid}/confirm")
        assert cf_r.status == 200
        assert (await cf_r.json())["booking"]["booking_status"] == "confirmed_demo"

        # 10. AI Travel Assistant (honest Demo AI Mode + voice intents)
        ai_r = await client.post("/api/ai/assistant", json={"prompt": "Find a shared cab from Bengaluru airport to Electronic City."})
        assert ai_r.status == 200
        ai_data = await ai_r.json()
        assert ai_data["mode_label"] == "Demo AI Mode"
        assert len(ai_data["cards"]) >= 1
        assert "spoken_text" in ai_data and len(ai_data["spoken_text"]) > 10

        v_goa = await (await client.post("/api/ai/assistant", json={"prompt": "Find groups travelling from Bengaluru to Goa."})).json()
        assert any("Goa" in c.get("title", "") for c in v_goa["cards"])

        v_budget = await (await client.post("/api/ai/assistant", json={"prompt": "Show me budget trips under ₹5,000."})).json()
        assert len(v_budget["cards"]) >= 1

        v_manali = await (await client.post("/api/ai/assistant", json={"prompt": "Plan a three-day trip to Manali."})).json()
        assert any(c.get("type") == "itinerary" and "Manali" in c.get("title", "") for c in v_manali["cards"])

        v_count = await (await client.post("/api/ai/assistant", json={"prompt": "How many people have joined the Goa group?"})).json()
        assert "17" in v_count["reply"] or "16" in v_count["reply"]

        v_nav = await (await client.post("/api/ai/assistant", json={"prompt": "Open my trips."})).json()
        assert v_nav["navigate_to"] == "#/trips"

        # 11. Cab Sharing matching + join + confirm + cancel
        cab_m = await (await client.post("/api/cabs/match", json={"airport_code": "BLR", "destination_area": "Electronic City"})).json()
        assert "Electronic City" in cab_m["matches"][0]["destination_area"]
        cj = await client.post("/api/cabs/cab-ecity/join", json={"seats": 1, "luggage_count": 1})
        assert cj.status == 200
        cc = await client.post("/api/cabs/cab-ecity/confirm")
        assert cc.status == 200
        cx = await client.post("/api/cabs/cab-ecity/cancel")
        assert cx.status == 200

        # 12. Strict unauthorized chat isolation: register a brand new user and ensure they CANNOT read Goa group chat!
        reg_r = await client.post("/api/auth/register", json={
            "full_name": "Outsider User", "email": "outsider@example.com", "password": "SafePassword9"
        })
        assert reg_r.status == 201
        unauth_chat = await client.get(f"/api/conversations/{conv_id}/messages")
        assert unauth_chat.status == 403
        unauth_coord = await client.post("/api/groups/grp-blr-goi-15/coordinator")
        assert unauth_coord.status == 403

        # 13. SPA index & static assets served
        spa = await client.get("/")
        assert spa.status == 200
        assert "CrowdTrip" in await spa.text()
        js = await client.get("/js/map_real.js")
        assert js.status == 200

        # 13b. Real Map APIs (landmarks, coordinate validation, AI map query)
        geo = await (await client.get("/api/map/geocode?q=")).json()
        lm_names = [x["short"] for x in geo["results"]]
        for req_lm in ("BLR Airport", "Electronic City", "Whitefield", "Indiranagar", "MG Road", "Koramangala", "Majestic", "Yelahanka"):
            assert req_lm in lm_names, f"Missing landmark {req_lm}"

        bad_rt = await client.get("/api/map/route?from_lat=999&from_lng=77&to_lat=12.9&to_lng=77.6")
        assert bad_rt.status == 400

        ai_map = await (await client.post("/api/map/ai-query", json={"prompt": "Show me people travelling to Goa."})).json()
        assert "GOI" in ai_map["highlight_flight_codes"]
        assert ai_map["layers"]["groups"] is True

        ai_map_cab = await (await client.post("/api/map/ai-query", json={"prompt": "Find available cab-sharing groups near Bengaluru airport."})).json()
        assert ai_map_cab["layers"]["cabs"] is True
        assert "match_shared_cab" in ai_map_cab["tool_calls"]

        ai_map_fl = await (await client.post("/api/map/ai-query", json={"prompt": "Show flights from Bengaluru to Delhi."})).json()
        assert "DEL" in ai_map_fl["highlight_flight_codes"]
        assert "search_flights" in ai_map_fl["tool_calls"]

        ai_map_pan = await (await client.post("/api/map/ai-query", json={"prompt": "Show flights from Delhi to Mumbai."})).json()
        assert "DEL" in ai_map_pan["highlight_flight_codes"] and "BOM" in ai_map_pan["highlight_flight_codes"]
        assert "search_flights" in ai_map_pan["tool_calls"]

        dash_pan = await (await client.get("/api/dashboard")).json()
        routes = {(f["origin_code"], f["destination_code"]) for f in dash_pan.get("flights", [])}
        assert ("DEL", "BOM") in routes and ("BOM", "GOI") in routes and ("HYD", "DEL") in routes

        # 13c. City-wide Bengaluru Cab Map APIs (all 5 zones + AI route match + custom route cab creation)
        blr_geo = await (await client.get("/api/map/geocode?scope=bengaluru&q=Marathahalli")).json()
        assert any("Marathahalli" in x["short"] for x in blr_geo["results"])
        blr_rev = await (await client.get("/api/map/geocode?lat=12.9698&lng=77.7500")).json()
        assert "Whitefield" in blr_rev["results"][0]["name"]

        for q in [
            "Find people travelling from Whitefield to Electronic City.",
            "Find cab-sharing groups near Marathahalli.",
            "Find travellers going from HSR Layout to Bengaluru airport.",
            "Suggest suitable pickup points for multiple passengers.",
        ]:
            cm_res = await (await client.post("/api/cabs/ai-match", json={"prompt": q})).json()
            assert len(cm_res["matches"]) >= 1
            assert len(cm_res["suggested_pickups"]) >= 1

        cabs_list = await (await client.get("/api/cabs")).json()
        cab_routes = {(c["pickup_point"], c["destination_area"]) for c in cabs_list["cabs"]}
        assert ("Whitefield (ITPL)", "Electronic City Phase 1") in cab_routes
        assert ("Yelahanka New Town", "Koramangala 4th Block") in cab_routes
        assert ("Hebbal Flyover", "Marathahalli Bridge") in cab_routes
        assert ("Rajajinagar Metro", "HSR Layout Sector 2") in cab_routes

        # 14. Public profile masks private email/phone
        pub = await (await client.get("/api/users/u-priya")).json()
        assert "email" not in pub["profile"]
        assert "phone" not in pub["profile"]
        assert "password_hash" not in pub["profile"]

        print("ALL 14 END-TO-END TESTS PASSED!")

    from server import db
    db.close_thread_conn()
    try:
        _tmp.cleanup()
    except Exception:
        pass


if __name__ == "__main__":
    asyncio.run(run_all_tests())
