"""Gestión de plantilla Excel."""

import hashlib
import os
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse

from config import CONFIG

router = APIRouter(prefix="/template", tags=["template"])

REQUIRED_SHEETS = {"ACTIVOS", "CMP", "RETROACTIVOS"}


def _template_path() -> Path:
    return Path(os.environ.get("TEMPLATE_PATH") or CONFIG.plantilla_path)


def _backup_dir(dest: Path | None = None) -> Path:
    base = Path(dest).resolve().parent if dest is not None else _template_path().resolve().parent
    p = base / "backups"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _inspect(path: Path) -> dict[str, Any]:
    exists = path.exists() and path.is_file()
    info: dict[str, Any] = {
        "path": str(path),
        "exists": exists,
        "openpyxl_readable": False,
        "valid": False,
        "required_sheets": sorted(REQUIRED_SHEETS),
        "sheets_present": [],
        "missing_sheets": sorted(REQUIRED_SHEETS),
        "size_bytes": None,
        "mtime": None,
        "sha256": None,
    }
    if not exists:
        return info
    st = path.stat()
    info["size_bytes"] = st.st_size
    info["mtime"] = datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat()
    info["sha256"] = _sha256(path)
    try:
        from openpyxl import load_workbook

        wb = load_workbook(path, read_only=True, data_only=False)
        try:
            sheets = list(wb.sheetnames)
            info["sheets_present"] = sheets
            info["missing_sheets"] = sorted(REQUIRED_SHEETS - set(sheets))
            info["openpyxl_readable"] = True
            info["valid"] = len(info["missing_sheets"]) == 0
        finally:
            wb.close()
    except Exception as exc:  # noqa: BLE001
        info["error"] = str(exc)
        info["valid"] = False
    return info


def _validate_xlsx(path: Path) -> dict[str, Any]:
    from openpyxl import load_workbook

    try:
        wb = load_workbook(path, read_only=True, data_only=False)
    except Exception as exc:  # noqa: BLE001 - BadZipFile/InvalidFileException y otros
        raise HTTPException(status_code=400, detail=f"Archivo xlsx inválido: {exc}") from exc
    try:
        sheets = list(wb.sheetnames)
        missing = sorted(REQUIRED_SHEETS - set(sheets))
        if missing:
            raise HTTPException(status_code=400, detail=f"Plantilla inválida, faltan hojas: {missing}")
        return {"sheets_present": sheets}
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status_code=400, detail=f"Archivo xlsx inválido: {exc}") from exc
    finally:
        wb.close()


@router.get("/status")
def template_status():
    return _inspect(_template_path())


@router.get("/download")
def template_download():
    path = _template_path()
    if not path.exists():
        raise HTTPException(status_code=404, detail="Plantilla no encontrada")
    return FileResponse(path, filename=path.name)


def _do_replace(src_tmp: Path, dest: Path) -> dict[str, Any]:
    _validate_xlsx(src_tmp)
    dest.parent.mkdir(parents=True, exist_ok=True)
    backup_path = None
    if dest.exists():
        ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        backup_path = _backup_dir(dest) / f"template_{ts}.xlsx"
        shutil.copy2(dest, backup_path)
    fd, tmp_name = tempfile.mkstemp(prefix=".template_swap_", suffix=".xlsx", dir=str(dest.parent))
    os.close(fd)
    tmp_swap = Path(tmp_name)
    try:
        shutil.copy2(src_tmp, tmp_swap)
        os.replace(tmp_swap, dest)
    finally:
        if tmp_swap.exists():
            tmp_swap.unlink(missing_ok=True)
    return {
        "status": "ok",
        "path": str(dest),
        "backup_path": str(backup_path) if backup_path else None,
        "sha256": _sha256(dest),
    }


@router.put("")
async def template_upload(request: Request, file: UploadFile = File(...)):
    if not file.filename or not file.filename.lower().endswith(".xlsx"):
        raise HTTPException(status_code=400, detail="Se requiere archivo .xlsx")

    q = getattr(request.app.state, "queue", None)
    if q is None:
        raise HTTPException(status_code=500, detail="Queue no disponible")

    contents = await file.read()
    with tempfile.NamedTemporaryFile(prefix="cesta_tpl_", suffix=".xlsx", delete=False) as tmp:
        tmp.write(contents)
        tmp_path = Path(tmp.name)
    try:
        # validate before touching real template
        _validate_xlsx(tmp_path)
        fut = q.submit(_do_replace, tmp_path, _template_path())
        return fut.result(timeout=120)
    finally:
        tmp_path.unlink(missing_ok=True)
