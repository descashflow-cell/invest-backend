
from datetime import datetime, timezone, timedelta

import bcrypt
import jwt

from app.core.config import JWT_SECRET, JWT_ALGO, JWT_TTL_HOURS


def hash_pwd(p: str) -> str:
    return bcrypt.hashpw(p.encode(), bcrypt.gensalt()).decode()


def verify_pwd(p: str, h: str) -> bool:
    try:
        return bcrypt.checkpw(p.encode(), h.encode())
    except Exception:
        return False


def create_token(user_id: str, email: str) -> str:
    payload = {
        "sub": user_id,
        "email": email,
        "exp": datetime.now(timezone.utc) + timedelta(hours=JWT_TTL_HOURS)
    }

    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGO)
