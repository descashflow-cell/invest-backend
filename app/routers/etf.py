import asyncio

import justetf_scraping as jes
from fastapi import APIRouter, Depends, Header, HTTPException
from typing import Annotated
from fastapi.responses import StreamingResponse

from app.core.database import db
import secrets
from app.core.config import JOB_SECRET
from app.utils.investment import chart_listener, update_etf_price
from app.dependencies.auth import get_current_user

router = APIRouter()


@router.put("/etf/price/update")
async def etf_price_update(
    x_job_secret: Annotated[str | None, Header(convert_underscores=False)] = None,
):
    if not x_job_secret or not secrets.compare_digest(x_job_secret, JOB_SECRET):
        raise HTTPException(status_code=403, detail="Forbidden")
    isin_list = await db.investments.distinct("isin")
    quotes = await asyncio.gather(*(update_etf_price(isin) for isin in isin_list))
    quotes = dict(zip(isin_list, quotes))
    return {"status": "success", "quotes": quotes}


@router.get("/etf/chart/{isin}")
async def etf_chart(isin: str, user=Depends(get_current_user)):
    # Implement the logic to fetch and return the ETF chart for the given ISIN
    # This is a placeholder response
    return await chart_listener(isin)


@router.get("/available-etfs")
async def available_etfs(user=Depends(get_current_user)):
    pipeline = [
        {"$match": {"user_id": user["id"]}},
        {"$group": {"_id": "$isin", "name": {"$first": "$name"}}},
        {"$project": {"_id": 0, "isin": "$_id", "name": 1}},
        {"$sort": {"isin": 1}},
    ]

    result = await db.investments.aggregate(pipeline).to_list(length=None)
    return result
