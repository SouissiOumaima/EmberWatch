"""WebSocket broadcaster: pushes each created or updated alert to connected clients."""

from __future__ import annotations

from fastapi import WebSocket

from emberwatch.common.contracts import Alert


class AlertBroadcaster:
    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._clients.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self._clients.discard(websocket)

    async def broadcast(self, alert: Alert) -> None:
        for client in list(self._clients):
            try:
                await client.send_text(alert.model_dump_json())
            except Exception:
                self.disconnect(client)


broadcaster = AlertBroadcaster()
