from pydantic import BaseModel, Field


class InvestmentIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    amount: float = Field(gt=0)
    month: str
    type: str = Field(min_length=1, max_length=20)


class Investment(BaseModel):
    id: str
    name: str
    amount: float
    month: str
    type: str
    created_at: str


class ETF(BaseModel):
    name: str
    isin: str
    ticker: str
    exchange: str


class InvestmentNewIn(BaseModel):
    date: str
    isin: str
    name: str = Field(min_length=1, max_length=80)
    shares: float = Field(gt=0)
    price: float = Field(gt=0)
    fee: float | None = None
    amount: float = Field(gt=0)
    portfolio_type: str = Field(min_length=1, max_length=20)
    transaction_id: str = Field(min_length=1, max_length=80)
    type: str

class PriceStreamRequest(BaseModel):
    isins: list[str]