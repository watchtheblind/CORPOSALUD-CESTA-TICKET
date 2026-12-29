"""Router montos v1."""

from fastapi import APIRouter

from config import CONFIG
from montos import GestorMontos
from modules.montos.schemas import MontoUpsert, MontosResponse

router = APIRouter(prefix="/montos", tags=["montos"])


def _gestor() -> GestorMontos:
    return GestorMontos(CONFIG.ruta_montos_retroactivos)


@router.get("", response_model=MontosResponse)
def get_montos():
    g = _gestor()
    try:
        return {"datos": g.get_datos}
    finally:
        g.close()


@router.put("", response_model=MontosResponse)
def put_monto(payload: MontoUpsert):
    g = _gestor()
    try:
        g.registrar_monto(payload.anio, payload.mes, payload.monto)
        return {"datos": g.get_datos}
    finally:
        g.close()
