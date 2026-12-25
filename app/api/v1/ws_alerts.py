"""WebSocket broadcast manager for real-time verified alerts & Metro status updates."""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

router = APIRouter(tags=["realtime"])


class AlertBroadcaster:
    def __init__(self) -> None:
        self._connections: set[WebSocket] = set()

    async def connect(self, ws: WebSocket) -> None:
        await ws.accept()
        self._connections.add(ws)

    def disconnect(self, ws: WebSocket) -> None:
        self._connections.discard(ws)

    async def broadcast(self, event_type: str, payload: dict[str, Any]) -> None:
        message = json.dumps({"event": event_type, "data": payload}, default=str)
        dead: list[WebSocket] = []
        for conn in list(self._connections):
            try:
                await conn.send_text(message)
            except Exception:  # noqa: BLE001
                dead.append(conn)
        for conn in dead:
            self._connections.discard(conn)


broadcaster = AlertBroadcaster()


@router.websocket("/ws/alerts")
async def ws_alerts(websocket: WebSocket) -> None:
    await broadcaster.connect(websocket)
    try:
        await websocket.send_json(
            {
                "event": "connected",
                "data": {
                    "service": "TOPO Alert Stream",
                    "note": "Only verified official status changes and ingested alerts are broadcast.",
                },
            }
        )
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        broadcaster.disconnect(websocket)
