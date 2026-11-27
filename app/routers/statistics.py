from fastapi import APIRouter, Depends, HTTPException

from app.core.database import db
from app.dependencies.auth import get_current_user
from app.utils.common import validate_month
from app.utils.statistics import get_yearly_ytd, get_alltime_ytd

router = APIRouter()

@router.get("/summary/{month}")
async def summary(month: str, user=Depends(get_current_user)):
    validate_month(month)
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

@router.get("/available-categories")
async def available_categories(user=Depends(get_current_user)):
    uid = user["id"]
    extra_categories = await db.extra_expenses.distinct("category", {"user_id": uid})
    fixed_categories = await db.fixed_expenses.distinct("category", {"user_id": uid})
    investments_names = await db.investments.distinct("name", {"user_id": uid})
    return {"extra_categories": extra_categories, "fixed_categories": fixed_categories, "investments_names": investments_names}

@router.get("/ytd/{type}/{year}")
async def ytd(type: str, year: int, user=Depends(get_current_user)):
    uid = user["id"]
    if year < 2000 or year > 2100: raise HTTPException(400, "Anno non valido")
    if type not in ["yearly", "alltime"]: raise HTTPException(400, "Tipo non valido")
    if type == "alltime":
        return await get_alltime_ytd(uid, year)
    if type == "yearly":
        return await get_yearly_ytd(uid, year)