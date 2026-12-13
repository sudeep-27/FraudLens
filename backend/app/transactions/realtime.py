import asyncio
import json
from typing import Any, Dict, List
from fastapi import WebSocket


class RealtimeMonitorHub:
    """In-memory pub/sub hub for WebSocket and SSE live transaction monitoring."""

    def __init__(self) -> None:
        self.ws_clients: List[WebSocket] = []
        self.sse_queues: List[asyncio.Queue] = []

    async def connect_ws(self, ws: WebSocket) -> None:
        await ws.accept()
        self.ws_clients.append(ws)

    def disconnect_ws(self, ws: WebSocket) -> None:
        if ws in self.ws_clients:
            self.ws_clients.remove(ws)

    def register_sse(self) -> asyncio.Queue:
        q: asyncio.Queue = asyncio.Queue(maxsize=100)
        self.sse_queues.append(q)
        return q

    def unregister_sse(self, q: asyncio.Queue) -> None:
        if q in self.sse_queues:
            self.sse_queues.remove(q)

    def publish_sync(self, event: Dict[str, Any]) -> None:
        payload = json.dumps(event)
        for q in list(self.sse_queues):
            try:
                q.put_nowait(payload)
            except asyncio.QueueFull:
                pass
        if self.ws_clients:
            try:
                loop = asyncio.get_running_loop()
                loop.create_task(self._broadcast_ws(payload))
            except RuntimeError:
                pass

    async def _broadcast_ws(self, payload: str) -> None:
        dead: List[WebSocket] = []
        for ws in list(self.ws_clients):
            try:
                await ws.send_text(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.disconnect_ws(ws)


monitor_hub = RealtimeMonitorHub()
