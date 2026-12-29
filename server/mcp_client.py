"""CrowdTrip AI — MCP Client used by the AI Travel Assistant (TripPilot).

Discovers and invokes MCP tools through the JSON-RPC 2.0 interface so all
recommendations, driver assignments, and itinerary updates are grounded in
real validated backend logic.
"""
from __future__ import annotations

from typing import Any

from .mcp_server import CrowdTripMCPServer, mcp_server


class TripPilotMCPClient:
    def __init__(self, server: CrowdTripMCPServer = mcp_server) -> None:
        self._server = server
        self._seq = 0

    def _next_id(self) -> int:
        self._seq += 1
        return self._seq

    def initialize(self) -> dict[str, Any]:
        return self._server.handle_jsonrpc({"jsonrpc": "2.0", "id": self._next_id(), "method": "initialize"})

    def list_tools(self) -> list[dict[str, Any]]:
        resp = self._server.handle_jsonrpc({"jsonrpc": "2.0", "id": self._next_id(), "method": "tools/list"})
        return (resp.get("result") or {}).get("tools") or []

    def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        user: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        resp = self._server.handle_jsonrpc(
            {
                "jsonrpc": "2.0",
                "id": self._next_id(),
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments or {}},
            },
            user=user,
        )
        result = resp.get("result") or {}
        if resp.get("error"):
            raise RuntimeError(resp["error"].get("message", "MCP RPC error"))
        if result.get("isError"):
            text = ""
            content = result.get("content") or []
            if content:
                text = content[0].get("text", "")
            raise RuntimeError(text or f"MCP tool '{name}' failed.")
        return result.get("structuredContent") or {}


mcp_client = TripPilotMCPClient()
