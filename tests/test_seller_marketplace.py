import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("SECRET_KEY", "test-secret-key-that-is-at-least-32-characters")
os.environ.setdefault("ADMIN_USERNAME", "mevora-test-admin")
os.environ.setdefault("ADMIN_PASSWORD", "mevora-test-password")

from app.database import Base, get_db
from app.main import app


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "test-secret-key-that-is-at-least-32-characters")
    monkeypatch.setenv("ADMIN_USERNAME", "mevora-test-admin")
    monkeypatch.setenv("ADMIN_PASSWORD", "mevora-test-password")

    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(bind=test_engine)
    TestingSessionLocal = sessionmaker(
        bind=test_engine,
        autoflush=False,
        autocommit=False,
    )

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client

    app.dependency_overrides.clear()
    test_engine.dispose()


def admin_headers(client: TestClient) -> dict:
    response = client.post(
        "/api/login",
        data={"username": "mevora-test-admin", "password": "mevora-test-password"},
    )
    assert response.status_code == 200
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def register_seller(client: TestClient, shop_name: str, phone: str) -> dict:
    response = client.post(
        "/api/seller/register",
        json={
            "shop_name": shop_name,
            "owner_name": "Test Owner",
            "phone": phone,
            "password": "strong-test-password",
            "region": "Toshkent",
            "description": "Test do‘koni",
        },
    )
    assert response.status_code == 200
    return response.json()


def test_seller_moderation_and_product_ownership(client: TestClient):
    admin = admin_headers(client)
    first = register_seller(client, "Baraka Mevalar", "+998901110011")
    seller_token = first["access_token"]
    seller_headers = {"Authorization": f"Bearer {seller_token}"}
    seller_id = first["seller"]["id"]

    # A seller application starts pending and cannot publish before approval.
    assert first["seller"]["status"] == "pending"
    notifications = client.get("/api/seller/notifications", headers=seller_headers)
    assert notifications.status_code == 200
    assert any(item["kind"] == "application" for item in notifications.json())

    pending_publish = client.post(
        "/api/seller/products",
        headers=seller_headers,
        json={
            "name": "Qora mayiz premium",
            "category": "Mayiz",
            "unit": "kg",
            "retail_price": 52000,
            "wholesale_price": 45000,
            "stock": 30,
            "description": "Tabiiy quritilgan qora mayiz",
        },
    )
    assert pending_publish.status_code == 403

    approved_seller = client.patch(
        f"/api/admin/sellers/{seller_id}?status=approved",
        headers=admin,
    )
    assert approved_seller.status_code == 200
    notifications = client.get("/api/seller/notifications", headers=seller_headers)
    assert any(item["kind"] == "seller_status" for item in notifications.json())

    created = client.post(
        "/api/seller/products",
        headers=seller_headers,
        json={
            "name": "Qora mayiz premium",
            "category": "Mayiz",
            "unit": "kg",
            "retail_price": 52000,
            "wholesale_price": 45000,
            "stock": 30,
            "description": "Tabiiy quritilgan qora mayiz",
        },
    )
    assert created.status_code == 200
    product_id = created.json()["id"]

    # New listings stay hidden until an administrator moderates them.
    public_before = client.get("/api/products")
    assert public_before.status_code == 200
    assert all(item["id"] != product_id for item in public_before.json())

    pending = client.get("/api/admin/listings?status=pending", headers=admin)
    assert pending.status_code == 200
    assert any(item["id"] == product_id for item in pending.json())

    moderated = client.patch(
        f"/api/admin/listings/{product_id}/moderation?status=approved",
        headers=admin,
    )
    assert moderated.status_code == 200

    public_after = client.get("/api/products")
    published = next(item for item in public_after.json() if item["id"] == product_id)
    assert published["seller"]["shop_name"] == "Baraka Mevalar"
    assert published["seller"]["verified"] is True
    notifications = client.get("/api/seller/notifications", headers=seller_headers)
    assert any(item["kind"] == "listing_approved" for item in notifications.json())
    unread = next(item for item in notifications.json() if not item["is_read"])
    marked = client.patch(
        f"/api/seller/notifications/{unread['id']}/read",
        headers=seller_headers,
    )
    assert marked.status_code == 200

    # A different approved seller cannot edit or hide another seller's listing.
    second = register_seller(client, "Zarafshon Market", "+998901110022")
    second_id = second["seller"]["id"]
    client.patch(
        f"/api/admin/sellers/{second_id}?status=approved",
        headers=admin,
    )
    second_headers = {"Authorization": f"Bearer {second['access_token']}"}

    foreign_product = client.put(
        f"/api/seller/products/{product_id}",
        headers=second_headers,
        json={
            "name": "O‘zgartirishga urinish",
            "category": "Mayiz",
            "unit": "kg",
            "retail_price": 1,
            "wholesale_price": 1,
            "stock": 1,
        },
    )
    assert foreign_product.status_code == 404

    hidden = client.delete(
        f"/api/seller/products/{product_id}",
        headers=second_headers,
    )
    assert hidden.status_code == 404

def test_checkout_splits_seller_order_and_allows_delivery_confirmation(client: TestClient):
    admin = admin_headers(client)
    registered = register_seller(client, "Mayiz Diyor", "+998901110033")
    seller_id = registered["seller"]["id"]
    seller_headers = {"Authorization": f"Bearer {registered['access_token']}"}

    client.patch(
        f"/api/admin/sellers/{seller_id}?status=approved",
        headers=admin,
    )
    created = client.post(
        "/api/seller/products",
        headers=seller_headers,
        json={
            "name": "Toza qora mayiz",
            "category": "Mayiz",
            "unit": "kg",
            "retail_price": 50000,
            "wholesale_price": 43000,
            "stock": 5,
        },
    )
    product_id = created.json()["id"]
    client.patch(
        f"/api/admin/listings/{product_id}/moderation?status=approved",
        headers=admin,
    )

    order_payload = {
        "customer_name": "Test Buyer",
        "phone": "+998901234567",
        "address": "Toshkent shahri, Chilonzor tumani, 12-uy",
        "price_type": "retail",
        "items": [
            {"product_id": product_id, "quantity": 2},
            {"product_id": product_id, "quantity": 4},
        ],
    }
    # Duplicate lines must be combined before checking stock.
    oversell = client.post("/api/orders", json=order_payload)
    assert oversell.status_code == 400
    assert "yetarli mahsulot" in oversell.json()["detail"]

    order_payload["items"] = [{"product_id": product_id, "quantity": 2.5}]
    placed = client.post("/api/orders", json=order_payload)
    assert placed.status_code == 200
    order_id = placed.json()["order_id"]
    assert placed.json()["payment_status"] == "not_connected"

    seller_orders = client.get("/api/seller/orders", headers=seller_headers)
    assert seller_orders.status_code == 200
    seller_order = seller_orders.json()[0]
    assert seller_order["order_id"] == order_id
    assert seller_order["items"][0]["quantity"] == 2.5

    for next_status in ["Qabul qilindi", "Tayyorlanmoqda", "Kuryerga berildi", "Yo‘lda", "Yetkazildi"]:
        changed = client.patch(
            f"/api/seller/orders/{seller_order['id']}?status={next_status}",
            headers=seller_headers,
        )
        assert changed.status_code == 200

    tracking_token = placed.json()["tracking_token"]
    assert len(tracking_token) >= 40
    tracked = client.get(
        f"/api/orders/{order_id}/track",
        headers={"X-Order-Tracking": tracking_token},
    )
    # A phone number and sequential order ID are not sufficient to reveal order details.
    denied = client.get(
        f"/api/orders/{order_id}/track",
        params={"phone": "+998901234567"},
    )
    assert denied.status_code == 404
    wrong_token = client.get(
        f"/api/orders/{order_id}/track",
        headers={"X-Order-Tracking": "not-the-secret-token"},
    )
    assert wrong_token.status_code == 404
    assert tracked.status_code == 200
    assert tracked.json()["seller_orders"][0]["status"] == "Yetkazildi"

    confirmed = client.post(
        f"/api/orders/{order_id}/confirm",
        headers={"X-Order-Tracking": tracking_token},
    )
    assert confirmed.status_code == 200
    assert confirmed.json()["status"] == "Xaridor tasdiqladi"

def test_buyer_account_receives_its_own_order_history(client: TestClient):
    admin = admin_headers(client)
    seller_data = register_seller(client, "Quritilgan meva savdosi", "+998901110044")
    seller_id = seller_data["seller"]["id"]
    seller_headers = {"Authorization": f"Bearer {seller_data['access_token']}"}
    client.patch(
        f"/api/admin/sellers/{seller_id}?status=approved",
        headers=admin,
    )
    created = client.post(
        "/api/seller/products",
        headers=seller_headers,
        json={
            "name": "Sariq mayiz saralangan",
            "category": "Mayiz",
            "unit": "kg",
            "retail_price": 48000,
            "wholesale_price": 42000,
            "stock": 20,
        },
    )
    product_id = created.json()["id"]
    client.patch(
        f"/api/admin/listings/{product_id}/moderation?status=approved",
        headers=admin,
    )

    registered = client.post(
        "/api/register",
        json={
            "full_name": "Buyer Test",
            "phone": "+998901234569",
            "password": "buyer-test-password",
        },
    )
    assert registered.status_code == 200
    buyer_token = registered.json()["access_token"]
    buyer_headers = {"Authorization": f"Bearer {buyer_token}"}

    placed = client.post(
        "/api/orders",
        headers=buyer_headers,
        json={
            "customer_name": "Buyer Test",
            "phone": "+998901234569",
            "address": "Toshkent shahri, Chilonzor tumani, Bunyodkor ko‘chasi, 15-uy",
            "region": "Toshkent shahri",
            "district": "Chilonzor tumani",
            "street": "Bunyodkor ko‘chasi",
            "house": "15",
            "apartment": "28",
            "landmark": "Metro bekati yonida",
            "delivery_method": "courier",
            "payment_method": "cash_on_delivery",
            "customer_note": "Kechki payt yetkazib bering",
            "price_type": "retail",
            "items": [{"product_id": product_id, "quantity": 1.5}],
        },
    )
    assert placed.status_code == 200
    order_id = placed.json()["order_id"]

    profile = client.get("/api/customer/me", headers=buyer_headers)
    assert profile.status_code == 200
    assert profile.json()["phone"] == "+998901234569"

    history = client.get("/api/customer/orders", headers=buyer_headers)
    assert history.status_code == 200
    assert len(history.json()) == 1
    order = history.json()[0]
    assert order["id"] == order_id
    assert order["region"] == "Toshkent shahri"
    assert order["district"] == "Chilonzor tumani"
    assert order["street"] == "Bunyodkor ko‘chasi"
    assert order["house"] == "15"
    assert order["apartment"] == "28"
    assert order["landmark"] == "Metro bekati yonida"
    assert order["delivery_method"] == "courier"
    assert order["payment_method"] == "cash_on_delivery"
    assert order["customer_note"] == "Kechki payt yetkazib bering"

    other_customer = client.post(
        "/api/register",
        json={
            "full_name": "Other Buyer",
            "phone": "+998901234570",
            "password": "other-buyer-password",
        },
    )
    other_headers = {"Authorization": f"Bearer {other_customer.json()['access_token']}"}
    other_history = client.get("/api/customer/orders", headers=other_headers)
    assert other_history.status_code == 200
    assert other_history.json() == []
    cannot_confirm_another_customers_order = client.post(
        f"/api/orders/{order_id}/confirm",
        headers=other_headers,
    )
    assert cannot_confirm_another_customers_order.status_code == 404

    unauthorized = client.get("/api/customer/orders")
    assert unauthorized.status_code == 401


def test_security_headers_and_customer_login_throttling(client: TestClient):
    response = client.get("/")
    assert response.status_code == 200
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["Content-Security-Policy"]

    for _ in range(6):
        failed = client.post(
            "/api/customer/login",
            json={"phone": "+998901234599", "password": "wrong-password"},
        )
        assert failed.status_code == 401
    blocked = client.post(
        "/api/customer/login",
        json={"phone": "+998901234599", "password": "wrong-password"},
    )
    assert blocked.status_code == 429


def test_admin_access_token_requires_admin_role(client: TestClient):
    admin = admin_headers(client)
    assert client.get("/api/admin/orders", headers=admin).status_code == 200
    seller = register_seller(client, "Xavfsiz Savdo", "+998901110055")
    seller_headers = {"Authorization": f"Bearer {seller['access_token']}"}
    denied = client.get("/api/admin/orders", headers=seller_headers)
    assert denied.status_code == 401


def test_image_upload_rejects_fake_image_signature(client: TestClient):
    admin = admin_headers(client)
    response = client.post(
        "/api/upload",
        headers=admin,
        files={"file": ("fake.jpg", b"<html>not an image</html>", "image/jpeg")},
    )
    assert response.status_code == 415
