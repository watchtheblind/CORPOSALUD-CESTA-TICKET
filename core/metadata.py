"""Health y metadata."""

from fastapi import APIRouter

from config import CONFIG
from processor_fechas import ProcesadorFechas

router = APIRouter(tags=["meta"])
v1_router = APIRouter(tags=["meta"])


@router.get("/health")
def health():
    return {"status": "ok"}


@v1_router.get("/config/metadata")
def config_metadata():
    anio, mes = ProcesadorFechas.obtener_periodo_actual()
    return {
        "periodo_actual": {"anio": anio, "mes": mes},
        "anio": anio,
        "mes": mes,
        "meses_abreviados": CONFIG.meses_abreviados,
        "motivos_retroactivo": CONFIG.motivos_retroactivo,
        "motivos_cmp": CONFIG.motivos_cmp,
        "hojas": CONFIG.nombres_hojas,
        "horarios": CONFIG.horarios,
        "estado_region_default": CONFIG.estado_region_default,
        "umbral_extranjero": CONFIG.umbral_extranjero,
        "cantidad_campos_activos": len(CONFIG.campos),
        "cantidad_campos_cmp": len(CONFIG.campos_cmp),
        "cantidad_campos_retroactivo": len(CONFIG.campos_retroactivo),
    }
