"""API v1."""

from fastapi import APIRouter, Depends

from core.auth import verify_token
from core import jobs, metadata, template
from modules.montos.router import router as montos_router
from modules.pipeline.router import router as pipeline_router

v1_router = APIRouter(prefix="/api/v1", dependencies=[Depends(verify_token)])

v1_router.include_router(metadata.v1_router)
v1_router.include_router(template.router)
v1_router.include_router(montos_router)
v1_router.include_router(jobs.router)
v1_router.include_router(pipeline_router)
