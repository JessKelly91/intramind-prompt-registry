"""FastAPI application for the IntraMind Prompt Registry."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import text

from app.api.v1 import router as v1_router
from app.config import get_settings
from app.db import create_schema, engine

settings = get_settings()

app = FastAPI(
    title="IntraMind Prompt Registry",
    description="Runtime source of truth for versioned IntraMind prompts",
    version="0.1.0",
)

cors_origins = settings.cors_origins_list
if not cors_origins and settings.auth_dev_mode:
    cors_origins = [
        "http://localhost:8010",
        "http://127.0.0.1:8010",
        "http://localhost:5173",
    ]

app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "OPTIONS"],
    allow_headers=["Content-Type", "X-API-Key"],
)

app.include_router(v1_router)

static_dir = Path(__file__).resolve().parents[1] / "static"
if static_dir.exists():
    app.mount("/static", StaticFiles(directory=static_dir), name="static")


@app.on_event("startup")
async def _maybe_create_schema() -> None:
    if settings.auto_create_schema:
        await create_schema()


@app.get("/")
async def root():
    index_path = static_dir / "index.html"
    if index_path.exists():
        return FileResponse(index_path)
    return {
        "name": "IntraMind Prompt Registry",
        "version": "0.1.0",
        "health": "/health",
        "api": "/api/v1",
    }


@app.get("/health")
async def health_check():
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))
    return {"status": "healthy", "service": "prompt-registry"}
