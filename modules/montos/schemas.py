from pydantic import BaseModel, Field


class MontoUpsert(BaseModel):
    anio: str = Field(..., min_length=4, max_length=4)
    mes: str = Field(..., min_length=1, max_length=2)
    monto: float = Field(..., ge=0)


class MontosResponse(BaseModel):
    datos: dict[str, dict[str, float]]
