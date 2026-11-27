from fastapi import FastAPI, APIRouter
from starlette.middleware.cors import CORSMiddleware
import logging

from app.core.config import CORS_ORIGINS
from app.core.database import client, db

from app.routers import auth, incomes, expenses, investments, portfolio, statistics, imports, etf

app = FastAPI()
api_router = APIRouter(prefix="/api")

api_router.include_router(auth.router)
api_router.include_router(incomes.router)
api_router.include_router(expenses.router)
api_router.include_router(investments.router)
api_router.include_router(portfolio.router)
api_router.include_router(statistics.router)
api_router.include_router(imports.router)
api_router.include_router(etf.router)

app.include_router(api_router)
app.add_middleware(
    CORSMiddleware,
    allow_credentials=True,
    allow_origins=CORS_ORIGINS,
    allow_methods=["*"],
    allow_headers=["*"]
)

@app.on_event("startup")
async def startup():
    await db.users.create_index("email", unique=True)

@app.on_event("shutdown")
async def shutdown(): client.close()

logging.basicConfig(level=logging.INFO)
