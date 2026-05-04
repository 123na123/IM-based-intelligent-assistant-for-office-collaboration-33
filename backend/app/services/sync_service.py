import asyncio
from collections import defaultdict
from typing import Any

from fastapi import WebSocket


class SyncService:
    def __init__(self) -> None:
        self._connections: dict[str, set[WebSocket]] = defaultdict(set)
        self._lock = asyncio.Lock()

    async def connect(self, task_id: str, websocket: WebSocket) -> None:
        await websocket.accept()
        async with self._lock:
            self._connections[task_id].add(websocket)

    async def disconnect(self, task_id: str, websocket: WebSocket) -> None:
        async with self._lock:
            self._connections[task_id].discard(websocket)

    async def publish(self, task_id: str, message: dict[str, Any]) -> None:
        async with self._lock:
            sockets = list(self._connections.get(task_id, set()))
        stale: list[WebSocket] = []
        for socket in sockets:
            try:
                await socket.send_json(message)
            except Exception:
                stale.append(socket)
        if stale:
            async with self._lock:
                for socket in stale:
                    self._connections[task_id].discard(socket)


sync_service = SyncService()
