"""Router pipeline v1."""

import json
import tempfile
from pathlib import Path

from fastapi import APIRouter, File, Form, HTTPException, Request, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.encoders import jsonable_encoder
from pydantic import ValidationError

from core.jobs import cleanup_expired_jobs
from modules.pipeline.schemas import PipelinePayload, ProcessSummaryResponse
from modules.pipeline.service import PipelineValidationError, run_pipeline

router = APIRouter(tags=["pipeline"])


@router.post("/process", response_model=ProcessSummaryResponse)
async def process_pipeline(
    request: Request,
    file: UploadFile = File(...),
    payload: str = Form("{}"),
):
    cleanup_expired_jobs()
    q = getattr(request.app.state, "queue", None)
    if q is None:
        raise HTTPException(status_code=500, detail="Queue no disponible")

    try:
        raw_payload = json.loads(payload) if payload else {}
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"payload JSON inválido: {exc}") from exc

    try:
        payload_model = PipelinePayload.model_validate(raw_payload)
    except ValidationError as exc:
        raise HTTPException(status_code=422, detail=jsonable_encoder(exc.errors())) from exc
    payload_obj = payload_model.model_dump()

    suffix = Path(file.filename or "source.xlsx").suffix or ".xlsx"
    with tempfile.NamedTemporaryFile(prefix="cesta_src_", suffix=suffix, delete=False) as tmp:
        tmp.write(await file.read())
        src_path = Path(tmp.name)

    try:
        fut = q.submit(run_pipeline, str(src_path), payload_obj)
        try:
            result = await run_in_threadpool(fut.result)
        except PipelineValidationError as exc:
            raise HTTPException(status_code=exc.status_code, detail={"message": str(exc), "details": exc.details})
        return result
    finally:
        src_path.unlink(missing_ok=True)
