"""
MEVORA Telegram shopping bot.

Run locally:  python bot.py
Required environment: TELEGRAM_BOT_TOKEN, MEVORA_API_URL, DATABASE_URL.
The bot uses Telegram long polling and stores user carts/sessions in the same
SQLAlchemy database as the MEVORA web application.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
from datetime import datetime
from typing import Any

import httpx
from dotenv import load_dotenv

load_dotenv()

from app.database import Base, SessionLocal, engine
from app.models import TelegramSession

TOKEN = os.getenv("TELEGRAM_BOT_TOKEN") or os.getenv("BOT_TOKEN")
API_BASE = os.getenv("MEVORA_API_URL", "http://127.0.0.1:8000").rstrip("/")
ADMIN_CHAT_ID = os.getenv("TELEGRAM_ADMIN_CHAT_ID", "").strip()
BOT_API = f"https://api.telegram.org/bot{TOKEN}" if TOKEN else ""

Base.metadata.create_all(bind=engine)

MAIN_KEYBOARD = {
    "keyboard": [
        [{"text": "🛍 Katalog"}, {"text": "🛒 Savat"}],
        [{"text": "📦 Buyurtmalarim"}, {"text": "ℹ️ Yordam"}],
    ],
    "resize_keyboard": True,
    "is_persistent": True,
}
CANCEL_KEYBOARD = {
    "keyboard": [[{"text": "✖️ Bekor qilish"}]],
    "resize_keyboard": True,
    "one_time_keyboard": True,
}
CHECKOUT_STATES = {
    "checkout_name", "checkout_phone", "checkout_region", "checkout_district",
    "checkout_street", "checkout_house", "checkout_apartment", "checkout_landmark",
    "checkout_delivery", "checkout_payment", "checkout_note",
}


def load_state(telegram_user_id: int, chat_id: int) -> tuple[dict[str, Any], str]:
    db = SessionLocal()
    try:
        row = db.query(TelegramSession).filter(
            TelegramSession.telegram_user_id == str(telegram_user_id)
        ).first()
        if row is None:
            row = TelegramSession(
                telegram_user_id=str(telegram_user_id),
                chat_id=str(chat_id),
                state="idle",
                data_json="{}",
            )
            db.add(row)
            db.commit()
        try:
            data = json.loads(row.data_json or "{}")
        except json.JSONDecodeError:
            data = {}
        return data, row.state
    finally:
        db.close()


def save_state(telegram_user_id: int, chat_id: int, data: dict[str, Any], state: str = "idle") -> None:
    db = SessionLocal()
    try:
        row = db.query(TelegramSession).filter(
            TelegramSession.telegram_user_id == str(telegram_user_id)
        ).first()
        if row is None:
            row = TelegramSession(
                telegram_user_id=str(telegram_user_id),
                chat_id=str(chat_id),
            )
            db.add(row)
        row.chat_id = str(chat_id)
        row.state = state
        row.data_json = json.dumps(data, ensure_ascii=False)
        row.updated_at = datetime.utcnow()
        db.commit()
    finally:
        db.close()


async def telegram(client: httpx.AsyncClient, method: str, payload: dict[str, Any]) -> Any:
    response = await client.post(f"{BOT_API}/{method}", json=payload)
    response.raise_for_status()
    data = response.json()
    if not data.get("ok"):
        raise RuntimeError(data.get("description", f"Telegram {method} xatoligi"))
    return data.get("result")


async def send_message(
    client: httpx.AsyncClient,
    chat_id: int,
    text: str,
    reply_markup: dict | None = MAIN_KEYBOARD,
) -> None:
    payload: dict[str, Any] = {"chat_id": chat_id, "text": text}
    if reply_markup:
        payload["reply_markup"] = reply_markup
    await telegram(client, "sendMessage", payload)


async def answer_callback(client: httpx.AsyncClient, callback_id: str, text: str = "") -> None:
    await telegram(
        client,
        "answerCallbackQuery",
        {"callback_query_id": callback_id, "text": text[:180]},
    )


async def api_request(
    client: httpx.AsyncClient,
    method: str,
    path: str,
    **kwargs: Any,
) -> Any:
    response = await client.request(method, f"{API_BASE}{path}", **kwargs)
    try:
        body = response.json()
    except ValueError:
        body = {}
    if response.is_error:
        raise RuntimeError(body.get("detail") or "MEVORA serverida xatolik yuz berdi")
    return body


def money(value: float | int) -> str:
    return f"{int(round(float(value))):,}".replace(",", " ") + " so‘m"


def product_markup(product: dict) -> dict:
    pid = int(product["id"])
    quantities = [0.5, 1, 2, 5] if product.get("unit") == "kg" else [1, 2, 5, 10]
    rows = []
    current = []
    for qty in quantities:
        suffix = " kg" if product.get("unit") == "kg" else " dona"
        current.append({
            "text": f"➕ {qty:g}{suffix}",
            "callback_data": f"add:{pid}:{qty:g}",
        })
        if len(current) == 2:
            rows.append(current)
            current = []
    if current:
        rows.append(current)
    rows.append([{"text": "🛒 Savatni ko‘rish", "callback_data": "main:cart"}])
    return {"inline_keyboard": rows}


async def send_catalog(
    client: httpx.AsyncClient,
    chat_id: int,
    category: str | None = None,
    page: int = 0,
) -> None:
    products = await api_request(client, "GET", "/api/products")
    if category:
        products = [p for p in products if p.get("category") == category]
    products.sort(key=lambda item: (item.get("category", ""), item.get("name", "")))
    if not products:
        await send_message(client, chat_id, "Bu kategoriyada hozircha mahsulot yo‘q.")
        return

    page_size = 8
    page_count = (len(products) + page_size - 1) // page_size
    page = max(0, min(page, page_count - 1))
    selected = products[page * page_size:(page + 1) * page_size]
    rows = []
    for item in selected:
        unit = "kg" if item.get("unit") == "kg" else "dona"
        name = str(item.get("name", "Mahsulot"))[:42]
        rows.append([{
            "text": f"{name} · {money(item.get('retail_price', 0))}/{unit}",
            "callback_data": f"product:{int(item['id'])}",
        }])
    nav = []
    if page > 0:
        nav.append({"text": "⬅️ Oldingi", "callback_data": f"catalog:{page - 1}"})
    if page + 1 < page_count:
        nav.append({"text": "Keyingi ➡️", "callback_data": f"catalog:{page + 1}"})
    if nav:
        rows.append(nav)
    rows.append([{"text": "🛒 Savat", "callback_data": "main:cart"}])
    heading = f"🛍 MEVORA katalogi ({len(products)} ta mahsulot)"
    if category:
        heading += f"\nKategoriya: {category}"
    heading += f"\nSahifa {page + 1}/{page_count}. Mahsulotni tanlang:"
    await send_message(client, chat_id, heading, {"inline_keyboard": rows})


async def send_categories(client: httpx.AsyncClient, chat_id: int) -> None:
    products = await api_request(client, "GET", "/api/products")
    categories = sorted({str(p.get("category", "Boshqa")) for p in products})
    rows = [[{"text": "Barcha mahsulotlar", "callback_data": "category:all"}]]
    rows.extend([[{"text": category, "callback_data": "category:" + category}] for category in categories])
    rows.append([{"text": "🛒 Savat", "callback_data": "main:cart"}])
    await send_message(
        client,
        chat_id,
        f"MEVORA’da {len(products)} ta mahsulot mavjud. Kerakli bo‘limni tanlang:",
        {"inline_keyboard": rows},
    )


async def show_product(client: httpx.AsyncClient, chat_id: int, product_id: int) -> None:
    products = await api_request(client, "GET", "/api/products")
    item = next((p for p in products if int(p["id"]) == product_id), None)
    if not item:
        await send_message(client, chat_id, "Mahsulot topilmadi yoki katalogdan olib tashlangan.")
        return
    unit = "kg" if item.get("unit") == "kg" else "dona"
    seller = item.get("seller") or {}
    seller_name = seller.get("shop_name") or "MEVORA namunaviy katalogi"
    text = (
        f"{item.get('name')}\n"
        f"Kategoriya: {item.get('category')}\n"
        f"Chakana narx: {money(item.get('retail_price', 0))}/{unit}\n"
        f"Ulgurji narx: {money(item.get('wholesale_price', 0))}/{unit}\n"
        f"Mavjud: {item.get('stock', 0)} {unit}\n"
        f"Sotuvchi: {seller_name}\n"
        f"{item.get('description', '')}\n\n"
        "Kerakli miqdorni tanlang:"
    )
    image = str(item.get("image") or "")
    if image:
        photo_url = image if image.startswith("http") else API_BASE + image
        try:
            await telegram(client, "sendPhoto", {
                "chat_id": chat_id,
                "photo": photo_url,
                "caption": text[:1000],
                "reply_markup": product_markup(item),
            })
            return
        except Exception:
            pass
    await send_message(client, chat_id, text, product_markup(item))


async def show_cart(
    client: httpx.AsyncClient,
    chat_id: int,
    data: dict[str, Any],
    telegram_user_id: int | None = None,
) -> None:
    products = await api_request(client, "GET", "/api/products")
    by_id = {str(p["id"]): p for p in products}
    cart = data.get("cart", {})
    lines = []
    total = 0.0
    rows = []
    valid_cart = {}
    price_type = data.get("price_type", "retail")
    for product_id, raw_qty in cart.items():
        item = by_id.get(str(product_id))
        if not item:
            continue
        quantity = float(raw_qty)
        if quantity <= 0:
            continue
        valid_cart[str(product_id)] = quantity
        unit = "kg" if item.get("unit") == "kg" else "dona"
        price = float(item.get("wholesale_price" if price_type == "wholesale" else "retail_price", 0))
        amount = price * quantity
        total += amount
        lines.append(
            f"• {item.get('name')}: {quantity:g} {unit} × {money(price)} = {money(amount)}"
        )
        rows.append([
            {"text": "−", "callback_data": f"cart:minus:{product_id}"},
            {"text": f"{str(item.get('name', 'Mahsulot'))[:18]} · {quantity:g} {unit}", "callback_data": f"product:{product_id}"},
            {"text": "+", "callback_data": f"cart:plus:{product_id}"},
        ])
        rows.append([{"text": f"🗑 {str(item.get('name', 'O‘chirish'))[:24]} ni olib tashlash", "callback_data": f"cart:remove:{product_id}"}])
    data["cart"] = valid_cart
    save_state(int(telegram_user_id or chat_id), int(chat_id), data, "idle")
    if not lines:
        await send_message(client, chat_id, "🛒 Savatingiz bo‘sh. Katalogdan mahsulot tanlang.")
        return
    rows.insert(0, [
        {"text": ("✓ " if price_type == "retail" else "") + "Chakana", "callback_data": "price:retail"},
        {"text": ("✓ " if price_type == "wholesale" else "") + "Ulgurji", "callback_data": "price:wholesale"},
    ])
    rows.append([{"text": "✅ Buyurtmani rasmiylashtirish", "callback_data": "checkout"}])
    rows.append([{"text": "🛍 Katalogga qaytish", "callback_data": "main:catalog"}])
    text = "🛒 SAVATINGIZ\n\n" + "\n".join(lines) + f"\n\nJami ({'ulgurji' if price_type == 'wholesale' else 'chakana'}): {money(total)}"
    await send_message(client, chat_id, text, {"inline_keyboard": rows})


async def show_orders(client: httpx.AsyncClient, chat_id: int, data: dict[str, Any]) -> None:
    orders = data.get("orders", [])
    if not orders:
        await send_message(client, chat_id, "Siz hali bot orqali buyurtma bermagansiz.")
        return
    rows = []
    lines = ["📦 BUYURTMALAR TARIXI"]
    for entry in orders[-10:][::-1]:
        lines.append(f"• Buyurtma #{entry['id']} · {money(entry.get('total', 0))}")
        rows.append([{"text": f"🔎 #{entry['id']} holatini ko‘rish", "callback_data": f"track:{entry['id']}"}])
    await send_message(client, chat_id, "\n".join(lines), {"inline_keyboard": rows})


async def start_checkout(client: httpx.AsyncClient, chat_id: int, data: dict[str, Any], telegram_user_id: int) -> None:
    if not data.get("cart"):
        await send_message(client, chat_id, "Savat bo‘sh. Avval mahsulot tanlang.")
        return
    data["checkout"] = {}
    save_state(telegram_user_id, chat_id, data, "checkout_name")
    await send_message(client, chat_id, "Buyurtma uchun ism-familiyangizni kiriting:", CANCEL_KEYBOARD)


async def process_checkout_text(
    client: httpx.AsyncClient,
    chat_id: int,
    telegram_user_id: int,
    text: str,
    data: dict[str, Any],
    state: str,
) -> None:
    checkout = data.setdefault("checkout", {})
    value = text.strip()

    prompts = {
        "checkout_name": "Ism-familiyangizni kiriting:",
        "checkout_phone": "Telefon raqamingizni kiriting. Masalan: +998901234567",
        "checkout_region": "Viloyat yoki shaharni kiriting:",
        "checkout_district": "Tuman yoki shahar nomini kiriting:",
        "checkout_street": "Ko‘cha, mahalla yoki massiv nomini kiriting:",
        "checkout_house": "Uy yoki bino raqamini kiriting:",
        "checkout_apartment": "Xonadon/ofis raqamini kiriting. Bo‘lmasa — yuboring:",
        "checkout_landmark": "Mo‘ljalni kiriting. Bo‘lmasa — yuboring:",
        "checkout_delivery": "Yetkazish usulini tanlang:\n1 — manzilga kuryer\n2 — sotuvchi bilan kelishib olib ketish",
        "checkout_payment": "To‘lov usulini tanlang:\n1 — yetkazilganda naqd (sotuvchi tasdiqlaydi)\n2 — sotuvchi bilan kelishish",
        "checkout_note": "Qo‘shimcha izoh kiriting. Izoh bo‘lmasa — yuboring:",
    }

    if state == "checkout_name":
        if len(value) < 2:
            await send_message(client, chat_id, prompts[state], CANCEL_KEYBOARD)
            return
        checkout["customer_name"] = value[:120]
        next_state = "checkout_phone"
    elif state == "checkout_phone":
        digits = re.sub(r"\D", "", value)
        if len(digits) < 9 or len(digits) > 13:
            await send_message(client, chat_id, "Telefon raqam noto‘g‘ri. +998 bilan qayta kiriting:", CANCEL_KEYBOARD)
            return
        checkout["phone"] = value[:20]
        next_state = "checkout_region"
    elif state == "checkout_region":
        if len(value) < 2:
            await send_message(client, chat_id, prompts[state], CANCEL_KEYBOARD)
            return
        checkout["region"] = value[:80]
        next_state = "checkout_district"
    elif state == "checkout_district":
        if len(value) < 2:
            await send_message(client, chat_id, prompts[state], CANCEL_KEYBOARD)
            return
        checkout["district"] = value[:80]
        next_state = "checkout_street"
    elif state == "checkout_street":
        if len(value) < 3:
            await send_message(client, chat_id, prompts[state], CANCEL_KEYBOARD)
            return
        checkout["street"] = value[:200]
        next_state = "checkout_house"
    elif state == "checkout_house":
        if not value:
            await send_message(client, chat_id, prompts[state], CANCEL_KEYBOARD)
            return
        checkout["house"] = value[:40]
        next_state = "checkout_apartment"
    elif state == "checkout_apartment":
        checkout["apartment"] = "" if value == "-" else value[:40]
        next_state = "checkout_landmark"
    elif state == "checkout_landmark":
        checkout["landmark"] = "" if value == "-" else value[:160]
        next_state = "checkout_delivery"
    elif state == "checkout_delivery":
        if value not in {"1", "2"}:
            await send_message(client, chat_id, prompts[state], CANCEL_KEYBOARD)
            return
        checkout["delivery_method"] = "courier" if value == "1" else "self_pickup"
        next_state = "checkout_payment"
    elif state == "checkout_payment":
        if value not in {"1", "2"}:
            await send_message(client, chat_id, prompts[state], CANCEL_KEYBOARD)
            return
        checkout["payment_method"] = "cash_on_delivery" if value == "1" else "seller_agreement"
        next_state = "checkout_note"
    elif state == "checkout_note":
        checkout["customer_note"] = "" if value == "-" else value[:1000]
        address_parts = [
            checkout["region"],
            checkout["district"],
            checkout["street"],
            "Uy " + checkout["house"],
            ("Xonadon " + checkout["apartment"]) if checkout.get("apartment") else "",
            ("Mo‘ljal: " + checkout["landmark"]) if checkout.get("landmark") else "",
        ]
        payload = {
            "customer_name": checkout["customer_name"],
            "phone": checkout["phone"],
            "address": ", ".join(part for part in address_parts if part),
            "region": checkout["region"],
            "district": checkout["district"],
            "street": checkout["street"],
            "house": checkout["house"],
            "apartment": checkout.get("apartment", ""),
            "landmark": checkout.get("landmark", ""),
            "delivery_method": checkout["delivery_method"],
            "payment_method": checkout["payment_method"],
            "customer_note": checkout["customer_note"],
            "price_type": data.get("price_type", "retail"),
            "items": [
                {"product_id": int(product_id), "quantity": float(quantity)}
                for product_id, quantity in data.get("cart", {}).items()
            ],
        }
        try:
            result = await api_request(client, "POST", "/api/orders", json=payload)
        except Exception as error:
            save_state(telegram_user_id, chat_id, data, "idle")
            await send_message(client, chat_id, f"Buyurtma yuborilmadi: {error}\nSavat saqlab qolindi. Qayta urinib ko‘ring.")
            return

        orders = data.setdefault("orders", [])
        orders.append({
            "id": result["order_id"],
            "total": result["total"],
            "tracking_token": result["tracking_token"],
        })
        data["cart"] = {}
        data["checkout"] = {}
        save_state(telegram_user_id, chat_id, data, "idle")
        await send_message(
            client,
            chat_id,
            f"✅ Buyurtmangiz qabul qilindi!\nBuyurtma raqami: #{result['order_id']}\nJami: {money(result['total'])}\n\n{result.get('message', '')}\n\nBuyurtma holatini “Buyurtmalarim” bo‘limidan kuzatishingiz mumkin.",
            MAIN_KEYBOARD,
        )
        return
    else:
        save_state(telegram_user_id, chat_id, data, "idle")
        await send_message(client, chat_id, "Buyurtma bosqichi tugadi. Qayta boshlash uchun savatni oching.")
        return

    save_state(telegram_user_id, chat_id, data, next_state)
    await send_message(client, chat_id, prompts[next_state], CANCEL_KEYBOARD)


async def process_callback(
    client: httpx.AsyncClient,
    callback: dict[str, Any],
) -> None:
    callback_id = callback["id"]
    message = callback.get("message") or {}
    chat_id = int((message.get("chat") or {}).get("id", 0))
    user_id = int((callback.get("from") or {}).get("id", chat_id))
    payload = str(callback.get("data", ""))
    data, state = load_state(user_id, chat_id)

    try:
        if payload == "main:catalog":
            await answer_callback(client, callback_id)
            await send_categories(client, chat_id)
        elif payload == "main:cart":
            await answer_callback(client, callback_id)
            await show_cart(client, chat_id, data, user_id)
        elif payload.startswith("category:"):
            await answer_callback(client, callback_id)
            category = payload.split(":", 1)[1]
            await send_catalog(client, chat_id, None if category == "all" else category)
        elif payload.startswith("catalog:"):
            await answer_callback(client, callback_id)
            await send_catalog(client, chat_id, page=int(payload.split(":", 1)[1]))
        elif payload.startswith("product:"):
            await answer_callback(client, callback_id)
            await show_product(client, chat_id, int(payload.split(":", 1)[1]))
        elif payload.startswith("add:"):
            _, product_id, raw_qty = payload.split(":", 2)
            qty = float(raw_qty)
            products = await api_request(client, "GET", "/api/products")
            product = next((item for item in products if str(item["id"]) == product_id), None)
            if not product or qty <= 0:
                await answer_callback(client, callback_id, "Mahsulot topilmadi")
                return
            if product.get("unit") == "dona" and not qty.is_integer():
                await answer_callback(client, callback_id, "Dona mahsulot butun miqdorda olinadi")
                return
            cart = data.setdefault("cart", {})
            new_quantity = float(cart.get(product_id, 0)) + qty
            if new_quantity > float(product.get("stock", 0)):
                await answer_callback(client, callback_id, "Omborda yetarli mahsulot yo‘q")
                return
            cart[product_id] = new_quantity
            save_state(user_id, chat_id, data, "idle")
            await answer_callback(client, callback_id, "Savatga qo‘shildi")
            await send_message(client, chat_id, "✅ Mahsulot savatga qo‘shildi.", MAIN_KEYBOARD)
        elif payload.startswith("price:"):
            data["price_type"] = payload.split(":", 1)[1]
            save_state(user_id, chat_id, data, "idle")
            await answer_callback(client, callback_id, "Narx turi yangilandi")
            await show_cart(client, chat_id, data, user_id)
        elif payload.startswith("cart:"):
            _, action, product_id = payload.split(":", 2)
            products = await api_request(client, "GET", "/api/products")
            item = next((p for p in products if str(p["id"]) == product_id), None)
            cart = data.setdefault("cart", {})
            if action == "remove":
                cart.pop(product_id, None)
            elif item:
                step = 0.5 if item.get("unit") == "kg" else 1
                current = float(cart.get(product_id, 0))
                if action == "plus":
                    next_quantity = current + step
                    if item.get("unit") == "dona" and not next_quantity.is_integer():
                        next_quantity = float(round(next_quantity))
                    if next_quantity > float(item.get("stock", 0)):
                        await answer_callback(client, callback_id, "Omborda yetarli mahsulot yo‘q")
                        return
                    cart[product_id] = next_quantity
                elif action == "minus":
                    current -= step
                    if current <= 0:
                        cart.pop(product_id, None)
                    else:
                        cart[product_id] = current
            save_state(user_id, chat_id, data, "idle")
            await answer_callback(client, callback_id, "Savat yangilandi")
            await show_cart(client, chat_id, data, user_id)
        elif payload == "checkout":
            await answer_callback(client, callback_id)
            await start_checkout(client, chat_id, data, user_id)
        elif payload.startswith("track:"):
            order_id = int(payload.split(":", 1)[1])
            entry = next((item for item in data.get("orders", []) if int(item["id"]) == order_id), None)
            if not entry:
                await answer_callback(client, callback_id, "Buyurtma topilmadi")
                return
            if not entry.get("tracking_token"):
                await answer_callback(client, callback_id, "Bu eski buyurtmada xavfsiz kuzatuv kodi yo‘q.")
                return
            result = await api_request(
                client,
                "GET",
                f"/api/orders/{order_id}/track",
                headers={"X-Order-Tracking": entry["tracking_token"]},
            )
            statuses = result.get("seller_orders") or []
            details = "\n".join(f"• {item['seller']}: {item['status']}" for item in statuses)
            text = f"Buyurtma #{order_id}\nHolati: {result['status']}\nJami: {money(result['total'])}"
            if details:
                text += "\n" + details
            await answer_callback(client, callback_id)
            markup = None
            if result.get("status") == "Yetkazildi":
                markup = {"inline_keyboard": [[
                    {"text": "✅ Mahsulotni oldim", "callback_data": f"confirm:{order_id}"}
                ]]}
            await send_message(client, chat_id, text, markup)
        elif payload.startswith("confirm:"):
            order_id = int(payload.split(":", 1)[1])
            entry = next((item for item in data.get("orders", []) if int(item["id"]) == order_id), None)
            if not entry:
                await answer_callback(client, callback_id, "Buyurtma topilmadi")
                return
            if not entry.get("tracking_token"):
                await answer_callback(client, callback_id, "Bu eski buyurtmada xavfsiz tasdiqlash kodi yo‘q.")
                return
            result = await api_request(
                client,
                "POST",
                f"/api/orders/{order_id}/confirm",
                headers={"X-Order-Tracking": entry["tracking_token"]},
            )
            await answer_callback(client, callback_id, "Qabul qilinganligi belgilandi")
            await send_message(client, chat_id, f"✅ Buyurtma #{order_id} qabul qilingan deb belgilandi. {result.get('message', '')}")
        else:
            await answer_callback(client, callback_id, "Bu amal topilmadi")
    except Exception as error:
        await answer_callback(client, callback_id, str(error)[:150])
        await send_message(client, chat_id, f"Xatolik: {error}")


async def process_message(client: httpx.AsyncClient, message: dict[str, Any]) -> None:
    chat_id = int((message.get("chat") or {}).get("id", 0))
    user_id = int((message.get("from") or {}).get("id", chat_id))
    text = str(message.get("text") or "").strip()
    if not chat_id:
        return
    data, state = load_state(user_id, chat_id)

    if text in {"/start", "/start@mevora"}:
        save_state(user_id, chat_id, data, "idle")
        first_name = (message.get("from") or {}).get("first_name") or "do‘stimiz"
        await send_message(
            client,
            chat_id,
            f"Assalomu alaykum, {first_name}! 🌿\n\nMEVORA — quritilgan mevalar va yong‘oqlar marketplace’i. Katalogni ko‘ring, mahsulotni kg yoki dona bo‘yicha savatga qo‘shing va buyurtma bering.",
        )
        return
    if text == "/myid":
        await send_message(client, chat_id, f"Telegram chat ID: {chat_id}")
        return
    if text in {"/cancel", "✖️ Bekor qilish"}:
        save_state(user_id, chat_id, data, "idle")
        await send_message(client, chat_id, "Buyurtma rasmiylashtirish bekor qilindi. Savatingiz saqlanib qoldi.")
        return
    if state in CHECKOUT_STATES:
        await process_checkout_text(client, chat_id, user_id, text, data, state)
        return
    if text in {"🛍 Katalog", "/catalog"}:
        await send_categories(client, chat_id)
    elif text in {"🛒 Savat", "/cart"}:
        await show_cart(client, chat_id, data, user_id)
    elif text in {"📦 Buyurtmalarim", "/orders"}:
        await show_orders(client, chat_id, data)
    elif text in {"ℹ️ Yordam", "/help"}:
        await send_message(
            client,
            chat_id,
            "Yordam:\n/catalog — mahsulotlar katalogi\n/cart — savat\n/orders — bot orqali berilgan buyurtmalar\n/cancel — joriy amalni bekor qilish\n/myid — Telegram chat ID\n\nBuyurtma uchun ism, telefon va yetkazish manzili so‘raladi.",
        )
    else:
        await send_message(client, chat_id, "Menyudan kerakli bo‘limni tanlang yoki /start buyrug‘ini yuboring.")


async def main() -> None:
    if not TOKEN:
        raise SystemExit(
            "TELEGRAM_BOT_TOKEN topilmadi. .env fayliga TELEGRAM_BOT_TOKEN=BOT_TOKENINGIZ yozing."
        )
    timeout = httpx.Timeout(45.0, connect=15.0)
    offset: int | None = None
    async with httpx.AsyncClient(timeout=timeout) as client:
        await telegram(client, "deleteWebhook", {"drop_pending_updates": False})
        me = await telegram(client, "getMe", {})
        print(f"MEVORA bot ishga tushdi: @{me.get('username')}")
        while True:
            try:
                params: dict[str, Any] = {
                    "timeout": 30,
                    "allowed_updates": ["message", "callback_query"],
                }
                if offset is not None:
                    params["offset"] = offset
                updates = await telegram(client, "getUpdates", params)
                for update in updates:
                    offset = int(update["update_id"]) + 1
                    try:
                        if "callback_query" in update:
                            await process_callback(client, update["callback_query"])
                        elif "message" in update:
                            await process_message(client, update["message"])
                    except Exception as error:
                        print(f"Update {update.get('update_id')} xatoligi ({type(error).__name__})")
            except (httpx.HTTPError, RuntimeError) as error:
                print(f"Telegram/API ulanish xatoligi ({type(error).__name__}); qayta uriniladi")
                await asyncio.sleep(3)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("MEVORA bot to‘xtatildi.")
