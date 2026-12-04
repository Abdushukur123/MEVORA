import os
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer, OAuth2PasswordBearer
from jose import JWTError, jwt
from sqlalchemy.orm import Session

from .database import get_db
from .models import Customer, Seller

load_dotenv()

ALGORITHM = "HS256"
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/login")
seller_oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/seller/login")
customer_oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/customer/login")
optional_customer_bearer = HTTPBearer(auto_error=False)


def _secret_key() -> str:
    key = os.getenv("SECRET_KEY")
    if not key or len(key) < 32:
        raise RuntimeError("SECRET_KEY must be set to a random value of at least 32 characters")
    return key


def make_token(username: str) -> str:
    payload = {
        "sub": username,
        "role": "admin",
        "exp": datetime.now(timezone.utc) + timedelta(hours=12),
    }
    return jwt.encode(payload, _secret_key(), algorithm=ALGORITHM)


def make_seller_token(seller_id: int) -> str:
    try:
        secret = _secret_key()
    except RuntimeError:
        raise HTTPException(status_code=503, detail="Server xavfsizlik kaliti sozlanmagan")
    payload = {
        "sub": str(seller_id),
        "role": "seller",
        "exp": datetime.now(timezone.utc) + timedelta(days=7),
    }
    return jwt.encode(payload, secret, algorithm=ALGORITHM)


def require_admin(token: str = Depends(oauth2_scheme)):
    try:
        payload = jwt.decode(token, _secret_key(), algorithms=[ALGORITHM])
        username = payload.get("sub")
        if payload.get("role") != "admin":
            raise ValueError("invalid role")
        if not os.getenv("ADMIN_USERNAME") or username != os.getenv("ADMIN_USERNAME"):
            raise ValueError("invalid admin")
        return username
    except (JWTError, ValueError, RuntimeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Admin login talab qilinadi",
        )


def get_optional_customer(
    credentials: HTTPAuthorizationCredentials | None = Depends(optional_customer_bearer),
    db: Session = Depends(get_db),
) -> Customer | None:
    if credentials is None:
        return None
    try:
        payload = jwt.decode(credentials.credentials, _secret_key(), algorithms=[ALGORITHM])
        if payload.get("role") != "customer":
            raise ValueError("invalid role")
        customer_id = int(payload.get("sub", ""))
    except (JWTError, ValueError, TypeError, RuntimeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Xaridor akkauntiga qayta kiring",
            headers={"WWW-Authenticate": "Bearer"},
        )
    customer = db.get(Customer, customer_id)
    if not customer:
        raise HTTPException(status_code=401, detail="Xaridor akkaunti topilmadi")
    return customer


def get_current_customer(
    token: str = Depends(customer_oauth2_scheme),
    db: Session = Depends(get_db),
) -> Customer:
    try:
        payload = jwt.decode(token, _secret_key(), algorithms=[ALGORITHM])
        if payload.get("role") != "customer":
            raise ValueError("invalid role")
        customer_id = int(payload.get("sub", ""))
    except (JWTError, ValueError, TypeError, RuntimeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Xaridor akkauntiga qayta kiring",
            headers={"WWW-Authenticate": "Bearer"},
        )

    customer = db.get(Customer, customer_id)
    if not customer:
        raise HTTPException(status_code=401, detail="Xaridor akkaunti topilmadi")
    return customer


def get_current_seller(
    token: str = Depends(seller_oauth2_scheme),
    db: Session = Depends(get_db),
) -> Seller:
    try:
        payload = jwt.decode(token, _secret_key(), algorithms=[ALGORITHM])
        if payload.get("role") != "seller":
            raise ValueError("invalid role")
        seller_id = int(payload.get("sub", ""))
    except (JWTError, ValueError, TypeError, RuntimeError):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Sotuvchi akkauntiga qayta kiring",
            headers={"WWW-Authenticate": "Bearer"},
        )

    seller = db.get(Seller, seller_id)
    if not seller:
        raise HTTPException(status_code=401, detail="Sotuvchi akkaunti topilmadi")
    return seller


def require_approved_seller(seller: Seller = Depends(get_current_seller)) -> Seller:
    if seller.status != "approved":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Do‘koningiz admin tomonidan tasdiqlangandan keyin bu amal ochiladi",
        )
    return seller
