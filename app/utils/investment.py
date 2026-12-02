import io, asyncio, uuid
from datetime import datetime, timezone, UTC

import pandas as pd
from app.core.database import db

import yfinance as yf
import justetf_scraping as jes

CASH_ISINS = ["IE00B4ND3602"]


def retrieve_investment_csv(csv_bytes: bytes) -> list:
    # Legge il CSV originale
    df = pd.read_csv(io.BytesIO(csv_bytes))

    # Filtra le righe desiderate
    df = df[(df["category"] == "TRADING") & (df["asset_class"] == "FUND") & (df["type"] == "BUY")]

    balances = df.groupby("symbol")["shares"].sum()
    balances[abs(balances) < 1e-8] = 0
    df = df[df["symbol"].map(balances) > 0]

    df["amount"] = (df["shares"] * df["price"]).round()

    df["fee"] = pd.to_numeric(df["fee"], errors="coerce").abs()

    return (
        df[
            [
                "date",
                "name",
                "symbol",
                "type",
                "shares",
                "price",
                "amount",
                "fee",
                "transaction_id",
            ]
        ]
        .astype(object)
        .where(pd.notna(df), None)
        .rename(
            columns={
                "date": "date",
                "name": "name",
                "symbol": "isin",
                "type": "op_type",
                "shares": "shares",
                "price": "price",
                "amount": "amount",
                "fee": "fee",
                "transaction_id": "transaction_id",
            }
        )
        .to_dict(orient="records")
    )


def retrieve_investment_xlsx(xlsx_bytes: bytes) -> list:
    # Legge l'XLSX originale
    df = pd.read_excel(io.BytesIO(xlsx_bytes), engine="openpyxl")

    df["Price"] = pd.to_numeric(
        df["Price"]
        .astype(str)
        .str.extract(r"([-+]?\d+(?:[.]\d+)?)")[0]
        .str.replace(",", "", regex=False),
        errors="coerce",
    )
    df["Traded Value"] = pd.to_numeric(
        df["Traded Value"]
        .astype(str)
        .str.replace(",", "", regex=False)
        .str.extract(r"([-+]?\d+(?:[.]\d+)?)")[0],
        errors="coerce",
    ).abs()
    df["Total cost (EUR)"] = pd.to_numeric(
        df["Total cost (EUR)"], errors="coerce"
    ).abs()
    df["Value Date"] = pd.to_datetime(df["Value Date"]).dt.strftime("%Y-%m-%d")
    df["Trade ID"] = df["Trade ID"].astype(str)

    return (
        df[
            [
                "Value Date",
                "Instrument",
                "Instrument ISIN",
                "Buy/Sell",
                "Quantity",
                "Price",
                "Traded Value",
                "Total cost (EUR)",
                "Trade ID",
            ]
        ]
        .astype(object)
        .where(pd.notna(df), None)
        .rename(
            columns={
                "Value Date": "date",
                "Instrument": "name",
                "Instrument ISIN": "isin",
                "Buy/Sell": "op_type",
                "Quantity": "shares",
                "Price": "price",
                "Traded Value": "amount",
                "Total cost (EUR)": "fee",
                "Trade ID": "transaction_id",
            }
        )
        .to_dict(orient="records")
    )


async def manage_list_and_add(user, investments: list) -> list:
    filtered_investments = []
    for investment in investments:
        transaction_id = investment.get("transaction_id")
        await db.investments.find_one(
            {"transaction_id": transaction_id, "user_id": user["id"]}
        ) or filtered_investments.append(
            {
                "id": str(uuid.uuid4()),
                "month": investment["date"][:7],
                "date": investment["date"],
                "isin": investment["isin"].strip(),
                "name": investment["name"].strip(),
                "shares": investment["shares"],
                "price": investment["price"],
                "fee": investment["fee"],
                "amount": investment["amount"],
                "portfolio_type": "cash" if investment["isin"].strip() in CASH_ISINS else "portfolio",
                "transaction_id": investment["transaction_id"].strip(),
                "type": "monthly",
                "created_at": datetime.now(UTC).isoformat(),
                "user_id": user["id"],
            }
        )

    if len(filtered_investments):
        await db.investments.insert_many(filtered_investments)
        isin_list = await db.investments.distinct("isin")
        await asyncio.gather(*(update_etf_price(isin) for isin in isin_list))
        for item in filtered_investments:
            item.pop("user_id")
            item.pop("_id", None)
    return filtered_investments


async def retrieve_etf_price(isin: str) -> dict:
    try:
        quote = await db.etf_prices.find_one({"isin": isin.strip().upper()})
        return float(quote["price"]) if quote else None
    except Exception as e:
        print(f"Error retrieving ETF price for ISIN {isin}: {e}")
        return None


async def update_etf_price(isin: str) -> dict:
    try:
        quote = jes.load_live_quote(isin.strip().upper())
        await db.etf_prices.update_one(
            {"isin": isin.strip().upper()},
            {"$set": {"price": quote.bid, "timestamp": quote.timestamp}},
            upsert=True,
        )
        return quote
    except Exception as e:
        print(f"Error retrieving ETF price for ISIN {isin}: {e}")
        return None


async def quote_listener(isin: str, queue: asyncio.Queue):
    try:
        # iterate_live_quote è un generatore sincrono:
        # lo eseguiremo in un thread separato.
        iterator = jes.iterate_live_quote(isin)

        while True:
            quote = await asyncio.to_thread(next, iterator, None)

            if quote is None:
                break

            await queue.put(
                {
                    "isin": quote.isin,
                    "timestamp": quote.timestamp.isoformat(),
                    "exchange": quote.exchange,
                    "currency": quote.currency,
                    "ask": quote.ask,
                    "bid": quote.bid,
                    "mid": quote.mid,
                    "last": quote.last,
                }
            )

    except asyncio.CancelledError:
        raise

    except Exception as e:
        await queue.put({"isin": isin, "error": str(e)})
