from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.services.sync_service import sync_service
from app.services.task_service import task_service

router = APIRouter(tags=["websocket"])


@router.websocket("/ws/tasks/{task_id}")
async def task_ws(websocket: WebSocket, task_id: str) -> None:
    await sync_service.connect(task_id, websocket)
    task = task_service.get(task_id)
    if task:
        await websocket.send_json({"type": "task_update", "payload": task.model_dump(mode="json")})
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        await sync_service.disconnect(task_id, websocket)
