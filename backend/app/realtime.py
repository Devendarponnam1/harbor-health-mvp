import asyncio
import json
from collections import defaultdict

from fastapi import WebSocket, WebSocketDisconnect


class ConnectionManager:
    def __init__(self) -> None:
        self._connections: dict[int, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def connect(self, user_id: int, websocket: WebSocket) -> None:
        await websocket.accept(subprotocol="harbor")
        async with self._lock:
            self._connections[user_id].add(websocket)

    async def disconnect(self, user_id: int, websocket: WebSocket) -> None:
        async with self._lock:
            self._connections[user_id].discard(websocket)
            if not self._connections[user_id]:
                self._connections.pop(user_id, None)

    async def publish(self, user_id: int, event: dict) -> None:
        message = json.dumps(event)
        async with self._lock:
            sockets = tuple(self._connections.get(user_id, ()))
        for socket in sockets:
            try:
                await socket.send_text(message)
            except (WebSocketDisconnect, RuntimeError):
                await self.disconnect(user_id, socket)


manager = ConnectionManager()
