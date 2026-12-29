from pydantic import BaseModel, Field


class EntradaCMPCustomSchema(BaseModel):
    cedula: str = Field(..., min_length=1)
    dependencia: str = ""
    observaciones: str = ""


class CmpCustomProcessRequest(BaseModel):
    entradas: list[EntradaCMPCustomSchema] = Field(default_factory=list)


class CmpCustomProcessResult(BaseModel):
    procesados: int
    no_encontrados: list[dict] = []
    log_path: str | None = None
