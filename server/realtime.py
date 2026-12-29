"""WebSocket real-time hub with strict membership authorization."""
from __future__ import annotations

import json
from collections import defaultdict
from typing import Any

from aiohttp import web, WSMsgType

from . import db, security


class RealtimeHub:
    def __init__(self) -> None:
        # user_id -> set of active WebSocket connections
        self.user_sockets: dict[str, set[web.WebSocketResponse]] = defaultdict(set)
        # conversation_id -> set of (user_id, ws)
        self.conv_subs: dict[str, set[tuple[str, web.WebSocketResponse]]] = defaultdict(set)

    def _is_conv_member(self, conversation_id: str, user_id: str) -> bool:
        conn = db.get_conn()
        row = conn.execute(
            """
            SELECT member_status FROM conversation_members
            WHERE conversation_id = ? AND user_id = ?
            """,
            (conversation_id, user_id),
        ).fetchone()
        return row is not None and row["member_status"] != "blocked"

    async def broadcast_to_conversation(self, conversation_id: str, event: dict[str, Any]) -> None:
        payload = json.dumps(event)
        stale: list[tuple[str, web.WebSocketResponse]] = []
        for uid, ws in list(self.conv_subs.get(conversation_id, ())):
            if ws.closed:
                stale.append((uid, ws))
                continue
            try:
                await ws.send_str(payload)
            except Exception:
                stale.append((uid, ws))
        for item in stale:
            self.conv_subs[conversation_id].discard(item)

    async def notify_user(self, user_id: str, event: dict[str, Any]) -> None:
        payload = json.dumps(event)
        stale: list[web.WebSocketResponse] = []
        for ws in list(self.user_sockets.get(user_id, ())):
            if ws.closed:
                stale.append(ws)
                continue
            try:
                await ws.send_str(payload)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self.user_sockets[user_id].discard(ws)

    async def broadcast_global(self, event: dict[str, Any]) -> None:
        payload = json.dumps(event)
        for uid in list(self.user_sockets.keys()):
            stale: list[web.WebSocketResponse] = []
            for ws in list(self.user_sockets[uid]):
                if ws.closed:
                    stale.append(ws)
                    continue
                try:
                    await ws.send_str(payload)
                except Exception:
                    stale.append(ws)
            for ws in stale:
                self.user_sockets[uid].discard(ws)

    async def handle_ws(self, request: web.Request) -> web.WebSocketResponse:
        # Authenticate via signed cookie or query token
        token = request.cookies.get("crowdtrip_session") or request.query.get("token")
        user_id = security.verify_session_token(token)
        if not user_id:
            raise web.HTTPUnauthorized(text="Authentication required for realtime stream.")

        ws = web.WebSocketResponse(heartbeat=25.0)
        await ws.prepare(request)
        self.user_sockets[user_id].add(ws)
        subscribed: set[str] = set()

        await ws.send_str(json.dumps({"type": "connected", "user_id": user_id}))

        try:
            async for msg in ws:
                if msg.type != WSMsgType.TEXT:
                    continue
                try:
                    data = json.loads(msg.data)
                except Exception:
                    continue
                action = data.get("action")
                if action == "subscribe":
                    cid = str(data.get("conversation_id", ""))
                    if cid and self._is_conv_member(cid, user_id):
                        self.conv_subs[cid].add((user_id, ws))
                        subscribed.add(cid)
                        await ws.send_str(json.dumps({"type": "subscribed", "conversation_id": cid}))
                    else:
                        await ws.send_str(json.dumps({"type": "error", "message": "Unauthorized room"}))
                elif action == "unsubscribe":
                    cid = str(data.get("conversation_id", ""))
                    self.conv_subs[cid].discard((user_id, ws))
                    subscribed.discard(cid)
                elif action == "ping":
                    await ws.send_str(json.dumps({"type": "pong"}))
        finally:
            self.user_sockets[user_id].discard(ws)
            for cid in subscribed:
                self.conv_subs[cid].discard((user_id, ws))
        return ws


hub = RealtimeHub()
