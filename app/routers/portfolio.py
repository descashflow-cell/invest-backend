import asyncio
import json

import justetf_scraping as jes
import yfinance as yf
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from app.core.database import db
from app.dependencies.auth import get_current_user
from app.models.investment import PriceStreamRequest
from app.utils.common import validate_month
from app.utils.investment import quote_listener, retrieve_etf_price

router = APIRouter()


@router.get("/portfolio/{month}")
async def monthly_portfolio(month: str, user=Depends(get_current_user)):
    validate_month(month)
    items = []
    total = 0.0
    async for d in db.investments.aggregate(
        [
            {
                "$match": {
                    "month": month,
                    "user_id": user["id"],
                    "type": {"$ne": "initial"},
                }
            },
            {"$group": {"_id": "$name", "total": {"$sum": "$amount"}}},
            {"$sort": {"total": -1}},
        ]
    ):
        items.append({"name": d["_id"], "total": float(d["total"])})
        total += float(d["total"])
    # starting_inv = await db.investments.find({"type": "initial", "user_id": user["id"]}, {"_id": 0, "user_id": 0}).sort("created_at", -1).to_list(1000)
    return {"total": total, "items": items}


# @router.get("/portfolio")
# async def portfolio(user=Depends(get_current_user)):
#     items = []
#     total = 0.0
#     async for d in db.investments.aggregate(
#         [
#             {"$match": {"user_id": user["id"]}},
#             {"$group": {"_id": "$name", "total": {"$sum": "$amount"}}},
#             {"$sort": {"total": -1}},
#         ]
#     ):
#         items.append({"name": d["_id"], "total": float(d["total"])})
#         total += float(d["total"])
#     return {"total": total, "items": items}


@router.get("/portfolio")
async def portfolio(user=Depends(get_current_user)):
    categories = []
    total = 0.0
    total_evaluated = 0.0
    fees = 0.0
    price_map = {}
    docs = (
        await db.investments.find({"user_id": user["id"]}, {"_id": 0, "user_id": 0})
        .sort("date", -1)
        .to_list(1000)
    )
    isins = set({d["isin"] for d in docs})
    prices = await asyncio.gather(*(retrieve_etf_price(isin) for isin in isins))
    price_map = dict(zip(isins, prices))
    for d in docs:
        isin = d["isin"]
        asset_id = d["asset_id"]
        # if price_map.get(isin) is None:
        #     price_map[isin] = await retrieve_etf_price(isin)
        current_price = float(price_map.get(isin) or 0)
        shares = float(d["shares"] or 0)
        invested_price = float(d["amount"])
        evaluated_price = float(d["amount"]) if d["name"] == "Liquidity" else round(shares * current_price, 2)
        fee = float(d.get("fee") or 0)
        portfolio_type = d["portfolio_type"]
        inv = {
            "name": d["name"],
            "isin": d["isin"],
            "asset_id": asset_id,
            "date": d["date"],
            "total": round(invested_price, 2),
            "shares": shares,
            "fee": fee,
            "evaluated_price": evaluated_price,
            "portfolio_type": portfolio_type,
            "transaction_id": d["transaction_id"],
            "id": d["id"],
            "type": d["type"],
            "price": d["price"],
        }
        cat = next((c for c in categories if c["type"] == portfolio_type), None)
        if not cat:
            cat = {
                "type": portfolio_type,
                "invested": 0.0,
                "evaluated": 0.0,
                "fees": 0.0,
                "assets": [],
            }
            categories.append(cat)
        cat_invested = cat["invested"] + round(invested_price, 2)
        cat["invested"] = round(cat_invested, 2)
        cat_evaluated = cat["evaluated"] + round(evaluated_price, 2)
        cat["evaluated"] = round(cat_evaluated, 2)
        cat_profit_perc = (
            ((cat_evaluated - cat_invested) / cat_invested * 100)
            if cat_invested > 0
            else 0
        )
        cat["profit_perc"] = round(cat_profit_perc, 2)
        cat["fees"] += round(fee, 2)
        asset = next((a for a in cat["assets"] if a["asset_id"] == asset_id), None)
        if not asset:
            asset = {
                "isin": isin,
                "asset_id": asset_id,
                "name": d["name"],
                "invested": 0.0,
                "evaluated": 0.0,
                "fees": 0.0,
                "total_shares": 0.0,
                "current_price": current_price,
                "items": [],
            }
            cat["assets"].append(asset)
        total += invested_price
        total_evaluated += evaluated_price
        fees += fee
        asset_invested = asset["invested"] + round(invested_price, 2)
        asset["invested"] = round(asset_invested, 2)
        asset_evaluated = asset["evaluated"] + round(evaluated_price, 2)
        asset["evaluated"] = round(asset_evaluated, 2)
        asset_fees = asset["fees"] + round(fee, 2)
        asset["fees"] = round(asset_fees, 2)
        asset["total_shares"] += shares
        asset_profit_perc = (
            ((asset_evaluated - (asset_invested + asset_fees)) / (asset_invested + asset_fees) * 100)
            if (asset_invested + asset_fees) > 0
            else 0
        )
        asset["profit_perc"] = round(asset_profit_perc, 2)
        asset["items"].append(inv)
    total_profit_perc = ((total_evaluated - (total + fees)) / (total + fees) * 100) if (total + fees) > 0 else 0
    return {
        "total": {
            "invested": round(total, 2),
            "evaluated": round(total_evaluated, 2),
            "profit_perc": round(total_profit_perc, 2),
            "fees": round(fees, 2),
        },
        "categories": categories,
    }


@router.post("/portfolio-new/prices/stream")
async def portfolioNewPricesStream(
    request: PriceStreamRequest, user=Depends(get_current_user)
):
    async def event_generator():
        queue = asyncio.Queue()
        tasks = [
            asyncio.create_task(quote_listener(isin, queue))
            for isin in set(request.isins)
        ]

        try:
            while True:
                quote = await queue.get()
                print(quote, flush=True)
                yield (f"event: price\ndata: {json.dumps(quote)}\n\n")

        finally:
            for task in tasks:
                task.cancel()

            await asyncio.gather(*tasks, return_exceptions=True)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.get("/ticker/find/{isin}")
async def tickerFind(isin: str):
    search = yf.Search(isin.strip().upper())
    print(json.dumps(search.response, indent=4, ensure_ascii=False))
    overview = jes.get_etf_overview(isin.strip().upper())

    return {"search": search.response, "overview": overview}


@router.get("/ticker/info/{isin}")
async def tickerInfo(isin: str):
    instrument = yf.Ticker(isin.strip().upper())
    print(isin, instrument.ticker)
    return {
        "fast_info": instrument.fast_info,
        "info": instrument.info,
        "isin": instrument.isin,
    }


@router.get("/ticker/findinfo/{isin}")
async def tickerFindInfo(isin: str):
    overview = jes.get_etf_overview(isin.strip().upper())
    xetra = next(
        (l for l in overview["listings"] if l["exchange_code"] == "XETR"), None
    )
    ticker = None
    if xetra:
        ticker = xetra["reuters"] or f"{xetra['ticker']}.DE"

    quote = jes.load_live_quote(isin.strip().upper())

    instrument = yf.Ticker(ticker if ticker else isin.strip().upper())
    return {
        "quote": quote,
        "fast_info": instrument.fast_info,
        "info": instrument.info,
        "isin": instrument.isin,
        "xetra": xetra,
    }
