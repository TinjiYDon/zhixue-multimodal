from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.api.v1.router import api_router
from app.core.config import settings
from app.services import storage

_STATIC_DIR = Path(__file__).resolve().parents[1] / "static"
_STATIC_DIR.mkdir(parents=True, exist_ok=True)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    from app.db import init_db

    try:
        await init_db()
    except Exception:
        # PG may be offline during pure unit tests; services will raise on use.
        pass
    try:
        storage.ensure_media_bucket()
    except Exception:
        # MinIO may be offline during pure API dev; upload endpoints will 503.
        pass
    yield
    # TODO: graceful shutdown


app = FastAPI(title=settings.app_name, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router, prefix=settings.api_v1_prefix)
app.mount("/static", StaticFiles(directory=str(_STATIC_DIR)), name="static")


@app.get("/health", tags=["health"])
async def health_root():
    return {"status": "ok", "service": settings.app_name}
