from typing import Any, Optional

from pydantic import BaseModel, Field

from modules.cmp_custom.schemas import EntradaCMPCustomSchema
from modules.retroactivos.schemas import EntradaRetroactivoSchema


class PipelineOptions(BaseModel):
    activos: bool = True
    cmp: bool = False
    cmp_custom: bool = False
    retroactivos: bool = False


class PipelinePayload(BaseModel):
    options: PipelineOptions = Field(default_factory=PipelineOptions)
    monto: Optional[float] = Field(default=None, ge=0)
    monto_mes_actual: Optional[float] = Field(default=None, ge=0)
    fecha_corte: Optional[str] = None
    anio: Optional[str] = None
    entradas_cmp_custom: list[EntradaCMPCustomSchema] = Field(default_factory=list)
    entradas_retroactivos: list[EntradaRetroactivoSchema] = Field(default_factory=list)


class ProcessSummaryResponse(BaseModel):
    job_id: str
    status: str
    artifact_name: str
    download_url: str
    counts: dict[str, Any]
    warnings: list[str] = []
