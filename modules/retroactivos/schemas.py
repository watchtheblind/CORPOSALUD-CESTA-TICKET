from pydantic import BaseModel, Field


class EntradaRetroactivoSchema(BaseModel):
    cedula: str = Field(..., min_length=1)
    motivo: str = ""
    meses: list[str] = Field(default_factory=list)


class RetroProcessRequest(BaseModel):
    anio: str
    entradas: list[EntradaRetroactivoSchema] = Field(default_factory=list)


class RetroProcessResult(BaseModel):
    procesados: int
    no_encontrados: list[str] = []
