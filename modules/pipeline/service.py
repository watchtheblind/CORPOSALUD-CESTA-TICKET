"""Servicio pipeline (sin UI)."""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any

from openpyxl import load_workbook

from config import CONFIG
from core.jobs import create_job_dir
from models import EntradaCMPCustom, EntradaRetroactivo
from montos import GestorMontos
from processor_fechas import ProcesadorFechas
from readers import ExcelReader
from writers import PlantillaWriter
from modules.activos.service import procesar_activos
from modules.cmp.service import procesar_cmp
from modules.cmp_custom.service import procesar_cmp_custom
from modules.retroactivos.service import procesar_retroactivos


class PipelineValidationError(ValueError):
    def __init__(self, message: str, status_code: int = 422, details: Any = None):
        super().__init__(message)
        self.status_code = status_code
        self.details = details


def _template_path() -> Path:
    return Path(os.environ.get("TEMPLATE_PATH") or CONFIG.plantilla_path)


def _load_payload(payload: str | dict | Any) -> dict:
    if isinstance(payload, dict):
        return payload
    if isinstance(payload, str):
        payload = payload.strip()
        return json.loads(payload) if payload else {}
    raise PipelineValidationError("payload inválido", 400)


def _validate_retro_montos(gestor: GestorMontos, anio: str, entradas: list[EntradaRetroactivo]) -> None:
    meses_necesarios = sorted({m for e in entradas for m in e.meses})
    faltantes = [m for m in meses_necesarios if not gestor.existe_monto(anio, m)]
    if faltantes:
        raise PipelineValidationError(
            "Faltan montos para meses retroactivos",
            422,
            {"anio": anio, "meses_faltantes": faltantes},
        )


def run_pipeline(source_path: str | Path, payload: str | dict, job_id: str | None = None) -> dict[str, Any]:
    data = _load_payload(payload)
    options = (data.get("options") or {})
    run_activos = bool(options.get("activos", False))
    run_cmp = bool(options.get("cmp", False))
    run_cmp_custom = bool(options.get("cmp_custom", False))
    run_retro = bool(options.get("retroactivos", False))

    if not any([run_activos, run_cmp, run_cmp_custom, run_retro]):
        raise PipelineValidationError("Seleccione al menos una opción", 400)

    anio_actual, mes_actual = ProcesadorFechas.obtener_periodo_actual()
    anio = str(data.get("anio") or anio_actual)

    monto = data.get("monto_mes_actual")
    if monto is None:
        monto = data.get("monto")
    if run_activos and monto is None:
        gestor_monto = GestorMontos(CONFIG.ruta_montos_retroactivos)
        try:
            monto = gestor_monto.obtener_monto(anio_actual, mes_actual)
        finally:
            gestor_monto.close()

    fecha_corte = data.get("fecha_corte") or ProcesadorFechas.calcular_fecha_corte()

    entradas_cmp_custom = [EntradaCMPCustom(**e) for e in (data.get("entradas_cmp_custom") or [])]
    entradas_retro = [EntradaRetroactivo(**e) for e in (data.get("entradas_retroactivos") or [])]

    if run_activos and (monto is None or float(monto) < 0):
        raise PipelineValidationError("monto requerido para activos", 422)
    if run_retro:
        if not entradas_retro:
            raise PipelineValidationError("entradas_retroactivos requeridas para retroactivos", 422)
        gestor = GestorMontos(CONFIG.ruta_montos_retroactivos)
        try:
            _validate_retro_montos(gestor, anio, entradas_retro)
        finally:
            gestor.close()

    job_dir = create_job_dir(job_id)
    source_path = Path(source_path)

    wb = load_workbook(_template_path())
    reader = ExcelReader(str(source_path))
    warnings: list[str] = []
    counts: dict[str, Any] = {"activos": 0, "cmp": 0, "cmp_custom": 0, "retroactivos": 0}

    try:
        # sequential single-workbook pass: activos -> descuento_dias (inside activos) -> cmp -> cmp_custom -> retroactivos
        if run_activos:
            res = procesar_activos(reader, wb, monto=float(monto), fecha_corte=fecha_corte, output_dir=job_dir)
            counts["activos"] = res["procesados"]
            counts["descuento_dias"] = res.get("descuento_dias")
            if res.get("reporte_path"):
                warnings.append(f"reporte_descuento_dias={res['reporte_path']}")
        if run_cmp:
            res = procesar_cmp(reader, wb)
            counts["cmp"] = res["procesados"]
        if run_cmp_custom:
            res = procesar_cmp_custom(wb, entradas_cmp_custom, output_dir=job_dir, usar_plantilla=True)
            counts["cmp_custom"] = res["procesados"]
            if res.get("no_encontrados"):
                warnings.append(f"cmp_custom_no_encontrados={len(res['no_encontrados'])}")
            if res.get("log_path"):
                warnings.append(f"log_cmp_custom={res['log_path']}")
        if run_retro:
            gestor = GestorMontos(CONFIG.ruta_montos_retroactivos)
            try:
                res = procesar_retroactivos(reader, wb, entradas_retro, gestor, anio)
            finally:
                gestor.close()
            counts["retroactivos"] = res["procesados"]
            if res.get("no_encontrados"):
                warnings.append(f"retro_no_encontrados={len(res['no_encontrados'])}")

        # name output
        anio_out, mes_num = ProcesadorFechas.obtener_periodo_actual()
        mes_nombre = ProcesadorFechas.obtener_nombre_mes(mes_num)
        artifact_name = PlantillaWriter.generar_nombre_salida(mes_nombre, anio_out)
        out_path = job_dir / artifact_name
        wb.save(out_path)
    finally:
        reader.cerrar()
        wb.close()

    return {
        "job_id": job_dir.name,
        "status": "completed",
        "artifact_name": artifact_name,
        "download_url": f"/api/v1/jobs/{job_dir.name}/download",
        "counts": counts,
        "warnings": warnings,
    }
