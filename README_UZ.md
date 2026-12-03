# MEVORA — ishlaydigan MVP

Bu loyiha MEVORA quritilgan mevalar marketplace platformasining MVP versiyasi:
- Mahsulotlar katalogi va qidiruv
- Sotuvchi ro‘yxatdan o‘tishi, kirishi va alohida kabineti
- Admin tomonidan sotuvchi do‘konini tasdiqlash / rad etish
- Sotuvchi o‘z mahsulot e’lonlarini boshqarishi
- Har bir yangi yoki tahrirlangan e’lon admin moderatsiyasidan o‘tishi
- Admin panelida sotuvchilar va kutilayotgan e’lonlarni boshqarish
- Kg yoki dona/paket bo‘yicha miqdor tanlash
- Savat va buyurtma yuborish
- Admin login
- Admin panelda mahsulot qo‘shish, tahrirlash, o‘chirish va narxlarni boshqarish
- Buyurtmalarni ko‘rish va holatini o‘zgartirish
- Ma’lumotlar SQLite bazasida saqlanadi

## 1. Windows kompyuterda ishga tushirish

1. ZIP faylni oching.
2. `MEVORA_fullstack_mvp` papkasiga kiring.
3. Papka ichidagi manzil qatoriga `cmd` yozib Enter bosing.
4. Quyidagi buyruqlarni bittadan kiriting:

```bat
py -m venv venv
venv\Scripts\activate
py -m pip install -r requirements.txt
copy .env.example .env
```

5. `.env` faylini Notepad bilan oching. `ADMIN_PASSWORD` qiymatini o‘zingizga tegishli kuchli parolga almashtiring. `SECRET_KEY` uchun uzun tasodifiy matn yozing.
6. Serverni ishga tushiring:

```bat
py -m uvicorn app.main:app --reload
```

7. Brauzerda `http://127.0.0.1:8000` ni oching.
8. Xaridorlar sayti: `http://127.0.0.1:8000`
9. Sotuvchi kabineti: `http://127.0.0.1:8000/seller`
10. Admin panel: Render'da `.env` / Environment ichidagi `ADMIN_PATH` maxfiy yo‘li orqali ochiladi. Lokal rejimda ham `ADMIN_PATH` qiymatini sozlang.

Standart login nomi `.env` ichidagi `ADMIN_USERNAME`, standart parol esa siz o‘zgartirgan `ADMIN_PASSWORD`.

## Muhim
- Sotuvchi arizasi dastlab `pending` holatida bo‘ladi. Admin do‘konni `approved` qilgandan keyingina sotuvchi mahsulot joylay oladi.
- Sotuvchi joylagan mahsulot `pending` moderatsiyada turadi; admin tasdiqlagandan keyin ommaviy katalogda ko‘rinadi.
- Eski SQLite / PostgreSQL bazalari uchun `seller_id` va `approval_status` ustunlari dastur ishga tushganda moslik migratsiyasi orqali qo‘shiladi. Mavjud mahsulotlar saqlanadi.
- Bu hali to‘liq production marketplace emas. Internetga chiqarishdan oldin HTTPS, kuchli maxfiy kalit, PostgreSQL backup, rate limit, audit log, monitoring va xavfsizlik tekshiruvi kerak.
- Rasmlar hozircha `static/uploads/` papkasiga yuklanadi.
- Buyurtma yuborilganda hozircha onlayn to‘lov yoki yetkazib berish xizmati ulanmagan.
- Demo mahsulotlar va narxlar namuna sifatida kiritilgan; haqiqiy bozor narxlari emas.

## Sotuvchi API
- `POST /api/seller/register` — do‘kon arizasi yuborish.
- `POST /api/seller/login` — sotuvchi sifatida kirish.
- `GET /api/seller/me` — do‘kon ma’lumotlari.
- `GET /api/seller/products` — o‘z e’lonlarini ko‘rish.
- `POST /api/seller/products` — yangi e’lon yuborish (tasdiqlangan sotuvchi).
- `PUT /api/seller/products/{id}` — o‘z e’lonini tahrirlash; qayta moderatsiyaga yuboriladi.
- `DELETE /api/seller/products/{id}` — e’lonni yashirish.
- `POST /api/seller/upload` — mahsulot rasmi yuklash (5 MB gacha).
- `GET /api/seller/notifications` — avtomatik bildirishnomalarni olish.
- `PATCH /api/seller/notifications/{id}/read` — bildirishnomani o‘qilgan deb belgilash.

## Admin moderatsiya API
- `GET /api/admin/sellers` — sotuvchilar ro‘yxati.
- `PATCH /api/admin/sellers/{id}?status=approved` — do‘konni tasdiqlash (yoki rejected / suspended).
- `GET /api/admin/listings?status=pending` — kutilayotgan e’lonlar.
- `PATCH /api/admin/listings/{id}/moderation?status=approved` — e’lonni tasdiqlash (yoki rejected).

## Hozircha ulanmagan xizmatlar
- Telegram / SMS xabarnomalari; hozircha sotuvchi kabinetida avtomatik ichki bildirishnomalar ishlaydi.
- Onlayn to‘lov, escrow yoki split-payment.
- Ko‘p sotuvchili savatni alohida sotuvchi buyurtmalariga ajratish.
- Avtomatik reyting va chegirma algoritmlari.
