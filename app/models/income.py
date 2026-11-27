from pydantic import BaseModel, Field

class IncomesIn(BaseModel):
    amount: float = Field(ge=0); type: str = Field(min_length=1, max_length=120)

class IncomesOut(BaseModel):
    month: str; amount: float; type: str