"""Servicio Retroactivos (sin UI)."""

from config import CONFIG
from models import EntradaRetroactivo
from processors_retro import ProcesadorRetroactivo
from modules.activos.service import _ejecutar_pipeline


def procesar_retroactivos(reader, wb_plantilla, entradas: list[EntradaRetroactivo], gestor_montos, anio: str):
    if not entradas:
        return {"procesados": 0, "no_encontrados": []}
    ws = wb_plantilla[CONFIG.nombres_hojas['retroactivos']]
    procesados, no_encontrados = _ejecutar_pipeline(
        reader,
        ws,
        CONFIG.campos_retroactivo,
        ProcesadorRetroactivo,
        None,
        gestor_montos=gestor_montos,
        anio=anio,
        iterable=entradas,
    )
    return {"procesados": procesados, "no_encontrados": list(no_encontrados)}
