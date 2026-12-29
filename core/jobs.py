"""Jobs temporales en disco para artefactos de procesamiento."""

import os
import shutil
import time
import uuid
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse


JOB_ROOT = Path(os.environ.get("CESTA_JOBS_DIR", "/tmp/cesta_jobs"))
JOB_TTL_SECONDS = int(os.environ.get("CESTA_JOB_TTL_SECONDS", "3600"))

router = APIRouter(tags=["jobs"])


def _safe_name(name: str) -> str:
    name = Path(name or "artifact.bin").name
    return name.replace("/", "_").replace("\\", "_") or "artifact.bin"


def ensure_root() -> Path:
    JOB_ROOT.mkdir(parents=True, exist_ok=True)
    return JOB_ROOT


def _validate_job_id(job_id: Optional[str]) -> str:
    if not job_id or job_id in {".", ".."} or "/" in job_id or "\\" in job_id or "\x00" in job_id:
        raise HTTPException(status_code=400, detail="job_id inválido")
    return job_id


def create_job_dir(job_id: Optional[str] = None) -> Path:
    ensure_root()
    jid = _validate_job_id(job_id) if job_id is not None else uuid.uuid4().hex
    root = JOB_ROOT.resolve()
    path = (root / jid).resolve()
    if path == root or root not in path.parents:
        raise HTTPException(status_code=400, detail="job_id inválido")
    path.mkdir(parents=True, exist_ok=True)
    return path


def cleanup_expired_jobs(ttl_seconds: int = JOB_TTL_SECONDS) -> int:
    ensure_root()
    now = time.time()
    removed = 0
    for child in JOB_ROOT.iterdir():
        if not child.is_dir():
            continue
        age = now - child.stat().st_mtime
        if age > ttl_seconds:
            shutil.rmtree(child, ignore_errors=True)
            removed += 1
    return removed


def _resolve_job_artifact(job_id: str, artifact_name: Optional[str] = None) -> Path:
    ensure_root()
    _validate_job_id(job_id)
    root = JOB_ROOT.resolve()
    job_dir = (root / job_id).resolve()
    if job_dir == root or root not in job_dir.parents:
        raise HTTPException(status_code=400, detail="job_id inválido")
    if not job_dir.exists() or not job_dir.is_dir():
        raise HTTPException(status_code=404, detail="Job no encontrado")

    if artifact_name:
        candidate = (job_dir / _safe_name(artifact_name)).resolve()
        if candidate.parent != job_dir:
            raise HTTPException(status_code=400, detail="artifact inválido")
        if not candidate.exists() or not candidate.is_file():
            raise HTTPException(status_code=404, detail="Artefacto no encontrado")
        return candidate

    files = [p for p in job_dir.iterdir() if p.is_file()]
    if not files:
        raise HTTPException(status_code=404, detail="Job sin artefactos")
    # prefer xlsx, then newest
    files.sort(key=lambda p: (p.suffix.lower() != '.xlsx', -p.stat().st_mtime))
    return files[0]


@router.get("/jobs/{job_id}/download")
def download_job(job_id: str):
    path = _resolve_job_artifact(job_id)
    return FileResponse(path, filename=path.name)


@router.get("/jobs/{job_id}/artifacts/{artifact_name}")
def download_job_artifact(job_id: str, artifact_name: str):
    path = _resolve_job_artifact(job_id, artifact_name)
    return FileResponse(path, filename=path.name)
