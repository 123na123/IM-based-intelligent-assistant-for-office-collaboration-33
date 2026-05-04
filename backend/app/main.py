from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.routes_lark_events import router as lark_events_router
from app.api.routes_tasks import router as tasks_router
from app.api.routes_ws import router as ws_router
from app.config import get_settings
from app.models.store import init_db

settings = get_settings()
app = FastAPI(title=settings.app_name, version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

init_db()
app.mount("/artifacts", StaticFiles(directory=settings.artifacts_dir), name="artifacts")
app.include_router(tasks_router)
app.include_router(ws_router)
app.include_router(lark_events_router)


@app.get("/health")
async def health() -> dict:
    return {
        "ok": True,
        "app": settings.app_name,
        "lark_cli_enabled": settings.lark_cli_enabled,
        "llm_configured": bool(settings.llm_api_key),
        "llm_base_url": settings.llm_base_url,
        "llm_model": settings.llm_model,
    }
