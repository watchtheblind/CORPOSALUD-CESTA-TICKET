from pydantic import BaseModel, Field


class ActivosProcessRequest(BaseModel):
    monto: float = Field(..., ge=0)
    fecha_corte: str | None = None


class ActivosProcessResult(BaseModel):
    procesados: int
    reporte_path: str | None = None
