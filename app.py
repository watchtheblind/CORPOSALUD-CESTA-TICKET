"""FastAPI entrypoint."""

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from api.v1 import v1_router
from core.metadata import router as health_router
from core.queue import SyncTaskQueue


@asynccontextmanager
async def lifespan(app: FastAPI):
    q = SyncTaskQueue()
    q.start()
    app.state.queue = q
    try:
        yield
    finally:
        q.shutdown(wait=True)


app = FastAPI(title="CORPOSALUD Cesta Ticket API", version="1.0.0", lifespan=lifespan)

_cors_origins = [
    origin.strip()
    for origin in os.environ.get(
        "CORS_ALLOW_ORIGINS",
        "http://localhost:3000,http://localhost:5173,http://127.0.0.1:3000,http://127.0.0.1:5173",
    ).split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials="*" not in _cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(v1_router)
