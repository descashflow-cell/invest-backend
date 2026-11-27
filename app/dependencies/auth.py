
import jwt

from fastapi import HTTPException, Request

from app.core.config import JWT_SECRET, JWT_ALGO
from app.core.database import db


async def get_current_user(request: Request) -> dict:
    auth = request.headers.get("Authorization", "")

    if not auth.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Not authenticated")

    token = auth[7:]

    try:
        payload = jwt.decode(
            token,
            JWT_SECRET,
            algorithms=[JWT_ALGO]
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")

    user = await db.users.find_one(
        {"id": payload["sub"]},
        {"_id": 0, "password_hash": 0}
    )

    if not user:
        raise HTTPException(status_code=401, detail="User not found")

    return user
