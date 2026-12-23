"""FastAPI 应用入口。"""
import asyncio
from contextlib import asynccontextmanager
from typing import List

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .api import (
    routes_chat,
    routes_ingest,
    routes_knowledge,
    routes_roadtest,
    routes_sessions,
    routes_sim,
    routes_traces,
)
from .config import (
    CORS_ORIGINS,
    DEFAULT_BASE_URL,
    DEFAULT_MODEL,
    MAX_STEPS,
    ROADTEST_API_URL,
    ROADTEST_SYNC_INTERVAL_S,
)
from .database import init_db
from .ingestion.service import sync_once


async def _sync_loop() -> None:
    """按配置间隔定时从真实路测平台拉取数据。"""
    while True:
        await asyncio.sleep(ROADTEST_SYNC_INTERVAL_S)
        await asyncio.to_thread(sync_once)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    sync_task = None
    if ROADTEST_API_URL and ROADTEST_SYNC_INTERVAL_S > 0:
        sync_task = asyncio.create_task(_sync_loop())
    yield
    if sync_task:
        sync_task.cancel()


app = FastAPI(
    title="AD Data-Loop Copilot API",
    description="智驾路测 Corner Case 挖掘与仿真闭环 Agent 后端",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS or ["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(routes_chat.router)
app.include_router(routes_sessions.router)
app.include_router(routes_sim.router)
app.include_router(routes_knowledge.router)
app.include_router(routes_roadtest.router)
app.include_router(routes_traces.router)
app.include_router(routes_ingest.router)


class HealthOut(BaseModel):
    status: str
    service: str
    version: str
    max_steps: int
    default_base_url: str
    default_model: str


@app.get("/api/health", response_model=HealthOut)
def health():
    return HealthOut(
        status="ok",
        service="ad-dataloop-copilot",
        version="1.0.0",
        max_steps=MAX_STEPS,
        default_base_url=DEFAULT_BASE_URL,
        default_model=DEFAULT_MODEL,
    )


@app.get("/")
def root():
    return {"service": "ad-dataloop-copilot", "docs": "/docs", "health": "/api/health"}
