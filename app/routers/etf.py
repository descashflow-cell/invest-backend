import asyncio

import justetf_scraping as jes
from fastapi import APIRouter, Depends, Header, HTTPException
from typing import Annotated
from fastapi.responses import StreamingResponse

from app.core.database import db
import secrets
from app.core.config import JOB_SECRET
from app.utils.investment import update_etf_price

router = APIRouter()

@router.put("/etf/price/update")
async def etf_price_update(x_job_secret: Annotated[str | None, Header(convert_underscores=False)] = None):
    if not x_job_secret or not secrets.compare_digest(x_job_secret, JOB_SECRET):
        raise HTTPException(
            status_code=403,
            detail="Forbidden"
        )
    isin_list = await db.investments_new.distinct("isin")
    quotes = await asyncio.gather(*(update_etf_price(isin) for isin in isin_list))
    quotes = dict(zip(isin_list, quotes))
    return {"status": "success", "quotes": quotes}