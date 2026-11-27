import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException

from app.core.database import db
from app.core.security import hash_pwd, verify_pwd, create_token
from app.dependencies.auth import get_current_user
from app.models.auth import RegisterIn, LoginIn, UserOut, AuthOut


router = APIRouter()

@router.post("/auth/register", response_model=AuthOut)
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

@router.post("/auth/login", response_model=AuthOut)
async def login(payload: LoginIn):
    email = payload.email.lower().strip()
    user = await db.users.find_one({"email": email})
    if not user or not verify_pwd(payload.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Incorrect email or password")
    return {"token": create_token(user["id"], email),
            "user": {"id": user["id"], "email": email, "name": user.get("name")}}

@router.get("/auth/me", response_model=UserOut)
async def me(user: dict = Depends(get_current_user)):
    return {"id": user["id"], "email": user["email"], "name": user.get("name")}