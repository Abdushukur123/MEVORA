import hashlib
import hmac
import json
import os
import secrets
import shutil
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import BackgroundTasks, Depends, FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, Field
from sqlalchemy import inspect as sa_inspect, or_, text, update as sql_update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

load_dotenv()

from .database import Base, engine, get_db
from .models import AuthAttempt, AppSetting, Customer, Order, Product, Seller, SellerNotification, SellerOrder
from .auth import (
    get_current_customer,
    get_current_seller,
    get_optional_customer,
    make_seller_token,
    make_token,
    require_admin,
    require_approved_seller,
)

ROOT = Path(__file__).resolve().parent.parent
UPLOADS = Path(os.getenv("UPLOAD_DIR", str(ROOT / "static" / "uploads")))
UPLOADS.mkdir(parents=True, exist_ok=True)

# Create missing tables, then safely add new columns to older MEVORA databases.
Base.metadata.create_all(bind=engine)


def ensure_marketplace_schema() -> None:
    inspector = sa_inspect(engine)
    tables = set(inspector.get_table_names())
    with engine.begin() as connection:
        if "products" in tables:
            product_columns = {column["name"] for column in inspector.get_columns("products")}
            if "seller_id" not in product_columns:
                connection.execute(
                    text("ALTER TABLE products ADD COLUMN seller_id INTEGER REFERENCES sellers(id)")
                )
            if "approval_status" not in product_columns:
                connection.execute(
                    text(
                        "ALTER TABLE products ADD COLUMN approval_status "
                        "VARCHAR(20) NOT NULL DEFAULT 'approved'"
                    )
                )
            connection.execute(
                text("CREATE INDEX IF NOT EXISTS ix_products_seller_id ON products (seller_id)")
            )

        if "orders" in tables:
            order_columns = {column["name"] for column in inspector.get_columns("orders")}
            additions = {
                "customer_id": "INTEGER",
                "tracking_token_hash": "VARCHAR(64)",
                "region": "VARCHAR(80) NOT NULL DEFAULT ''",
                "district": "VARCHAR(80) NOT NULL DEFAULT ''",
                "street": "VARCHAR(200) NOT NULL DEFAULT ''",
                "house": "VARCHAR(40) NOT NULL DEFAULT ''",
                "apartment": "VARCHAR(40) NOT NULL DEFAULT ''",
                "landmark": "VARCHAR(160) NOT NULL DEFAULT ''",
                "delivery_method": "VARCHAR(40) NOT NULL DEFAULT 'courier'",
                "payment_method": "VARCHAR(40) NOT NULL DEFAULT 'cash_on_delivery'",
                "customer_note": "TEXT NOT NULL DEFAULT ''",
            }
            for column_name, sql_type in additions.items():
                if column_name not in order_columns:
                    connection.execute(
                        text(f"ALTER TABLE orders ADD COLUMN {column_name} {sql_type}")
                    )
            connection.execute(
                text("CREATE INDEX IF NOT EXISTS ix_orders_customer_id ON orders (customer_id)")
            )


ensure_marketplace_schema()

app = FastAPI(title="MEVORA Marketplace API")

@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'none'; "
        "form-action 'self'; script-src 'self' 'unsafe-inline'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com data:; img-src 'self' data: https:; "
        "connect-src 'self'",
    )
    if request.url.scheme == "https":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    if request.url.path.startswith("/api/") or request.url.path in {"/buyer", "/seller"}:
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
    return response

app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")
app.mount("/uploads", StaticFiles(directory=UPLOADS), name="uploads")


class ProductIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    category: str = Field(default="Quritilgan mevalar", max_length=80)
    description: str = Field(default="", max_length=3000)
    unit: Literal["kg", "dona"] = "kg"
    retail_price: float = Field(ge=0)
    wholesale_price: float = Field(ge=0)
    image: str = Field(default="", max_length=300)
    active: bool = True
    stock: float = Field(default=100, ge=0)


class SellerProductIn(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    category: str = Field(default="Quritilgan mevalar", max_length=80)
    description: str = Field(default="", max_length=3000)
    unit: Literal["kg", "dona"] = "kg"
    retail_price: float = Field(ge=0)
    wholesale_price: float = Field(ge=0)
    image: str = Field(default="", max_length=300)
    stock: float = Field(default=100, ge=0)


class SellerRegisterIn(BaseModel):
    shop_name: str = Field(min_length=2, max_length=160)
    owner_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=7, max_length=40)
    password: str = Field(min_length=8, max_length=128)
    region: str = Field(default="", max_length=80)
    description: str = Field(default="", max_length=1000)


class SellerLoginIn(BaseModel):
    phone: str = Field(min_length=7, max_length=40)
    password: str = Field(min_length=1, max_length=128)


class CustomerRegisterIn(BaseModel):
    full_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=7, max_length=40)
    password: str = Field(min_length=8, max_length=128)


class CustomerLoginIn(BaseModel):
    phone: str = Field(min_length=7, max_length=40)
    password: str = Field(min_length=1, max_length=128)


class OrderItemIn(BaseModel):
    product_id: int = Field(gt=0)
    quantity: float = Field(gt=0, le=1000)


class OrderIn(BaseModel):
    customer_name: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=9, max_length=20)
    address: str = Field(default="", max_length=300)
    region: str = Field(default="", max_length=80)
    district: str = Field(default="", max_length=80)
    street: str = Field(default="", max_length=200)
    house: str = Field(default="", max_length=40)
    apartment: str = Field(default="", max_length=40)
    landmark: str = Field(default="", max_length=160)
    delivery_method: Literal["courier", "self_pickup"] = "courier"
    payment_method: Literal["cash_on_delivery", "seller_agreement"] = "cash_on_delivery"
    customer_note: str = Field(default="", max_length=1000)
    price_type: Literal["retail", "wholesale"] = "retail"
    items: list[OrderItemIn] = Field(min_length=1, max_length=50)


def seller_dict(seller: Seller) -> dict:
    return {
        "id": seller.id,
        "shop_name": seller.shop_name,
        "owner_name": seller.owner_name,
        "phone": seller.phone,
        "region": seller.region,
        "description": seller.description,
        "status": seller.status,
        "created_at": seller.created_at.isoformat(),
    }


def notify_seller(
    db: Session,
    seller_id: int,
    title: str,
    message: str,
    kind: str = "info",
) -> None:
    db.add(
        SellerNotification(
            seller_id=seller_id,
            title=title,
            message=message,
            kind=kind,
        )
    )


def send_telegram_admin_order(order_id: int, total: float, customer_name: str, phone: str) -> None:
    token = os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("BOT_TOKEN")
    chat_id = os.getenv("TELEGRAM_ADMIN_CHAT_ID")
    if not token or not chat_id:
        return
    try:
        import httpx
        response = httpx.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={
                "chat_id": chat_id,
                "text": (
                    f"🛒 MEVORA: yangi buyurtma #{order_id}\n"
                    f"Xaridor: {customer_name}\n"
                    f"Telefon: {phone}\n"
                    f"Jami: {money_for_alert(total)} so‘m"
                ),
            },
            timeout=5.0,
        )
        response.raise_for_status()
    except Exception as error:
        # Order creation must remain successful even if Telegram is unavailable.
        print(f"MEVORA Telegram admin alert failed ({type(error).__name__})")


def money_for_alert(value: float) -> str:
    return f"{int(round(value)):,}".replace(",", " ")

def auth_fingerprint(request: Request, scope: str, identity: str) -> str:
    client_ip = request.client.host if request.client else "unknown"
    material = f"{scope}|{identity.strip().lower()}|{client_ip}".encode("utf-8")
    throttle_key = (os.getenv("SECRET_KEY") or "mevora-local-throttle-key").encode("utf-8")
    return hmac.new(throttle_key, material, hashlib.sha256).hexdigest()


def enforce_auth_limit(
    db: Session,
    request: Request,
    scope: str,
    identity: str,
    maximum: int = 6,
    window_seconds: int = 900,
) -> str:
    fingerprint = auth_fingerprint(request, scope, identity)
    now = datetime.utcnow()
    cutoff = now - timedelta(seconds=window_seconds)
    db.query(AuthAttempt).filter(
        AuthAttempt.attempted_at < now - timedelta(days=2)
    ).delete(synchronize_session=False)
    recent = (
        db.query(AuthAttempt)
        .filter(
            AuthAttempt.fingerprint == fingerprint,
            AuthAttempt.attempted_at >= cutoff,
        )
        .count()
    )
    if recent >= maximum:
        raise HTTPException(
            status_code=429,
            detail="Juda ko‘p urinish. Biroz kutib, qayta urinib ko‘ring.",
            headers={"Retry-After": str(window_seconds)},
        )
    db.add(AuthAttempt(fingerprint=fingerprint))
    db.commit()
    return fingerprint


def clear_auth_attempts(db: Session, fingerprint: str) -> None:
    db.query(AuthAttempt).filter(AuthAttempt.fingerprint == fingerprint).delete(synchronize_session=False)
    db.commit()


def can_access_order(
    order: Order,
    tracking_token: str | None,
    customer: Customer | None,
) -> bool:
    if customer is not None and order.customer_id == customer.id:
        return True
    if tracking_token and order.tracking_token_hash:
        supplied_hash = hashlib.sha256(tracking_token.encode("utf-8")).hexdigest()
        return hmac.compare_digest(supplied_hash, order.tracking_token_hash)
    return False




def product_dict(product: Product) -> dict:
    seller = product.seller
    return {
        "id": product.id,
        "name": product.name,
        "category": product.category,
        "description": product.description,
        "unit": product.unit,
        "retail_price": product.retail_price,
        "wholesale_price": product.wholesale_price,
        "image": product.image,
        "active": product.active,
        "stock": product.stock,
        "seller_id": product.seller_id,
        "seller": (
            {
                "id": seller.id,
                "shop_name": seller.shop_name,
                "verified": seller.status == "approved",
            }
            if seller
            else None
        ),
        "approval_status": product.approval_status,
    }


@app.on_event("startup")
def seed() -> None:
    # Demo catalogue records are clearly labelled as examples; real seller offers
    # are submitted through the seller portal and must pass moderation.
    from .database import SessionLocal

    db = SessionLocal()
    try:
        seed_marker = db.get(AppSetting, "dry_fruit_catalog_v1")
        if seed_marker is None:
            samples = [
                ("Turshak premium", "Quritilgan o‘rik", "kg", 68000, 59000),
                ("Qora mayiz", "Mayiz", "kg", 52000, 45000),
                ("Sariq mayiz", "Mayiz", "kg", 48000, 42000),
                ("Oq mayiz", "Mayiz", "kg", 55000, 48000),
                ("Quritilgan olxo‘ri", "Quritilgan mevalar", "kg", 60000, 52000),
                ("Quritilgan anjir", "Quritilgan mevalar", "kg", 95000, 84000),
                ("Quritilgan xurmo", "Quritilgan mevalar", "kg", 72000, 64000),
                ("Quritilgan olma", "Quritilgan mevalar", "kg", 58000, 50000),
                ("Quritilgan nok", "Quritilgan mevalar", "kg", 65000, 57000),
                ("Quritilgan shaftoli", "Quritilgan mevalar", "kg", 70000, 61000),
                ("Quritilgan gilos", "Quritilgan mevalar", "kg", 115000, 100000),
                ("Quritilgan olcha", "Quritilgan mevalar", "kg", 105000, 92000),
                ("Quritilgan banan", "Quritilgan mevalar", "kg", 88000, 76000),
                ("Quritilgan mango", "Quritilgan mevalar", "kg", 135000, 120000),
                ("Quritilgan ananas", "Quritilgan mevalar", "kg", 145000, 128000),
                ("Bodom mag‘zi", "Yong‘oqlar", "kg", 115000, 102000),
                ("Pista", "Yong‘oqlar", "kg", 145000, 130000),
                ("Yong‘oq mag‘zi", "Yong‘oqlar", "kg", 125000, 110000),
                ("Funduk", "Yong‘oqlar", "kg", 160000, 145000),
                ("Keshyu", "Yong‘oqlar", "kg", 155000, 138000),
                ("Yer yong‘oq", "Yong‘oqlar", "kg", 42000, 36000),
                ("Xurmo qadoq", "Qadoqlangan mahsulot", "dona", 35000, 30000),
            ]

            existing_names = {
                row[0] for row in db.query(Product.name).filter(Product.seller_id.is_(None)).all()
            }
            for name, category, unit, retail, wholesale in samples:
                if name not in existing_names:
                    db.add(
                        Product(
                            name=name,
                            category=category,
                            unit=unit,
                            retail_price=retail,
                            wholesale_price=wholesale,
                            description="MEVORA namunaviy katalogi. Bu narxlarni admin haqiqiy takliflar bilan almashtirishi kerak.",
                            approval_status="approved",
                        )
                    )
            db.add(AppSetting(key="dry_fruit_catalog_v1", value="seeded"))
            db.commit()
    finally:
        db.close()


@app.get("/")
def home():
    return FileResponse(ROOT / "static" / "index.html")


@app.get("/seller")
def seller_portal():
    return FileResponse(ROOT / "static" / "seller.html")


@app.get("/buyer")
def buyer_portal():
    return FileResponse(ROOT / "static" / "buyer.html")


def admin_page():
    return FileResponse(ROOT / "app" / "admin.html")


# Admin sahifasi faqat Render'dagi ADMIN_PATH maxfiy yo'li orqali ochiladi.
ADMIN_PATH = os.getenv("ADMIN_PATH", "").strip()
if ADMIN_PATH:
    if not ADMIN_PATH.startswith("/"):
        ADMIN_PATH = "/" + ADMIN_PATH
    app.add_api_route(ADMIN_PATH, admin_page, methods=["GET"], include_in_schema=False)


@app.post("/api/login")
def login(
    request: Request,
    form: OAuth2PasswordRequestForm = Depends(),
    db: Session = Depends(get_db),
):
    admin_username = os.getenv("ADMIN_USERNAME")
    admin_password = os.getenv("ADMIN_PASSWORD")
    if not admin_username or not admin_password or not os.getenv("SECRET_KEY"):
        raise HTTPException(status_code=503, detail="Admin login serverda sozlanmagan")
    fingerprint = enforce_auth_limit(db, request, "admin-login", "admin", maximum=6, window_seconds=900)
    username_ok = hmac.compare_digest(form.username.encode("utf-8"), admin_username.encode("utf-8"))
    password_ok = hmac.compare_digest(form.password.encode("utf-8"), admin_password.encode("utf-8"))
    if not (username_ok and password_ok):
        raise HTTPException(status_code=401, detail="Login yoki parol noto‘g‘ri")
    clear_auth_attempts(db, fingerprint)
    return {"access_token": make_token(form.username), "token_type": "bearer"}


def hash_customer_password(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)
    return salt.hex() + ":" + digest.hex()


def verify_customer_password(password: str, stored: str) -> bool:
    try:
        salt_hex, digest_hex = stored.split(":", 1)
        salt = bytes.fromhex(salt_hex)
        candidate = hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1
        ).hex()
        return hmac.compare_digest(candidate, digest_hex)
    except (ValueError, TypeError):
        return False


def make_customer_token(customer: Customer) -> str:
    from datetime import datetime, timedelta, timezone
    from jose import jwt

    secret = os.getenv("SECRET_KEY")
    if not secret or len(secret) < 32:
        raise HTTPException(503, "Server xavfsizlik kaliti sozlanmagan")
    payload = {
        "sub": str(customer.id),
        "role": "customer",
        "exp": datetime.now(timezone.utc) + timedelta(days=7),
    }
    return jwt.encode(payload, secret, algorithm="HS256")


@app.post("/api/register")
def register_customer(
    data: CustomerRegisterIn,
    request: Request,
    db: Session = Depends(get_db),
):
    enforce_auth_limit(db, request, "customer-register", "all", maximum=5, window_seconds=3600)
    full_name = data.full_name.strip()
    phone = data.phone.strip()
    if db.query(Customer).filter(Customer.phone == phone).first():
        raise HTTPException(409, "Bu telefon raqam bilan akkaunt mavjud")
    customer = Customer(
        full_name=full_name,
        phone=phone,
        password_hash=hash_customer_password(data.password),
    )
    db.add(customer)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Bu telefon raqam bilan akkaunt mavjud")
    db.refresh(customer)
    return {
        "ok": True,
        "access_token": make_customer_token(customer),
        "token_type": "bearer",
        "customer": {
            "id": customer.id,
            "full_name": customer.full_name,
            "phone": customer.phone,
        },
    }


@app.post("/api/customer/login")
def customer_login(
    data: CustomerLoginIn,
    request: Request,
    db: Session = Depends(get_db),
):
    phone = data.phone.strip()
    fingerprint = enforce_auth_limit(
        db, request, "customer-login", phone, maximum=6, window_seconds=900
    )
    customer = db.query(Customer).filter(Customer.phone == phone).first()
    if not customer or not verify_customer_password(data.password, customer.password_hash):
        raise HTTPException(401, "Telefon raqam yoki parol noto‘g‘ri")
    clear_auth_attempts(db, fingerprint)
    return {
        "ok": True,
        "access_token": make_customer_token(customer),
        "token_type": "bearer",
        "customer": {
            "id": customer.id,
            "full_name": customer.full_name,
            "phone": customer.phone,
        },
    }


@app.get("/api/customer/me")
def customer_me(customer: Customer = Depends(get_current_customer)):
    return {
        "id": customer.id,
        "full_name": customer.full_name,
        "phone": customer.phone,
    }


@app.get("/api/customer/orders")
def customer_orders(
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(Order)
        .filter(Order.customer_id == customer.id)
        .order_by(Order.id.desc())
        .all()
    )
    result = []
    for order in rows:
        seller_parts = db.query(SellerOrder).filter(SellerOrder.order_id == order.id).all()
        seller_statuses = []
        for part in seller_parts:
            seller = db.get(Seller, part.seller_id)
            seller_statuses.append({
                "seller": seller.shop_name if seller else "Sotuvchi",
                "status": part.status,
                "total": part.total,
            })
        result.append({
            "id": order.id,
            "customer_name": order.customer_name,
            "phone": order.phone,
            "address": order.address,
            "region": order.region,
            "district": order.district,
            "street": order.street,
            "house": order.house,
            "apartment": order.apartment,
            "landmark": order.landmark,
            "delivery_method": order.delivery_method,
            "payment_method": order.payment_method,
            "customer_note": order.customer_note,
            "items": json.loads(order.items_json),
            "total": order.total,
            "price_type": order.price_type,
            "status": order.status,
            "seller_orders": seller_statuses,
            "created_at": order.created_at.isoformat(),
        })
    return result


@app.get("/api/customer/orders/{order_id}")
def customer_order_detail(
    order_id: int,
    customer: Customer = Depends(get_current_customer),
    db: Session = Depends(get_db),
):
    order = db.get(Order, order_id)
    if not order or order.customer_id != customer.id:
        raise HTTPException(404, "Buyurtma topilmadi")
    return {
        "id": order.id,
        "customer_name": order.customer_name,
        "phone": order.phone,
        "address": order.address,
        "region": order.region,
        "district": order.district,
        "street": order.street,
        "house": order.house,
        "apartment": order.apartment,
        "landmark": order.landmark,
        "delivery_method": order.delivery_method,
        "payment_method": order.payment_method,
        "customer_note": order.customer_note,
        "items": json.loads(order.items_json),
        "total": order.total,
        "price_type": order.price_type,
        "status": order.status,
        "created_at": order.created_at.isoformat(),
    }


@app.post("/api/seller/register")
def register_seller(
    data: SellerRegisterIn,
    request: Request,
    db: Session = Depends(get_db),
):
    enforce_auth_limit(db, request, "seller-register", "all", maximum=4, window_seconds=3600)
    shop_name = data.shop_name.strip()
    owner_name = data.owner_name.strip()
    phone = data.phone.strip()
    if len(shop_name) < 2 or len(owner_name) < 2:
        raise HTTPException(400, "Do‘kon va egasining ismini to‘g‘ri kiriting")
    if db.query(Seller).filter(Seller.phone == phone).first():
        raise HTTPException(409, "Bu telefon raqam bilan sotuvchi akkaunti mavjud")
    if db.query(Seller).filter(Seller.shop_name == shop_name).first():
        raise HTTPException(409, "Bu do‘kon nomi band. Boshqa nom tanlang")

    seller = Seller(
        shop_name=shop_name,
        owner_name=owner_name,
        phone=phone,
        password_hash=hash_customer_password(data.password),
        region=data.region.strip(),
        description=data.description.strip(),
        status="pending",
    )
    db.add(seller)
    try:
        db.flush()
        notify_seller(
            db,
            seller.id,
            "Arizangiz qabul qilindi",
            "Do‘kon ma’lumotlari admin tekshiruviga yuborildi. Natija shu kabinetda ko‘rinadi.",
            "application",
        )
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Telefon raqam yoki do‘kon nomi avval ro‘yxatdan o‘tgan")
    db.refresh(seller)
    return {
        "ok": True,
        "access_token": make_seller_token(seller.id),
        "token_type": "bearer",
        "seller": seller_dict(seller),
        "message": "Arizangiz qabul qilindi. Do‘kon admin tekshiruvidan keyin faollashadi.",
    }


@app.post("/api/seller/login")
def seller_login(
    data: SellerLoginIn,
    request: Request,
    db: Session = Depends(get_db),
):
    phone = data.phone.strip()
    fingerprint = enforce_auth_limit(
        db, request, "seller-login", phone, maximum=6, window_seconds=900
    )
    seller = db.query(Seller).filter(Seller.phone == phone).first()
    if not seller or not verify_customer_password(data.password, seller.password_hash):
        raise HTTPException(401, "Telefon raqam yoki parol noto‘g‘ri")
    clear_auth_attempts(db, fingerprint)
    return {
        "ok": True,
        "access_token": make_seller_token(seller.id),
        "token_type": "bearer",
        "seller": seller_dict(seller),
    }


@app.get("/api/seller/me")
def seller_me(seller: Seller = Depends(get_current_seller)):
    return seller_dict(seller)


@app.get("/api/seller/notifications")
def seller_notifications(
    seller: Seller = Depends(get_current_seller),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(SellerNotification)
        .filter(SellerNotification.seller_id == seller.id)
        .order_by(SellerNotification.id.desc())
        .limit(50)
        .all()
    )
    return [
        {
            "id": notification.id,
            "title": notification.title,
            "message": notification.message,
            "kind": notification.kind,
            "is_read": notification.is_read,
            "created_at": notification.created_at.isoformat(),
        }
        for notification in rows
    ]


@app.patch("/api/seller/notifications/{notification_id}/read")
def mark_seller_notification_read(
    notification_id: int,
    seller: Seller = Depends(get_current_seller),
    db: Session = Depends(get_db),
):
    notification = db.get(SellerNotification, notification_id)
    if not notification or notification.seller_id != seller.id:
        raise HTTPException(404, "Bildirishnoma topilmadi")
    notification.is_read = True
    db.commit()
    return {"ok": True}


@app.get("/api/seller/products")
def seller_products(
    seller: Seller = Depends(get_current_seller),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(Product)
        .filter(Product.seller_id == seller.id)
        .order_by(Product.id.desc())
        .all()
    )
    return [product_dict(product) for product in rows]


@app.post("/api/seller/products")
def seller_add_product(
    data: SellerProductIn,
    seller: Seller = Depends(require_approved_seller),
    db: Session = Depends(get_db),
):
    product = Product(
        **data.model_dump(),
        seller_id=seller.id,
        active=True,
        approval_status="pending",
    )
    db.add(product)
    db.commit()
    db.refresh(product)
    return {
        "ok": True,
        "id": product.id,
        "approval_status": product.approval_status,
        "message": "E’lon admin tasdig‘iga yuborildi.",
    }


@app.put("/api/seller/products/{pid}")
def seller_update_product(
    pid: int,
    data: SellerProductIn,
    seller: Seller = Depends(require_approved_seller),
    db: Session = Depends(get_db),
):
    product = db.get(Product, pid)
    if not product or product.seller_id != seller.id:
        raise HTTPException(404, "Mahsulot topilmadi")
    for key, value in data.model_dump().items():
        setattr(product, key, value)
    product.approval_status = "pending"
    product.active = True
    db.commit()
    return {
        "ok": True,
        "approval_status": "pending",
        "message": "O‘zgartirishlar qayta moderatsiyaga yuborildi.",
    }


@app.delete("/api/seller/products/{pid}")
def seller_delete_product(
    pid: int,
    seller: Seller = Depends(require_approved_seller),
    db: Session = Depends(get_db),
):
    product = db.get(Product, pid)
    if not product or product.seller_id != seller.id:
        raise HTTPException(404, "Mahsulot topilmadi")
    product.active = False
    db.commit()
    return {"ok": True}


async def store_uploaded_image(file: UploadFile, prefix: str) -> str:
    ext = Path(file.filename or "").suffix.lower()
    if ext not in {".jpg", ".jpeg", ".png", ".webp"}:
        raise HTTPException(400, "Faqat JPG, PNG yoki WEBP rasm")
    content = await file.read(5 * 1024 * 1024 + 1)
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(413, "Rasm hajmi 5 MB dan oshmasligi kerak")
    valid = (
        (ext in {".jpg", ".jpeg"} and content.startswith(bytes.fromhex("FFD8FF")))
        or (ext == ".png" and content.startswith(bytes.fromhex("89504E470D0A1A0A")))
        or (ext == ".webp" and content[:4] == b"RIFF" and content[8:12] == b"WEBP")
    )
    if not valid:
        raise HTTPException(415, "Fayl kengaytmasi va haqiqiy rasm formati mos emas")
    name = f"{prefix}_{secrets.token_hex(16)}{ext}"
    destination = UPLOADS / name
    destination.write_bytes(content)
    return f"/uploads/{name}"


@app.post("/api/seller/upload")
async def seller_upload(
    file: UploadFile = File(...),
    seller: Seller = Depends(require_approved_seller),
):
    image = await store_uploaded_image(file, f"seller_{seller.id}")
    return {"image": image}


@app.get("/api/products")
def products(db: Session = Depends(get_db)):
    rows = (
        db.query(Product)
        .outerjoin(Seller, Product.seller_id == Seller.id)
        .filter(
            Product.active.is_(True),
            Product.approval_status == "approved",
            or_(Product.seller_id.is_(None), Seller.status == "approved"),
        )
        .order_by(Product.id.desc())
        .all()
    )
    return [product_dict(product) for product in rows]


@app.post("/api/products", dependencies=[Depends(require_admin)])
def add_product(data: ProductIn, db: Session = Depends(get_db)):
    product = Product(**data.model_dump(), seller_id=None, approval_status="approved")
    db.add(product)
    db.commit()
    db.refresh(product)
    return {"ok": True, "id": product.id}


@app.put("/api/products/{pid}", dependencies=[Depends(require_admin)])
def update_product(pid: int, data: ProductIn, db: Session = Depends(get_db)):
    product = db.get(Product, pid)
    if not product:
        raise HTTPException(404, "Mahsulot topilmadi")
    for key, value in data.model_dump().items():
        setattr(product, key, value)
    db.commit()
    return {"ok": True}


@app.delete("/api/products/{pid}", dependencies=[Depends(require_admin)])
def delete_product(pid: int, db: Session = Depends(get_db)):
    product = db.get(Product, pid)
    if not product:
        raise HTTPException(404, "Mahsulot topilmadi")
    db.delete(product)
    db.commit()
    return {"ok": True}


@app.post("/api/upload", dependencies=[Depends(require_admin)])
async def upload(file: UploadFile = File(...)):
    image = await store_uploaded_image(file, "product")
    return {"image": image}


@app.get("/api/admin/sellers", dependencies=[Depends(require_admin)])
def admin_sellers(db: Session = Depends(get_db)):
    rows = db.query(Seller).order_by(Seller.id.desc()).all()
    return [seller_dict(seller) for seller in rows]


@app.patch("/api/admin/sellers/{seller_id}", dependencies=[Depends(require_admin)])
def admin_set_seller_status(
    seller_id: int,
    status: str,
    db: Session = Depends(get_db),
):
    if status not in {"pending", "approved", "rejected", "suspended"}:
        raise HTTPException(400, "Sotuvchi holati noto‘g‘ri")
    seller = db.get(Seller, seller_id)
    if not seller:
        raise HTTPException(404, "Sotuvchi topilmadi")
    seller.status = status
    titles = {
        "approved": "Do‘koningiz tasdiqlandi",
        "rejected": "Do‘kon arizasi rad etildi",
        "suspended": "Do‘kon faoliyati to‘xtatildi",
        "pending": "Do‘kon holati yangilandi",
    }
    messages = {
        "approved": "Tabriklaymiz! Endi mahsulot e’lonlarini joylashingiz mumkin.",
        "rejected": "Arizangiz tasdiqlanmadi. Batafsil ma’lumot uchun MEVORA administratori bilan bog‘laning.",
        "suspended": "Do‘kon faoliyati vaqtincha to‘xtatildi. Yordam uchun administratorga murojaat qiling.",
        "pending": "Do‘koningiz qayta tekshiruv holatiga o‘tkazildi.",
    }
    notify_seller(db, seller.id, titles[status], messages[status], "seller_status")
    db.commit()
    return {"ok": True, "status": seller.status}


@app.get("/api/admin/listings", dependencies=[Depends(require_admin)])
def admin_listings(status: str | None = None, db: Session = Depends(get_db)):
    if status and status not in {"pending", "approved", "rejected"}:
        raise HTTPException(400, "E’lon holati noto‘g‘ri")
    query = db.query(Product).filter(Product.seller_id.is_not(None))
    if status:
        query = query.filter(Product.approval_status == status)
    rows = query.order_by(Product.id.desc()).all()
    return [product_dict(product) for product in rows]


@app.patch("/api/admin/listings/{pid}/moderation", dependencies=[Depends(require_admin)])
def moderate_listing(pid: int, status: str, db: Session = Depends(get_db)):
    if status not in {"approved", "rejected"}:
        raise HTTPException(400, "Moderatsiya holati noto‘g‘ri")
    product = db.get(Product, pid)
    if not product or product.seller_id is None:
        raise HTTPException(404, "Sotuvchi e’loni topilmadi")
    seller = db.get(Seller, product.seller_id)
    if status == "approved" and (not seller or seller.status != "approved"):
        raise HTTPException(409, "Avval sotuvchining do‘konini tasdiqlang")
    product.approval_status = status
    product.active = status == "approved"
    notify_seller(
        db,
        seller.id,
        "Mahsulot e’loni holati yangilandi",
        (
            f"“{product.name}” e’loni katalogda chop etildi."
            if status == "approved"
            else f"“{product.name}” e’loni rad etildi. Ma’lumotlarni tuzatib qayta yuborishingiz mumkin."
        ),
        "listing_" + status,
    )
    db.commit()
    return {"ok": True, "approval_status": product.approval_status}


@app.post("/api/orders")
def create_order(
    data: OrderIn,
    background_tasks: BackgroundTasks,
    customer: Customer | None = Depends(get_optional_customer),
    db: Session = Depends(get_db),
):
    detailed_parts = [
        data.region.strip(),
        data.district.strip(),
        data.street.strip(),
        ("Uy " + data.house.strip()) if data.house.strip() else "",
        ("Xonadon " + data.apartment.strip()) if data.apartment.strip() else "",
        ("Mo‘ljal: " + data.landmark.strip()) if data.landmark.strip() else "",
    ]
    detailed_address = ", ".join(part for part in detailed_parts if part)
    full_address = detailed_address or data.address.strip()
    if not data.customer_name.strip() or len(full_address) < 10:
        raise HTTPException(400, "Ism-familiya va to‘liq yetkazish manzilini kiriting")
    if len(full_address) > 300:
        raise HTTPException(400, "Manzil 300 belgidan oshmasligi kerak")
    phone_digits = "".join(ch for ch in data.phone if ch.isdigit())
    if len(phone_digits) < 9 or len(phone_digits) > 13:
        raise HTTPException(400, "Telefon raqamini xalqaro yoki mahalliy formatda to‘g‘ri kiriting")
    if data.price_type not in ("retail", "wholesale"):
        raise HTTPException(400, "Narx turi xato")

    requested: dict[int, float] = {}
    for item in data.items:
        product_id = item.product_id
        quantity = float(item.quantity)
        requested[product_id] = requested.get(product_id, 0.0) + quantity

    normalized = []
    seller_groups: dict[int, list[dict]] = {}
    total = 0.0
    touched_products: list[tuple[Product, float]] = []
    for product_id, quantity in requested.items():
        product = db.get(Product, product_id)
        if not product or not product.active or product.approval_status != "approved":
            raise HTTPException(400, "Savatdagi mahsulot yoki miqdor xato")
        if product.unit == "dona" and not quantity.is_integer():
            raise HTTPException(400, f"{product.name}: dona mahsulot butun son bilan olinadi")
        if product.seller_id is not None:
            seller = db.get(Seller, product.seller_id)
            if not seller or seller.status != "approved":
                raise HTTPException(400, "Sotuvchi hozirda faol emas")
        if quantity > product.stock:
            raise HTTPException(400, f"{product.name}: omborda yetarli mahsulot yo‘q")

        price = product.wholesale_price if data.price_type == "wholesale" else product.retail_price
        line_total = round(price * quantity, 2)
        total += line_total
        line = {
            "product_id": product.id,
            "name": product.name,
            "seller_id": product.seller_id,
            "unit": product.unit,
            "quantity": quantity,
            "unit_price": price,
            "line_total": line_total,
        }
        normalized.append(line)
        if product.seller_id is not None:
            seller_groups.setdefault(product.seller_id, []).append(line)
        touched_products.append((product, quantity))
    if not normalized:
        raise HTTPException(400, "Savat bo‘sh")

    tracking_token = secrets.token_urlsafe(32)
    tracking_token_hash = hashlib.sha256(tracking_token.encode("utf-8")).hexdigest()
    order = Order(
        customer_id=customer.id if customer else None,
        tracking_token_hash=tracking_token_hash,
        customer_name=data.customer_name.strip(),
        phone=data.phone.strip(),
        address=full_address,
        region=data.region.strip(),
        district=data.district.strip(),
        street=data.street.strip(),
        house=data.house.strip(),
        apartment=data.apartment.strip(),
        landmark=data.landmark.strip(),
        delivery_method=data.delivery_method,
        payment_method=data.payment_method,
        customer_note=data.customer_note.strip(),
        items_json=json.dumps(normalized, ensure_ascii=False),
        total=round(total, 2),
        price_type=data.price_type,
    )
    db.add(order)
    try:
        db.flush()
        for seller_id, lines in seller_groups.items():
            seller_total = round(sum(line["line_total"] for line in lines), 2)
            db.add(
                SellerOrder(
                    order_id=order.id,
                    seller_id=seller_id,
                    items_json=json.dumps(lines, ensure_ascii=False),
                    total=seller_total,
                    status="Yangi",
                )
            )
            notify_seller(
                db,
                seller_id,
                f"Yangi buyurtma #{order.id}",
                f"Sizning do‘koningizdan {len(lines)} ta mahsulot buyurtma qilindi. Buyurtmani kabinetdan ko‘ring.",
                "new_order",
            )
        for product, quantity in touched_products:
            reservation = db.execute(
                sql_update(Product)
                .where(
                    Product.id == product.id,
                    Product.stock >= quantity,
                    Product.active.is_(True),
                    Product.approval_status == "approved",
                )
                .values(stock=Product.stock - quantity)
            )
            if reservation.rowcount != 1:
                raise HTTPException(409, f"{product.name}: qoldiq boshqa buyurtma bilan band qilindi")
        db.commit()
        db.refresh(order)
    except Exception:
        db.rollback()
        raise
    background_tasks.add_task(
        send_telegram_admin_order,
        order.id,
        order.total,
        order.customer_name,
        order.phone,
    )
    return {
        "ok": True,
        "order_id": order.id,
        "total": order.total,
        "payment_status": "not_connected",
        "tracking_token": tracking_token,
        "message": "Buyurtma qabul qilindi. Onlayn to‘lov hali ulanmagan; to‘lov va yetkazish shartlari MEVORA orqali kelishiladi.",
    }


@app.get("/api/orders/{order_id}/track")
def track_order(
    order_id: int,
    tracking_token: str | None = Header(default=None, alias="X-Order-Tracking"),
    customer: Customer | None = Depends(get_optional_customer),
    db: Session = Depends(get_db),
):
    order = db.get(Order, order_id)
    if not order or not can_access_order(order, tracking_token, customer):
        raise HTTPException(404, "Buyurtma topilmadi yoki kuzatish huquqi tasdiqlanmadi")
    suborders = db.query(SellerOrder).filter(SellerOrder.order_id == order.id).all()
    seller_statuses = []
    for item in suborders:
        owner = db.get(Seller, item.seller_id)
        seller_statuses.append(
            {"seller": owner.shop_name if owner else "Sotuvchi", "status": item.status, "total": item.total}
        )
    return {
        "order_id": order.id,
        "customer_name": order.customer_name,
        "total": order.total,
        "status": order.status,
        "payment_status": "not_connected",
        "items": json.loads(order.items_json),
        "seller_orders": seller_statuses,
    }


@app.post("/api/orders/{order_id}/confirm")
def confirm_order_received(
    order_id: int,
    tracking_token: str | None = Header(default=None, alias="X-Order-Tracking"),
    customer: Customer | None = Depends(get_optional_customer),
    db: Session = Depends(get_db),
):
    order = db.get(Order, order_id)
    if not order or not can_access_order(order, tracking_token, customer):
        raise HTTPException(404, "Buyurtma topilmadi yoki tasdiqlash huquqi tasdiqlanmadi")
    suborders = db.query(SellerOrder).filter(SellerOrder.order_id == order.id).all()
    if order.status == "Xaridor tasdiqladi":
        return {"ok": True, "status": order.status, "message": "Buyurtma avval tasdiqlangan."}
    if suborders and (
        any(item.status not in {"Yetkazildi", "Bekor qilindi"} for item in suborders)
        or not any(item.status == "Yetkazildi" for item in suborders)
    ):
        raise HTTPException(409, "Barcha faol sotuvchilar yetkazganidan keyin tasdiqlash mumkin")
    if not suborders and order.status != "Yetkazildi":
        raise HTTPException(409, "Buyurtma yetkazilgan holatga o‘tmagan")
    order.status = "Xaridor tasdiqladi"
    db.commit()
    return {
        "ok": True,
        "status": order.status,
        "message": "Qabul qilinganligi qayd etildi. Bu belgi to‘lov o‘tkazilganini anglatmaydi.",
    }


@app.get("/api/seller/orders")
def seller_orders(
    seller: Seller = Depends(get_current_seller),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(SellerOrder)
        .filter(SellerOrder.seller_id == seller.id)
        .order_by(SellerOrder.id.desc())
        .all()
    )
    result = []
    for item in rows:
        parent = db.get(Order, item.order_id)
        if not parent:
            continue
        result.append({
            "id": item.id,
            "order_id": item.order_id,
            "customer_name": parent.customer_name,
            "phone": parent.phone,
            "address": parent.address,
            "region": parent.region,
            "district": parent.district,
            "street": parent.street,
            "house": parent.house,
            "apartment": parent.apartment,
            "landmark": parent.landmark,
            "delivery_method": parent.delivery_method,
            "payment_method": parent.payment_method,
            "customer_note": parent.customer_note,
            "items": json.loads(item.items_json),
            "total": item.total,
            "status": item.status,
            "created_at": item.created_at.isoformat(),
        })
    return result


@app.patch("/api/seller/orders/{seller_order_id}")
def update_seller_order(
    seller_order_id: int,
    status: str,
    seller: Seller = Depends(require_approved_seller),
    db: Session = Depends(get_db),
):
    allowed = {"Qabul qilindi", "Tayyorlanmoqda", "Kuryerga berildi", "Yo‘lda", "Yetkazildi", "Bekor qilindi"}
    if status not in allowed:
        raise HTTPException(400, "Buyurtma holati noto‘g‘ri")
    seller_order = db.get(SellerOrder, seller_order_id)
    if not seller_order or seller_order.seller_id != seller.id:
        raise HTTPException(404, "Buyurtma topilmadi")
    transitions = {
        "Yangi": {"Qabul qilindi", "Bekor qilindi"},
        "Qabul qilindi": {"Tayyorlanmoqda", "Bekor qilindi"},
        "Tayyorlanmoqda": {"Kuryerga berildi", "Bekor qilindi"},
        "Kuryerga berildi": {"Yo‘lda"},
        "Yo‘lda": {"Yetkazildi"},
        "Yetkazildi": set(),
        "Bekor qilindi": set(),
    }
    if status not in transitions.get(seller_order.status, set()):
        raise HTTPException(409, f"Buyurtmani {seller_order.status} holatidan {status} holatiga o‘tkazib bo‘lmaydi")

    previous_status = seller_order.status
    if status == "Bekor qilindi" and previous_status != "Bekor qilindi":
        for line in json.loads(seller_order.items_json):
            product = db.get(Product, int(line["product_id"]))
            if product:
                product.stock += float(line["quantity"])

    seller_order.status = status
    parent = db.get(Order, seller_order.order_id)
    siblings = db.query(SellerOrder).filter(SellerOrder.order_id == seller_order.order_id).all()
    active_parts = [item for item in siblings if item.status != "Bekor qilindi"]
    if not active_parts:
        if parent.status != "Bekor qilindi":
            # Return any legacy/admin-managed lines in the same mixed order once.
            for line in json.loads(parent.items_json):
                if line.get("seller_id") is None:
                    product = db.get(Product, int(line["product_id"]))
                    if product:
                        product.stock += float(line["quantity"])
        parent.status = "Bekor qilindi"
    elif all(item.status == "Yetkazildi" for item in active_parts):
        parent.status = "Yetkazildi"
    else:
        parent.status = "Jarayonda"
    db.commit()
    return {"ok": True, "status": seller_order.status}


@app.get("/api/admin/orders", dependencies=[Depends(require_admin)])
def admin_orders(db: Session = Depends(get_db)):
    rows = db.query(Order).order_by(Order.id.desc()).all()
    result = []
    for order in rows:
        seller_orders = db.query(SellerOrder).filter(SellerOrder.order_id == order.id).all()
        seller_statuses = []
        for seller_order in seller_orders:
            seller = db.get(Seller, seller_order.seller_id)
            seller_statuses.append({
                "seller": seller.shop_name if seller else "Sotuvchi",
                "status": seller_order.status,
                "total": seller_order.total,
            })
        result.append({
            "id": order.id,
            "customer_name": order.customer_name,
            "phone": order.phone,
            "address": order.address,
            "region": order.region,
            "district": order.district,
            "street": order.street,
            "house": order.house,
            "apartment": order.apartment,
            "landmark": order.landmark,
            "delivery_method": order.delivery_method,
            "payment_method": order.payment_method,
            "customer_note": order.customer_note,
            "items": json.loads(order.items_json),
            "total": order.total,
            "price_type": order.price_type,
            "status": order.status,
            "seller_orders": seller_statuses,
            "payment_status": "not_connected",
            "created_at": order.created_at.isoformat(),
        })
    return result


@app.patch("/api/admin/orders/{oid}", dependencies=[Depends(require_admin)])
def set_order_status(oid: int, status: str, db: Session = Depends(get_db)):
    order = db.get(Order, oid)
    if not order:
        raise HTTPException(404, "Buyurtma topilmadi")
    allowed = [
        "Yangi",
        "Qabul qilindi",
        "Tayyorlanmoqda",
        "Kuryerga berildi",
        "Yo‘lda",
        "Yetkazildi",
        "Bekor qilindi",
    ]
    if status not in allowed:
        raise HTTPException(400, "Status xato")
    if order.status == "Bekor qilindi" and status != "Bekor qilindi":
        raise HTTPException(409, "Bekor qilingan buyurtmani qayta faollashtirib bo‘lmaydi")
    seller_parts = db.query(SellerOrder).filter(SellerOrder.order_id == order.id).all()
    if status == "Bekor qilindi" and order.status != "Bekor qilindi":
        for seller_part in seller_parts:
            if seller_part.status != "Bekor qilindi":
                for line in json.loads(seller_part.items_json):
                    product = db.get(Product, int(line["product_id"]))
                    if product:
                        product.stock += float(line["quantity"])
        for line in json.loads(order.items_json):
            if line.get("seller_id") is None:
                product = db.get(Product, int(line["product_id"]))
                if product:
                    product.stock += float(line["quantity"])
    order.status = status
    # Admin override updates all seller parts so buyer tracking stays consistent.
    for seller_part in seller_parts:
        seller_part.status = status
    db.commit()
    return {"ok": True}
