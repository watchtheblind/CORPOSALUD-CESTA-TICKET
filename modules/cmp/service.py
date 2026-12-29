"""Servicio CMP (sin UI)."""

from config import CONFIG
from processors_cmp import ProcesadorCMP
from modules.activos.service import _ejecutar_pipeline


def procesar_cmp(reader, wb_plantilla):
    def filtro(fila, rdr):
        return not rdr.cuenta_esta_activa(fila, CONFIG.columna_cuenta_activa)

    ws = wb_plantilla[CONFIG.nombres_hojas['cmp']]
    procesados = _ejecutar_pipeline(reader, ws, CONFIG.campos_cmp, ProcesadorCMP, filtro)
    return {"procesados": procesados}
