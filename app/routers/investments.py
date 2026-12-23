import asyncio
import uuid
from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, HTTPException

from app.core.database import db
from app.dependencies.auth import get_current_user
from app.models.investment import Investment, InvestmentIn, InvestmentNewIn, UpdateInvestmentIn
from app.utils.common import validate_month
from app.utils.investment import update_etf_price

router = APIRouter()

@router.get("/investments", response_model=List[Investment])
async def list_inv(month: str, user=Depends(get_current_user)):
    validate_month(month)
    docs = await db.investments.find({"month": month, "user_id": user["id"]}, {"_id": 0, "user_id": 0}).sort("created_at", -1).to_list(1000)
    return docs

@router.post("/investments", response_model=Investment)
async def add_inv(payload: InvestmentIn, user=Depends(get_current_user)):
    item = {"id": str(uuid.uuid4()), "month": payload.date[:7], "date": payload.date, "asset_id": payload.asset_id.strip(), "isin": payload.isin.strip(), "name": payload.name.strip(), "shares": payload.shares,
            "price": payload.price, "fee": payload.fee, "amount": payload.amount, "portfolio_type": payload.portfolio_type.strip(), "transaction_id": payload.transaction_id.strip(), "type": payload.type.strip(),
            "created_at": datetime.now(timezone.utc).isoformat(), "user_id": user["id"]}
    await db.investments.insert_one(item)
    item.pop("user_id"); item.pop("_id", None)
    return item

@router.put("/investments/{iid}")
async def update_inv(iid: str, payload: UpdateInvestmentIn, user=Depends(get_current_user)):
    r = await db.investments.update_one(
        {"id": iid, "user_id": user["id"]},
        {"$set": {"month": payload.date[:7], "date": payload.date, "amount": payload.amount, "type": payload.type.strip(), "fee": payload.fee, "price": payload.price, "shares": payload.shares}}
    )
    if r.matched_count == 0: raise HTTPException(404, "Non trovato")
    return {"ok": True}

@router.delete("/investments/{iid}")
async def del_inv(iid: str, user=Depends(get_current_user)):
    r = await db.investments.delete_one({"id": iid, "user_id": user["id"]})
    if r.deleted_count == 0: raise HTTPException(404, "Non trovato")
    return {"ok": True}

@router.get("/investments-list")
async def investments_list(user=Depends(get_current_user)):
    investments = await db.investments.find({"type": {"$ne": "initial"}, "user_id": user["id"]}, {"_id": 0, "user_id": 0}).sort("created_at", -1).to_list(1000)
    starting_inv = await db.investments.find({"type": "initial", "user_id": user["id"]}, {"_id": 0, "user_id": 0}).sort("created_at", -1).to_list(1000)
    return {"investments": investments, "starting_investments": starting_inv}

@router.get("/investments-new-list")
async def investments_new_list(user=Depends(get_current_user)):
    investments = await db.investments_new.find({"user_id": user["id"]}, {"_id": 0, "user_id": 0}).sort("created_at", -1).to_list(1000)
        
    return {"investments": investments}

@router.post("/investments-new", response_model=InvestmentNewIn)
async def add_inv_new(payload: InvestmentNewIn, user=Depends(get_current_user)):
    item = {"id": str(uuid.uuid4()), "month": payload.date[:7], "date": payload.date, "asset_id": payload.asset_id.strip(), "isin": payload.isin.strip(), "name": payload.name.strip(), "shares": payload.shares,
            "price": payload.price, "fee": payload.fee, "amount": payload.amount, "portfolio_type": payload.portfolio_type.strip(), "transaction_id": payload.transaction_id.strip(), "type": payload.type.strip(),
            "created_at": datetime.now(timezone.utc).isoformat(), "user_id": user["id"]}
    await db.investments.insert_one(item)
    item.pop("user_id"); item.pop("_id", None)
    return item


@router.post("/investments-multiple", response_model=list[InvestmentNewIn])
async def add_inv_multiple(payload: list[InvestmentNewIn], user=Depends(get_current_user)):
    items = []
    for p in payload:
        item = {"id": str(uuid.uuid4()), "month": p.date[:7], "date": p.date, "asset_id": p.asset_id.strip(), "isin": p.isin.strip(), "name": p.name.strip(), "shares": p.shares,
                "price": p.price, "fee": p.fee, "amount": p.amount, "portfolio_type": p.portfolio_type.strip(), "transaction_id": p.transaction_id.strip(), "type": p.type.strip(),
                "created_at": datetime.now(timezone.utc).isoformat(), "user_id": user["id"]}
        items.append(item)
    await db.investments.insert_many(items)
    isin_list = await db.investments.distinct("isin")
    await asyncio.gather(*(update_etf_price(isin) for isin in isin_list))
    for item in items:
        item.pop("user_id"); item.pop("_id", None)
    return items