"""Automated tests for CrowdTrip AI MCP server, client, atomic driver assignment, and flight-to-cab workflow."""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

_tmp = tempfile.TemporaryDirectory()
os.environ["DATABASE_PATH"] = str(Path(_tmp.name) / "test_mcp.db")
os.environ["GEMINI_API_KEY"] = ""

from server import ai_service, db, seed
from server.mcp_client import mcp_client
from server.mcp_server import mcp_server


async def run_mcp_tests() -> None:
    db.init_db()
    seed.seed_if_empty()

    # Load demo user
    conn = db.get_conn()
    user = dict(conn.execute("SELECT * FROM users WHERE email = ?", ("arjun@crowdtrip.demo",)).fetchone())

    # 1. MCP JSON-RPC initialize & tools/list
    init_resp = mcp_client.initialize()
    assert init_resp["result"]["protocolVersion"] == "2024-11-05"

    tools = mcp_client.list_tools()
    names = {t["name"] for t in tools}
    expected = {
        "search_flights", "get_flight_details", "compare_flight_fares", "find_matching_travellers",
        "find_available_drivers", "recommend_vehicle", "match_shared_cab", "assign_driver", "update_ride",
    }
    assert expected.issubset(names), f"Missing tools: {expected - names}"

    # 2. Read tools via JSON-RPC handle_jsonrpc
    sf_rpc = mcp_server.handle_jsonrpc({
        "jsonrpc": "2.0", "id": 10, "method": "tools/call",
        "params": {"name": "search_flights", "arguments": {"origin": "BLR", "destination": "GOI", "passengers": 2}},
    }, user=user)
    assert not sf_rpc["result"]["isError"]
    flights = sf_rpc["result"]["structuredContent"]["flights"]
    assert len(flights) >= 1
    fid = flights[0]["id"]

    fd = mcp_client.call_tool("get_flight_details", {"flight_id": fid}, user=user)
    assert fd["flight"]["id"] == fid
    assert fd["flight"]["suggested_pickup_time"]

    cf = mcp_client.call_tool("compare_flight_fares", {"flight_id": fid, "passengers": 4}, user=user)
    assert cf["total_estimated_savings"] >= 0
    assert cf["is_demo"] is True

    mt = mcp_client.call_tool("find_matching_travellers", {"origin": "BLR", "destination": "GOI"}, user=user)
    assert mt["count"] >= 1

    # 3. Hard-constraint rejection check: 7 passengers at BLR rejects 4-seater sedans
    drv_res = mcp_client.call_tool("find_available_drivers", {"airport_code": "BLR", "passengers": 7, "luggage": 4}, user=user)
    assert all(d["seat_capacity"] >= 7 for d in drv_res["drivers"])
    assert len(drv_res["rejected"]) >= 3

    # 4. Shared cab matching
    mc = mcp_client.call_tool("match_shared_cab", {"airport_code": "BLR", "destination_area": "Electronic City"}, user=user)
    assert mc["count"] >= 1

    # 5. Auth & confirmation gates on assign_driver
    unauth = mcp_server.handle_jsonrpc({
        "jsonrpc": "2.0", "id": 11, "method": "tools/call",
        "params": {"name": "assign_driver", "arguments": {"driver_id": "drv-goi-1", "confirmed": True}},
    }, user=None)
    assert unauth["result"]["isError"] is True

    no_confirm = mcp_server.handle_jsonrpc({
        "jsonrpc": "2.0", "id": 12, "method": "tools/call",
        "params": {"name": "assign_driver", "arguments": {"driver_id": "drv-goi-1", "confirmed": False}},
    }, user=user)
    assert no_confirm["result"]["isError"] is True

    # 6. Complete TripPilot AI workflow via assistant + explicit confirmation + double-booking check
    groups = [dict(r) for r in conn.execute("SELECT * FROM travel_groups").fetchall()]
    for g in groups:
        g["member_count"] = conn.execute("SELECT COUNT(*) FROM group_members WHERE group_id = ?", (g["id"],)).fetchone()[0]
    cabs = [dict(r) for r in conn.execute("SELECT * FROM cab_groups").fetchall()]
    for c in cabs:
        c["seats_taken"] = conn.execute("SELECT COALESCE(SUM(seats),0) FROM cab_members WHERE cab_group_id = ?", (c["id"],)).fetchone()[0]

    ai_fl = await ai_service.answer_assistant("Find a cheap flight from Bengaluru to Goa.", groups, cabs, user)
    assert "search_flights" in ai_fl["tool_calls"]

    ai_rec = await ai_service.answer_assistant("Assign the best available driver after my flight lands.", groups, cabs, user)
    assert "recommend_vehicle" in ai_rec["tool_calls"]
    pa = ai_rec["pending_action"]
    assert pa and pa["type"] == "confirm_driver_assignment"

    confirm = mcp_client.call_tool("assign_driver", {
        "driver_id": pa["driver_id"],
        "flight_id": pa["flight_id"],
        "destination_area": pa["destination_area"],
        "passengers": pa["passengers"],
        "luggage": pa["luggage"],
        "pickup_time": pa["pickup_time"],
        "distance_km": pa["distance_km"],
        "confirmed": True,
    }, user=user)
    itin_id = confirm["itinerary_id"]
    assert itin_id is not None

    # Attempt conflicting double-booking of the SAME driver -> must fail!
    conflict_caught = False
    try:
        mcp_client.call_tool("assign_driver", {
            "driver_id": pa["driver_id"],
            "flight_id": pa["flight_id"],
            "destination_area": "Panaji",
            "passengers": 1,
            "luggage": 1,
            "confirmed": True,
        }, user=user)
    except RuntimeError:
        conflict_caught = True
    assert conflict_caught, "Expected double-booking conflict error!"

    # 7. Delayed flight updates pickup time & itinerary via AI assistant
    ai_delay = await ai_service.answer_assistant("My flight is delayed by one hour. Update my pickup.", groups, cabs, user)
    assert "update_ride" in ai_delay["tool_calls"]

    itin = dict(conn.execute("SELECT * FROM itineraries WHERE id = ?", (itin_id,)).fetchone())
    assert itin["delay_minutes"] == 60
    assert itin["status"] == "updated_delay_demo"

    # 8. Invalid JSON-RPC method rejected cleanly
    bad_rpc = mcp_server.handle_jsonrpc({"jsonrpc": "2.0", "id": 99, "method": "does/not/exist"})
    assert "error" in bad_rpc and bad_rpc["error"]["code"] == -32601

    print("ALL 8 MCP & FLIGHT-TO-CAB WORKFLOW TESTS PASSED!")

    db.close_thread_conn()
    try:
        _tmp.cleanup()
    except Exception:
        pass


if __name__ == "__main__":
    asyncio.run(run_mcp_tests())
