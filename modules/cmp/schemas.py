from pydantic import BaseModel


class CmpProcessResult(BaseModel):
    procesados: int
