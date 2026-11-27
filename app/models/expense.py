from pydantic import BaseModel, Field

class FixedExpenseIn(BaseModel):
    name: str = Field(min_length=1, max_length=120); category: str = Field(min_length=1, max_length=60); amount: float = Field(ge=0)

class FixedExpense(BaseModel):
    id: str; name: str; category: str; amount: float; created_at: str

class ExtraExpenseIn(BaseModel):
    name: str = Field(min_length=1, max_length=120); amount: float = Field(ge=0)
    category: str = Field(min_length=1, max_length=60); month: str

class ExtraExpense(BaseModel):
    id: str; name: str; amount: float; category: str; month: str; created_at: str