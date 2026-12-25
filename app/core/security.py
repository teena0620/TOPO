"""Secure password hashing (bcrypt) and JWT helpers for TOPO."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.models.entities import UserAccount

# Ephemeral dev key generated per process if JWT_SECRET_KEY is not set in env.
# In production, ALWAYS set a strong persistent JWT_SECRET_KEY in environment variables.
_EPHEMERAL_DEV_SECRET = secrets.token_urlsafe(48)
_bearer = HTTPBearer(auto_error=False)


def _jwt_secret() -> str:
    settings = get_settings()
    if settings.jwt_secret_key.strip():
        return settings.jwt_secret_key.strip()
    return _EPHEMERAL_DEV_SECRET


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt(rounds=12)).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))
    except ValueError:
        return False


def create_access_token(user_id: int, email: str) -> str:
    settings = get_settings()
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "email": email,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=settings.jwt_expire_hours)).timestamp()),
    }
    return jwt.encode(payload, _jwt_secret(), algorithm="HS256")


def get_optional_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
    db: Session = Depends(get_db),
) -> UserAccount | None:
    if not creds or creds.scheme.lower() != "bearer":
        return None
    try:
        payload = jwt.decode(creds.credentials, _jwt_secret(), algorithms=["HS256"])
        user_id = int(payload.get("sub", ""))
    except (jwt.PyJWTError, ValueError):
        return None
    return db.query(UserAccount).filter_by(id=user_id).first()


def get_current_user(
    user: UserAccount | None = Depends(get_optional_user),
) -> UserAccount:
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required for personal dashboard actions.",
        )
    return user
