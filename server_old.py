from dotenv import load_dotenv
from pathlib import Path
ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

from fastapi import FastAPI, APIRouter, HTTPException, Depends, Request, status, UploadFile, File
from fastapi.responses import StreamingResponse
from starlette.middleware.cors import CORSMiddleware
from motor.motor_asyncio import AsyncIOMotorClient
import os, re, uuid, logging, io
from pydantic import BaseModel, Field, EmailStr
from typing import List, Optional
from datetime import datetime, timezone, timedelta
import bcrypt
import jwt
import pandas as pd
import yfinance as yf

mongo_url = os.environ['MONGO_URL']
client = AsyncIOMotorClient(mongo_url)
db = client[os.environ['DB_NAME']]

JWT_SECRET = os.environ['JWT_SECRET']
JWT_ALGO = "HS256"
JWT_TTL_HOURS = 24 * 7

app = FastAPI()
api_router = APIRouter(prefix="/api")

MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")
def _validate_month(month: str) -> str:
    if not MONTH_RE.match(month):
        raise HTTPException(status_code=400, detail="Mese non valido. Formato YYYY-MM")
    return month

# ----- Auth helpers -----
def hash_pwd(p: str) -> str:
    return bcrypt.hashpw(p.encode(), bcrypt.gensalt()).decode()

def verify_pwd(p: str, h: str) -> bool:
    try: return bcrypt.checkpw(p.encode(), h.encode())
    except Exception: return False

def create_token(user_id: str, email: str) -> str:
    payload = {"sub": user_id, "email": email,
               "exp": datetime.now(timezone.utc) + timedelta(hours=JWT_TTL_HOURS)}
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGO)

async def get_current_user(request: Request) -> dict:
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Not authenticated")
    token = auth[7:]
    try:
        payload = jwt.decode(token, JWT_SECRET, algorithms=[JWT_ALGO])
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")
    user = await db.users.find_one({"id": payload["sub"]}, {"_id": 0, "password_hash": 0})
    if not user:
        raise HTTPException(status_code=401, detail="User not found")
    return user

def get_previous_month(month: str) -> str:
    date = datetime.strptime(month, "%Y-%m")

    if date.month == 1:
        previous = date.replace(
            year=date.year - 1,
            month=12,
        )
    else:
        previous = date.replace(
            month=date.month - 1,
        )

    return previous.strftime("%Y-%m")

def retrieve_investment_csv(csv_bytes: bytes) -> bytes:
    # Legge il CSV originale
    df = pd.read_csv(io.BytesIO(csv_bytes))

    # Filtra le righe desiderate
    df = df[
        (df["category"] == "TRADING") &
        (df["type"] == "BUY") &
        (df["asset_class"] == "FUND")
    ]

    df["amount"] = (df["shares"] * df["price"]).round()
    print('Retrieved fees', df["fee"])
    df["fee"] = pd.to_numeric(df["fee"], errors="coerce").abs()
    print('Converted fees', df["fee"])

    return  df[["date", "name", "symbol", "shares", "price", "amount", "fee", "transaction_id"]].astype(object).where(pd.notna(df), None).rename(columns={"date": "date", "name": "name", "symbol": "isin", "shares": "shares", "price": "price", "amount": "amount", "fee": "fee", "transaction_id": "transaction_id"}).to_dict(orient="records")

def retrieve_investment_xlsx(xlsx_bytes: bytes) -> bytes:
    # Legge l'XLSX originale
    df = pd.read_excel(io.BytesIO(xlsx_bytes), engine="openpyxl")

    df["Price"] = pd.to_numeric(
        df["Price"]
        .astype(str)
        .str.extract(r"([-+]?\d+(?:[.]\d+)?)")[0]
        .str.replace(",", "", regex=False),
        errors="coerce"
    )
    df["Traded Value"] = pd.to_numeric(
        df["Traded Value"]
        .astype(str)
        .str.replace(",", "", regex=False)
        .str.extract(r"([-+]?\d+(?:[.]\d+)?)")[0],
        errors="coerce"
    ).abs()
    df["Total cost (EUR)"] = pd.to_numeric(df["Total cost (EUR)"], errors="coerce").abs()
    df["Value Date"] = pd.to_datetime(df["Value Date"]).dt.strftime("%Y-%m-%d")
    
    return  df[["Value Date", "Instrument", "Instrument ISIN", "Quantity", "Price", "Traded Value", "Total cost (EUR)", "Trade ID"]].astype(object).where(pd.notna(df), None).rename(columns={"Value Date": "date", "Instrument": "name", "Instrument ISIN": "isin", "Quantity": "shares", "Price": "price", "Traded Value": "amount", "Total cost (EUR)": "fee", "Trade ID": "transaction_id"}).to_dict(orient="records")

async def get_yearly_ytd(uid: str, year: int) -> dict:
    months = [f"{year}-{m:02d}" for m in range(1, 13)]
    salaries = {d["_id"]: float(d["incomes"]) async for d in db.incomes.aggregate([{"$match":{"month":{"$in": months},"user_id": uid}},{"$group":{"_id":"$month","incomes":{"$sum":"$amount"}}}])}
    fixed_docs = {f["_id"]: f["total_amount"] async for f in db.fixed_expenses.aggregate([{"$match": {"month": {"$in": months}, "user_id": uid}}, {"$group": {"_id": "$month", "total_amount": {"$sum": "$amount"}}}])}
    extra_map = {f["_id"]: f["total"] async for f in db.extra_expenses.aggregate([{"$match": {"month": {"$in": months}, "user_id": uid}}, {"$group": {"_id": "$month", "total": {"$sum": "$amount"}}}])}
    # async for d in db.extra_expenses.aggregate([{"$match": {"month": {"$in": months}, "user_id": uid}}, {"$group": {"_id": "$month", "total": {"$sum": "$amount"}}}]):
    #     extra_map[d["_id"]] = float(d["total"])
    inv_map = {d["_id"]: d["total"] async for d in db.investments.aggregate([{"$match": {"month": {"$in": months}, "user_id": uid, "type": {"$nin": ["initial", "extra"]}}}, {"$group": {"_id": "$month", "total": {"$sum": "$amount"}}}])}
    # async for d in db.investments.aggregate([{"$match": {"month": {"$in": months}, "user_id": uid, "type": {"$nin": ["initial", "extra"]}}}, {"$group": {"_id": "$month", "total": {"$sum": "$amount"}}}]):
    #     inv_map[d["_id"]] = float(d["total"])
    series = []; ti=tf=te=tin=ts=tb=0.0; am=0; best=None; worst=None
    for m in months:
        s = salaries.get(m, 0.0); e = extra_map.get(m, 0.0); i_ = inv_map.get(m, 0.0)
        f = fixed_docs.get(m, 0.0)
        bal = s - f - e; saved = bal - i_; act = s>0 or e>0 or i_>0
        if act: am += 1
        series.append({"month": m, "income": s, "fixed": f, "extra": e, "expenses": f+e, "invested": i_, "balance": bal, "saved": saved, "active": act})
        ti+=s; tf+=f; te+=e; tin+=i_; ts+=saved; tb+=bal
        if act:
            if best is None or saved > best["saved"]: best = {"month": m, "saved": saved, "balance": bal}
            if worst is None or saved < worst["saved"]: worst = {"month": m, "saved": saved, "balance": bal}
    return {"year": year, "series": series, "best_month": best, "worst_month": worst,
            "totals": {"income": ti, "fixed": tf, "extra": te, "expenses": tf+te, "invested": tin, "saved": ts, "balance": tb, "active_months": am, "avg_saved": (ts/am) if am else 0.0}}

async def get_alltime_ytd(uid: str, year: int) -> dict:
    salaries = {d["_id"]: float(d["incomes"]) async for d in db.incomes.aggregate([{"$match":{"user_id": uid}},{"$group":{"_id":{"$substr":["$month", 0, 4]},"incomes":{"$sum":"$amount"}}}])}
    fixed_docs = {f["_id"]: f["total_amount"] async for f in db.fixed_expenses.aggregate([{"$match": {"user_id": uid}}, {"$group": {"_id":{"$substr":["$month", 0, 4]}, "total_amount": {"$sum": "$amount"}}}])}
    extra_map = {f["_id"]: f["total"] async for f in db.extra_expenses.aggregate([{"$match": {"user_id": uid}}, {"$group": {"_id":{"$substr":["$month", 0, 4]}, "total": {"$sum": "$amount"}}}])}
    # async for d in db.extra_expenses.aggregate([{"$match": {"month": {"$in": months}, "user_id": uid}}, {"$group": {"_id": "$month", "total": {"$sum": "$amount"}}}]):
    #     extra_map[d["_id"]] = float(d["total"])
    inv_map = {d["_id"]: d["total"] async for d in db.investments.aggregate([{"$match": {"user_id": uid, "type": {"$nin": ["initial", "extra"]}}}, {"$group": {"_id":{"$substr":["$month", 0, 4]}, "total": {"$sum": "$amount"}}}])}
    # async for d in db.investments.aggregate([{"$match": {"month": {"$in": months}, "user_id": uid, "type": {"$nin": ["initial", "extra"]}}}, {"$group": {"_id": "$month", "total": {"$sum": "$amount"}}}]):
    #     inv_map[d["_id"]] = float(d["total"])
    series = []; ti=tf=te=tin=ts=tb=0.0; am=0; best=None; worst=None
    for m in range(2000, year+1):
        s = salaries.get(str(m), 0.0); e = extra_map.get(str(m), 0.0); i_ = inv_map.get(str(m), 0.0)
        f = fixed_docs.get(str(m), 0.0)
        bal = s - f - e; saved = bal - i_; act = s>0 or e>0 or i_>0
        if act: 
            am += 1
            series.append({"month": str(m), "income": s, "fixed": f, "extra": e, "expenses": f+e, "invested": i_, "balance": bal, "saved": saved, "active": act})
            ti+=s; tf+=f; te+=e; tin+=i_; ts+=saved; tb+=bal
            if best is None or saved > best["saved"]: best = {"month": str(m), "saved": saved, "balance": bal}
            if worst is None or saved < worst["saved"]: worst = {"month": str(m), "saved": saved, "balance": bal}
    return {"series": series, "best_month": best, "worst_month": worst,
            "totals": {"income": ti, "fixed": tf, "extra": te, "expenses": tf+te, "invested": tin, "saved": ts, "balance": tb, "active_months": am, "avg_saved": (ts/am) if am else 0.0}}

# ----- Models -----
class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=6, max_length=100)
    name: Optional[str] = None

class LoginIn(BaseModel):
    email: EmailStr
    password: str

class UserOut(BaseModel):
    id: str
    email: str
    name: Optional[str] = None

class AuthOut(BaseModel):
    token: str
    user: UserOut

class IncomesIn(BaseModel):
    amount: float = Field(ge=0); type: str = Field(min_length=1, max_length=120)

class IncomesOut(BaseModel):
    month: str; amount: float; type: str

class FixedExpenseIn(BaseModel):
    name: str = Field(min_length=1, max_length=120); category: str = Field(min_length=1, max_length=60); amount: float = Field(ge=0)

class FixedExpense(BaseModel):
    id: str; name: str; category: str; amount: float; created_at: str

class ExtraExpenseIn(BaseModel):
    name: str = Field(min_length=1, max_length=120); amount: float = Field(ge=0)
    category: str = Field(min_length=1, max_length=60); month: str

class ExtraExpense(BaseModel):
    id: str; name: str; amount: float; category: str; month: str; created_at: str

class InvestmentIn(BaseModel):
    name: str = Field(min_length=1, max_length=80); amount: float = Field(gt=0); month: str; type: str = Field(min_length=1, max_length=20)

class Investment(BaseModel):
    id: str; name: str; amount: float; month: str; type: str; created_at: str

class ETF(BaseModel):
    name: str; isin: str; ticker: str

# ----- Auth routes -----
@api_router.post("/auth/register", response_model=AuthOut)
async def register(payload: RegisterIn):
    email = payload.email.lower().strip()
    if await db.users.find_one({"email": email}):
        raise HTTPException(status_code=400, detail="Email already registered")
    uid = str(uuid.uuid4())
    user = {"id": uid, "email": email, "name": (payload.name or "").strip() or None,
            "password_hash": hash_pwd(payload.password),
            "created_at": datetime.now(timezone.utc).isoformat()}
    await db.users.insert_one(user)
    return {"token": create_token(uid, email),
            "user": {"id": uid, "email": email, "name": user["name"]}}

@api_router.post("/auth/login", response_model=AuthOut)
async def login(payload: LoginIn):
    email = payload.email.lower().strip()
    user = await db.users.find_one({"email": email})
    if not user or not verify_pwd(payload.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Incorrect email or password")
    return {"token": create_token(user["id"], email),
            "user": {"id": user["id"], "email": email, "name": user.get("name")}}

@api_router.get("/auth/me", response_model=UserOut)
async def me(user: dict = Depends(get_current_user)):
    return {"id": user["id"], "email": user["email"], "name": user.get("name")}

# ----- Data routes (all protected, scoped by user_id) -----
@api_router.get("/incomes/{month}", response_model=List[IncomesOut])
async def get_incomes(month: str, user=Depends(get_current_user)):
    _validate_month(month)
    docs = await db.incomes.find({"month": month, "user_id": user["id"]}, {"_id": 0, "user_id": 0}).sort("created_at", 1).to_list(1000)
    return docs

@api_router.post("/incomes/{month}", response_model=IncomesOut)
async def post_incomes(month: str, payload: IncomesIn, user=Depends(get_current_user)):
    _validate_month(month)
    item = {"id": str(uuid.uuid4()), "type": payload.type.strip(), "amount": payload.amount, "user_id": user["id"], "month": month}
    print(f"Adding income: {item}")
    await db.incomes.insert_one(item)
    return {"month": month, "amount": payload.amount, "type": payload.type}

@api_router.put("/incomes/{iid}")
async def put_incomes(iid: str, payload: IncomesIn, user=Depends(get_current_user)):
    await db.incomes.update_one(
        {"id": iid, "user_id": user["id"]},
        {"$set": {"amount": payload.amount, "type": payload.type}})
    return {"ok": True}

@api_router.delete("/incomes/{iid}")
async def delete_incomes(iid: str, user=Depends(get_current_user)):
    r = await db.incomes.delete_one({"id": iid, "user_id": user["id"]})
    if r.deleted_count == 0: raise HTTPException(404, "Not found")
    return {"ok": True}

@api_router.get("/fixed-expenses/{month}", response_model=List[FixedExpense])
async def list_fixed(month: str, user=Depends(get_current_user)):
    _validate_month(month)
    docs = await db.fixed_expenses.find({"month": month, "user_id": user["id"]}, {"_id": 0, "user_id": 0}).sort("created_at", 1).to_list(1000)
    return docs

@api_router.post("/fixed-expenses/{month}", response_model=FixedExpense)
async def add_fixed(month: str, payload: FixedExpenseIn, user=Depends(get_current_user)):
    _validate_month(month)
    item = {"id": str(uuid.uuid4()), "name": payload.name.strip(), "category": payload.category.strip(), "amount": payload.amount,
            "created_at": datetime.now(timezone.utc).isoformat(), "user_id": user["id"], "month": month}
    await db.fixed_expenses.insert_one(item)
    item.pop("user_id"); item.pop("_id", None)
    return item

@api_router.delete("/fixed-expenses/{iid}")
async def del_fixed(iid: str, user=Depends(get_current_user)):
    r = await db.fixed_expenses.delete_one({"id": iid, "user_id": user["id"]})
    if r.deleted_count == 0: raise HTTPException(404, "Not found")
    return {"ok": True}

@api_router.put("/fixed-expenses/{iid}")
async def put_fixed(iid: str, payload: FixedExpenseIn, user=Depends(get_current_user)):
    await db.fixed_expenses.update_one(
        {"id": iid, "user_id": user["id"]},
        {"$set": {"amount": payload.amount, "name": payload.name, "category": payload.category}})
    return {"ok": True}

@api_router.post("/fixed-expenses/copy/{month}")
async def copy_fixed(month: str, user=Depends(get_current_user)):
    _validate_month(month)
    previous_month = get_previous_month(month)
    existing = await db.fixed_expenses.count_documents({
        "user_id": user["id"],
        "month": month,
    })
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="FIXED_EXPENSES_ALREADY_EXIST",
        )
    previous_expenses = await db.fixed_expenses.find({"month": previous_month, "user_id": user["id"]}, {"_id": 0}).to_list(length=None)
    if not previous_expenses:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="NO_FIXED_EXPENSES_TO_COPY",
        )
    now = datetime.now(timezone.utc).isoformat()
    new_expenses = []
    for expense in previous_expenses:
        expense["id"] = str(uuid.uuid4())
        expense["created_at"] = now
        expense["month"] = month
        new_expenses.append(expense)

    await db.fixed_expenses.insert_many(new_expenses)
    return {"ok": True}

@api_router.delete("/fixed-expenses/all/{month}")
async def del_all_fixed(month: str, user=Depends(get_current_user)):
    r = await db.fixed_expenses.delete_many({"month": month, "user_id": user["id"]})
    if r.deleted_count == 0: raise HTTPException(404, "Not found")
    return {"ok": True}

@api_router.get("/extra-expenses", response_model=List[ExtraExpense])
async def list_extra(month: str, user=Depends(get_current_user)):
    _validate_month(month)
    docs = await db.extra_expenses.find({"month": month, "user_id": user["id"]}, {"_id": 0, "user_id": 0}).sort("created_at", -1).to_list(1000)
    return docs

@api_router.post("/extra-expenses", response_model=ExtraExpense)
async def add_extra(payload: ExtraExpenseIn, user=Depends(get_current_user)):
    _validate_month(payload.month)
    item = {"id": str(uuid.uuid4()), "name": payload.name.strip(), "amount": payload.amount,
            "category": payload.category.strip(), "month": payload.month,
            "created_at": datetime.now(timezone.utc).isoformat(), "user_id": user["id"]}
    await db.extra_expenses.insert_one(item)
    item.pop("user_id"); item.pop("_id", None)
    return item

@api_router.put("/extra-expenses/{iid}")
async def put_extra(iid: str, payload: ExtraExpenseIn, user=Depends(get_current_user)):
    await db.extra_expenses.update_one(
        {"id": iid, "user_id": user["id"]},
        {"$set": {"amount": payload.amount, "name": payload.name, "category": payload.category.strip()}})
    return {"ok": True}

@api_router.delete("/extra-expenses/{iid}")
async def del_extra(iid: str, user=Depends(get_current_user)):
    r = await db.extra_expenses.delete_one({"id": iid, "user_id": user["id"]})
    if r.deleted_count == 0: raise HTTPException(404, "Not found")
    return {"ok": True}

@api_router.get("/investments", response_model=List[Investment])
async def list_inv(month: str, user=Depends(get_current_user)):
    _validate_month(month)
    docs = await db.investments.find({"month": month, "user_id": user["id"]}, {"_id": 0, "user_id": 0}).sort("created_at", -1).to_list(1000)
    return docs

@api_router.post("/investments", response_model=Investment)
async def add_inv(payload: InvestmentIn, user=Depends(get_current_user)):
    _validate_month(payload.month)
    item = {"id": str(uuid.uuid4()), "name": payload.name.strip(), "amount": payload.amount,
            "month": payload.month, "type": payload.type.strip(), "created_at": datetime.now(timezone.utc).isoformat(),
            "user_id": user["id"]}
    await db.investments.insert_one(item)
    item.pop("user_id"); item.pop("_id", None)
    return item

@api_router.put("/investments/{iid}")
async def update_inv(iid: str, payload: InvestmentIn, user=Depends(get_current_user)):
    _validate_month(payload.month)
    r = await db.investments.update_one(
        {"id": iid, "user_id": user["id"]},
        {"$set": {"name": payload.name.strip(), "amount": payload.amount, "type": payload.type.strip()}}
    )
    if r.matched_count == 0: raise HTTPException(404, "Non trovato")
    return {"ok": True}

@api_router.delete("/investments/{iid}")
async def del_inv(iid: str, user=Depends(get_current_user)):
    r = await db.investments.delete_one({"id": iid, "user_id": user["id"]})
    if r.deleted_count == 0: raise HTTPException(404, "Non trovato")
    return {"ok": True}

@api_router.get("/portfolio/{month}")
async def portfolio(month: str, user=Depends(get_current_user)):
    _validate_month(month)
    items = []; total = 0.0
    async for d in db.investments.aggregate([
        {"$match": {"month": month, "user_id": user["id"], "type": {"$ne": "initial"}}},
        {"$group": {"_id": "$name", "total": {"$sum": "$amount"}}},
        {"$sort": {"total": -1}}]):
        items.append({"name": d["_id"], "total": float(d["total"])}); total += float(d["total"])
    # starting_inv = await db.investments.find({"type": "initial", "user_id": user["id"]}, {"_id": 0, "user_id": 0}).sort("created_at", -1).to_list(1000)
    return {"total": total, "items": items}

@api_router.get("/portfolio")
async def portfolio(user=Depends(get_current_user)):
    items = []; total = 0.0
    async for d in db.investments.aggregate([
        {"$match": {"user_id": user["id"]}},
        {"$group": {"_id": "$name", "total": {"$sum": "$amount"}}},
        {"$sort": {"total": -1}}]):
        items.append({"name": d["_id"], "total": float(d["total"])}); total += float(d["total"])
    return {"total": total, "items": items}

@api_router.get("/investments-list")
async def investments_list(user=Depends(get_current_user)):
    investments = await db.investments.find({"type": {"$ne": "initial"}, "user_id": user["id"]}, {"_id": 0, "user_id": 0}).sort("created_at", -1).to_list(1000)
    starting_inv = await db.investments.find({"type": "initial", "user_id": user["id"]}, {"_id": 0, "user_id": 0}).sort("created_at", -1).to_list(1000)
    return {"investments": investments, "starting_investments": starting_inv}

@api_router.get("/summary/{month}")
async def summary(month: str, user=Depends(get_current_user)):
    _validate_month(month)
    uid = user["id"]
    incomes = await db.incomes.find({"month": month, "user_id": uid}, {"_id": 0}).to_list(1000)
    salary = sum(float(sd["amount"]) for sd in incomes)
    fixed = await db.fixed_expenses.find({"month": month, "user_id": uid}, {"_id": 0, "user_id": 0}).sort("created_at", 1).to_list(1000)
    fixed_total = sum(x["amount"] for x in fixed)
    fixed_cat = {}
    for e in fixed: fixed_cat[e["category"]] = fixed_cat.get(e["category"], 0.0) + e["amount"]
    fixed_by_category = [{"category": k, "total": v} for k, v in sorted(fixed_cat.items(), key=lambda kv: -kv[1])]
    extra = await db.extra_expenses.find({"month": month, "user_id": uid}, {"_id": 0, "user_id": 0}).sort("created_at", -1).to_list(1000)
    extra_total = sum(x["amount"] for x in extra)
    cat = {}
    for e in extra: cat[e["category"]] = cat.get(e["category"], 0.0) + e["amount"]
    by_category = [{"category": k, "total": v} for k, v in sorted(cat.items(), key=lambda kv: -kv[1])]
    inv = await db.investments.find({"month": month, "user_id": uid, "type": {"$ne": "initial"}}, {"_id": 0, "user_id": 0}).sort("created_at", -1).to_list(1000)
    inv_total = sum(x["amount"] for x in inv if x.get("type") != "extra")
    balance = salary - fixed_total - extra_total - inv_total
    return {"month": month, "incomes": incomes, "fixed_total": fixed_total, "extra_total": extra_total,
            "balance": balance, "fixed_expenses": fixed, "extra_expenses": extra, "by_category": by_category,
            "fixed_by_category": fixed_by_category, "investments_month": inv, "investments_month_total": inv_total,
            "suggested_investable": max(0.0, balance * 0.5)}

@api_router.get("/available-categories")
async def available_categories(user=Depends(get_current_user)):
    uid = user["id"]
    extra_categories = await db.extra_expenses.distinct("category", {"user_id": uid})
    fixed_categories = await db.fixed_expenses.distinct("category", {"user_id": uid})
    investments_names = await db.investments.distinct("name", {"user_id": uid})
    return {"extra_categories": extra_categories, "fixed_categories": fixed_categories, "investments_names": investments_names}

@api_router.get("/ytd/{type}/{year}")
async def ytd(type: str, year: int, user=Depends(get_current_user)):
    uid = user["id"]
    if year < 2000 or year > 2100: raise HTTPException(400, "Anno non valido")
    if type not in ["yearly", "alltime"]: raise HTTPException(400, "Tipo non valido")
    if type == "alltime":
        return await get_alltime_ytd(uid, year)
    if type == "yearly":
        return await get_yearly_ytd(uid, year)

@api_router.get("/etf-list", response_model=List[ETF])
async def etf_list():
    etfs = await db.etf_list.find({}, {"_id": 0}).to_list(4000)
    return etfs

@api_router.post("/retrieve-investment/{source}")
async def retrieve_investment(source: str, file: UploadFile = File(...)):
    file_bytes = await file.read()
    try:
        if source == "trade-republic":
            investments_list = retrieve_investment_csv(file_bytes)
        elif source == "saxo":
            investments_list = retrieve_investment_xlsx(file_bytes)
        else:
            raise HTTPException(status_code=400, detail="Unsupported source")
        
        return {"investments": investments_list}
    except Exception as e:
        print(f"Error retrieving investment from source {source}: {e}")
        raise HTTPException(status_code=400, detail=str(e))

@api_router.get("/ticker/{ticker}")
async def ticker(ticker: str):
    instrument = yf.Ticker(ticker)
    return instrument.fast_info

app.include_router(api_router)
app.add_middleware(CORSMiddleware, allow_credentials=True,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_methods=["*"], allow_headers=["*"])

@app.on_event("startup")
async def startup():
    await db.users.create_index("email", unique=True)

@app.on_event("shutdown")
async def shutdown(): client.close()

logging.basicConfig(level=logging.INFO)
