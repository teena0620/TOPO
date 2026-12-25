"""Secure authentication & privacy-control endpoints (registration is OPTIONAL for search)."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import (
    create_access_token,
    get_current_user,
    hash_password,
    verify_password,
)
from app.models.entities import UserAccount

router = APIRouter(prefix="/auth", tags=["auth_and_privacy"])


class RegisterRequest(BaseModel):
    email: EmailStr
    display_name: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=8, max_length=128)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=128)


class UserProfileOut(BaseModel):
    id: int
    email: str
    display_name: str
    save_search_history: bool
    created_at: datetime


class AuthTokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserProfileOut


class PrivacyUpdateRequest(BaseModel):
    save_search_history: bool


def _profile(user: UserAccount) -> UserProfileOut:
    return UserProfileOut(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        save_search_history=user.save_search_history,
        created_at=user.created_at,
    )


@router.post("/register", response_model=AuthTokenOut, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> AuthTokenOut:
    norm_email = payload.email.lower().strip()
    if db.query(UserAccount).filter_by(email=norm_email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")

    user = UserAccount(
        email=norm_email,
        display_name=payload.display_name.strip(),
        password_hash=hash_password(payload.password),
        save_search_history=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    token = create_access_token(user.id, user.email)
    return AuthTokenOut(access_token=token, user=_profile(user))


@router.post("/login", response_model=AuthTokenOut)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> AuthTokenOut:
    norm_email = payload.email.lower().strip()
    user = db.query(UserAccount).filter_by(email=norm_email).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    token = create_access_token(user.id, user.email)
    return AuthTokenOut(access_token=token, user=_profile(user))


@router.get("/me", response_model=UserProfileOut)
def get_me(current_user: UserAccount = Depends(get_current_user)) -> UserProfileOut:
    return _profile(current_user)


@router.patch("/privacy", response_model=UserProfileOut)
def update_privacy(
    payload: PrivacyUpdateRequest,
    current_user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserProfileOut:
    current_user.save_search_history = payload.save_search_history
    db.commit()
    db.refresh(current_user)
    return _profile(current_user)


@router.delete("/me")
def delete_my_account(
    current_user: UserAccount = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    db.delete(current_user)
    db.commit()
    return {"deleted": True, "message": "Your account and all saved personal data have been permanently deleted."}
