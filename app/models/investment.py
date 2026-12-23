from pydantic import BaseModel, Field


class InvestmentIn(BaseModel):
    date: str
    isin: str
    asset_id: str
    name: str = Field(min_length=1, max_length=80)
    shares: float | None = None
    price: float | None = None
    fee: float | None = None
    amount: float
    portfolio_type: str = Field(min_length=1, max_length=20)
    transaction_id: str
    type: str

class UpdateInvestmentIn(BaseModel):
    date: str
    shares: float | None = None
    price: float | None = None
    fee: float | None = None
    amount: float
    transaction_id: str
    type: str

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
    asset_id: str
    name: str = Field(min_length=1, max_length=80)
    shares: float | None = None
    price: float | None = None
    fee: float | None = None
    amount: float
    portfolio_type: str = Field(min_length=1, max_length=20)
    transaction_id: str
    type: str

class PriceStreamRequest(BaseModel):
    isins: list[str]