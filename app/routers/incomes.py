import uuid

from fastapi import APIRouter, Depends, HTTPException
from typing import List

from app.core.database import db
from app.dependencies.auth import get_current_user
from app.models.income import IncomesIn, IncomesOut
from app.utils.common import validate_month


router = APIRouter()

@router.get("/incomes/{month}", response_model=List[IncomesOut])
async def get_incomes(month: str, user=Depends(get_current_user)):
    validate_month(month)
    docs = await db.incomes.find({"month": month, "user_id": user["id"]}, {"_id": 0, "user_id": 0}).sort("created_at", 1).to_list(1000)
    return docs

@router.post("/incomes/{month}", response_model=IncomesOut)
async def post_incomes(month: str, payload: IncomesIn, user=Depends(get_current_user)):
    validate_month(month)
    item = {"id": str(uuid.uuid4()), "type": payload.type.strip(), "amount": payload.amount, "user_id": user["id"], "month": month}
    print(f"Adding income: {item}")
    await db.incomes.insert_one(item)
    return {"month": month, "amount": payload.amount, "type": payload.type}

@router.put("/incomes/{iid}")
async def put_incomes(iid: str, payload: IncomesIn, user=Depends(get_current_user)):
    await db.incomes.update_one(
        {"id": iid, "user_id": user["id"]},
        {"$set": {"amount": payload.amount, "type": payload.type}})
    return {"ok": True}

@router.delete("/incomes/{iid}")
async def delete_incomes(iid: str, user=Depends(get_current_user)):
    r = await db.incomes.delete_one({"id": iid, "user_id": user["id"]})
    if r.deleted_count == 0: raise HTTPException(404, "Not found")
    return {"ok": True}