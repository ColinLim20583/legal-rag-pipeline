"""
Auth layer: JWT-based, with a small in-memory mock user directory for
Phase 1. In a real firm deployment this would integrate with the firm's
existing identity provider (Azure AD / Okta) -- the surface this module
exposes (`get_current_user`) is the seam where that swap happens, so
route handlers never need to change.
"""
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer

from app.core.config import get_settings
from app.core.models import User, UserRole, ConfidentialityLevel

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

# Mock user directory for Phase 1 demo purposes. Passwords are NOT stored
# here / there is no real password check in this scaffold -- wire this to
# a real IdP before any non-demo use. See README "Security notes".
_MOCK_USERS: dict[str, User] = {
    "partner_jane": User(
        user_id="partner_jane",
        name="Jane Tan",
        role=UserRole.PARTNER,
        authorized_matter_ids=["matter_001", "matter_002", "matter_003"],
        max_confidentiality=ConfidentialityLevel.PRIVILEGED,
    ),
    "associate_raj": User(
        user_id="associate_raj",
        name="Raj Kumar",
        role=UserRole.ASSOCIATE,
        authorized_matter_ids=["matter_001"],
        max_confidentiality=ConfidentialityLevel.CONFIDENTIAL,
    ),
    "paralegal_amy": User(
        user_id="paralegal_amy",
        name="Amy Lim",
        role=UserRole.PARALEGAL,
        authorized_matter_ids=["matter_001"],
        max_confidentiality=ConfidentialityLevel.INTERNAL,
    ),
}


def create_access_token(user_id: str) -> str:
    settings = get_settings()
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)
    payload = {"sub": user_id, "exp": expire}
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def authenticate(user_id: str) -> User | None:
    """Phase 1 stub: looks up the mock directory by user_id only, no
    password check. Replace with real credential verification against
    the firm's IdP before production use."""
    return _MOCK_USERS.get(user_id)


def get_current_user(token: str = Depends(oauth2_scheme)) -> User:
    settings = get_settings()
    try:
        payload = jwt.decode(token, settings.jwt_secret_key, algorithms=[settings.jwt_algorithm])
        user_id = payload.get("sub")
    except jwt.PyJWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )

    user = _MOCK_USERS.get(user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unknown user")
    return user
