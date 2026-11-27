import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from typing import List

from app.core.database import db
from app.dependencies.auth import get_current_user
from app.models.expense import (
    FixedExpenseIn,
    FixedExpense,
    ExtraExpenseIn,
    ExtraExpense
)
from app.utils.common import validate_month, get_previous_month


router = APIRouter()

@router.get("/fixed-expenses/{month}", response_model=List[FixedExpense])
async def list_fixed(month: str, user=Depends(get_current_user)):
    validate_month(month)
    docs = await db.fixed_expenses.find({"month": month, "user_id": user["id"]}, {"_id": 0, "user_id": 0}).sort("created_at", 1).to_list(1000)
    return docs

@router.post("/fixed-expenses/{month}", response_model=FixedExpense)
async def add_fixed(month: str, payload: FixedExpenseIn, user=Depends(get_current_user)):
    validate_month(month)
    item = {"id": str(uuid.uuid4()), "name": payload.name.strip(), "category": payload.category.strip(), "amount": payload.amount,
            "created_at": datetime.now(timezone.utc).isoformat(), "user_id": user["id"], "month": month}
    await db.fixed_expenses.insert_one(item)
    item.pop("user_id"); item.pop("_id", None)
    return item

@router.delete("/fixed-expenses/{iid}")
async def del_fixed(iid: str, user=Depends(get_current_user)):
    r = await db.fixed_expenses.delete_one({"id": iid, "user_id": user["id"]})
    if r.deleted_count == 0: raise HTTPException(404, "Not found")
    return {"ok": True}

@router.put("/fixed-expenses/{iid}")
async def put_fixed(iid: str, payload: FixedExpenseIn, user=Depends(get_current_user)):
    await db.fixed_expenses.update_one(
        {"id": iid, "user_id": user["id"]},
        {"$set": {"amount": payload.amount, "name": payload.name, "category": payload.category}})
    return {"ok": True}

@router.post("/fixed-expenses/copy/{month}")
async def copy_fixed(month: str, user=Depends(get_current_user)):
    validate_month(month)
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

@router.delete("/fixed-expenses/all/{month}")
async def del_all_fixed(month: str, user=Depends(get_current_user)):
    r = await db.fixed_expenses.delete_many({"month": month, "user_id": user["id"]})
    if r.deleted_count == 0: raise HTTPException(404, "Not found")
    return {"ok": True}

@router.get("/extra-expenses", response_model=List[ExtraExpense])
async def list_extra(month: str, user=Depends(get_current_user)):
    validate_month(month)
    docs = await db.extra_expenses.find({"month": month, "user_id": user["id"]}, {"_id": 0, "user_id": 0}).sort("created_at", -1).to_list(1000)
    return docs

@router.post("/extra-expenses", response_model=ExtraExpense)
async def add_extra(payload: ExtraExpenseIn, user=Depends(get_current_user)):
    validate_month(payload.month)
    item = {"id": str(uuid.uuid4()), "name": payload.name.strip(), "amount": payload.amount,
            "category": payload.category.strip(), "month": payload.month,
            "created_at": datetime.now(timezone.utc).isoformat(), "user_id": user["id"]}
    await db.extra_expenses.insert_one(item)
    item.pop("user_id"); item.pop("_id", None)
    return item

@router.put("/extra-expenses/{iid}")
async def put_extra(iid: str, payload: ExtraExpenseIn, user=Depends(get_current_user)):
    validate_month(payload.month)
    await db.extra_expenses.update_one(
        {"id": iid, "user_id": user["id"]},
        {"$set": {"amount": payload.amount, "name": payload.name, "category": payload.category.strip()}})
    return {"ok": True}

@router.delete("/extra-expenses/{iid}")
async def del_extra(iid: str, user=Depends(get_current_user)):
    r = await db.extra_expenses.delete_one({"id": iid, "user_id": user["id"]})
    if r.deleted_count == 0: raise HTTPException(404, "Not found")
    return {"ok": True}