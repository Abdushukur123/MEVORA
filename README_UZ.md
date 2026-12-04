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

## Xarid qilish (sayt)
1. Katalogdan mahsulot tanlang.
2. Miqdorni kiriting: kg mahsulotlar kasrli miqdorni (masalan, 0.5 kg), dona mahsulotlar butun miqdorni qabul qiladi.
3. “Savatga qo‘shish” tugmasini bosing.
4. Savatdagi chakana yoki ulgurji narx turini tanlang.
5. Ism, telefon va to‘liq yetkazish manzilini kiriting, so‘ng buyurtma yuboring.
6. Buyurtma raqami va telefon orqali yetkazish holatini tekshirish mumkin.

Buyurtma yaratilganda ombor qoldig‘i band qilinadi. Bir nechta sotuvchidan mahsulot tanlansa, har bir sotuvchiga alohida ichki buyurtma yaratiladi. Xaridor pulini platformada ushlab turish/escrow hozircha ulanmagan; sayt bu to‘lov amalga oshdi deb ko‘rsatmaydi.

## Telegram xarid boti
Bot xaridorga katalog, kategoriya, mahsulot tafsiloti, kg/dona miqdori, savat, checkout, buyurtma tarixi va buyurtmani kuzatishni beradi.

### Kompyuterda ishga tushirish
1. Python virtual muhitini yoqing va paketlarni o‘rnating:
```bat
py -m pip install -r requirements.txt
```
2. `.env.example` nusxasini `.env` nomi bilan saqlang.
3. Telegram'da BotFather orqali bot ochib, tokenni faqat kompyuteringizdagi `.env` faylida quyidagiga qo‘ying:
```env
TELEGRAM_BOT_TOKEN=BotFather_bergan_token
MEVORA_API_URL=http://127.0.0.1:8000
```
4. Birinchi terminalda saytni ishga tushiring:
```bat
py -m uvicorn app.main:app --reload
```
5. Ikkinchi terminalda botni ishga tushiring:
```bat
py bot.py
```
6. Telegram'da botni ochib `/start` yuboring.

### Render'da botni 24/7 ishlatish
- Render'da alohida **Background Worker** yarating; shu GitHub repozitoriy va bot kodi joylashgan branch'ni tanlang.
- Build command: `pip install -r requirements.txt`
- Start command: `python bot.py`
- Worker Environment Variables: `TELEGRAM_BOT_TOKEN`, `MEVORA_API_URL` (saytning ommaviy HTTPS manzili), va web xizmati bilan bir xil `DATABASE_URL` (PostgreSQL).
- Agar sayt buyurtmalarini Telegram admin chatiga yuborish kerak bo‘lsa, web service Environment Variables ichida ham `TELEGRAM_BOT_TOKEN` va `TELEGRAM_ADMIN_CHAT_ID` ni kiriting. Botda `/myid` yuborib chat ID ni ko‘rish mumkin.
- Tokenni GitHub kodiga joylamang va chatga yubormang. Faqat Render Environment yoki lokal `.env` ichida saqlang.
- Bot ishlashi uchun Background Worker doimiy ishlab turishi, sayt va worker bir xil PostgreSQL bazasidan foydalanishi kerak.

## Buyurtma va to‘lov holati
Sotuvchilar faqat o‘zlariga tegishli buyurtma qismini ko‘radi va holatini yangilaydi. Xaridor barcha sotuvchilar “Yetkazildi” belgilaganidan keyin qabul qilinganini tasdiqlashi mumkin. Bu tasdiq pul sotuvchiga o‘tkazildi degani emas. Haqiqiy escrow/split-payment uchun mos to‘lov provayderi va qonuniy hisob-kitob modeli ulanmaguncha pul ushlab turish va avtomatik payout faollashtirilmaydi.

## Xaridor kabineti
- Saytdagi `/buyer` manzilda xaridor ro‘yxatdan o‘tadi yoki telefon/parol bilan kiradi.
- Kabinetda faqat shu xaridor akkauntiga tegishli buyurtmalar tarixi ko‘rsatiladi.
- Xaridordan ism-familiya, telefon, viloyat/shahar, tuman, ko‘cha/mahalla, uy raqami, ixtiyoriy xonadon va mo‘ljal, yetkazish usuli, to‘lov bo‘yicha kelishuv hamda qo‘shimcha izoh olinadi.
- Ro‘yxatdan o‘tgan xaridor checkout'da o‘z ism va telefonini avtomatik to‘ldiradi; akkauntsiz buyurtma ham mumkin, lekin u shaxsiy kabinet tarixiga bog‘lanmaydi.
- Telefon SMS orqali tasdiqlanmaydi, chunki SMS provayder ulanmagan. To‘g‘ri raqam kiritilishi xaridor zimmasida.
- Karta to‘lovi ulanmagan; to‘lov holati alohida ravishda “ulanmagan” deb qaytariladi.

Eski ma’lumotlar bazalariga buyurtma uchun yangi xaridor/manzil ustunlari avtomatik qo‘shiladi; mavjud buyurtmalar o‘chirib yuborilmaydi.


## Xavfsizlik qatlamlari

- Admin JWT tokenida alohida `admin` roli tekshiriladi; admin paroli taqqoslanishi constant-time usulda bajariladi.
- Admin, xaridor va sotuvchi kirish urinishlari hamda ro‘yxatdan o‘tishlar IP/akkaunt bo‘yicha vaqtinchalik cheklanadi. Cheklov yozuvlarida xom IP yoki telefon raqami emas, SHA-256 fingerprint saqlanadi; 48 soatdan eski urinishlar keyingi so‘rovda tozalanadi.
- Buyurtma kuzatuvi ketma-ket buyurtma raqami va telefon bilan ochilmaydi. Buyurtma yaratilganda tasodifiy maxfiy kod beriladi; bazada uning xeshi saqlanadi, veb va Telegram mijozlari kodni `X-Order-Tracking` headerida yuboradi. Xaridor akkaunti esa faqat o‘z buyurtmalariga kira oladi.
- Ombor qoldig‘i ma’lumotlar bazasida shartli atomar kamaytiriladi; parallel buyurtmalar bir xil qoldiqni ortiqcha sotib yubormasligi uchun qo‘shimcha tekshiruv bor.
- Mahsulot rasmlari 5 MB bilan cheklanadi, kengaytma bilan birga fayl imzosi ham tekshiriladi.
- Xavfsizlik response headerlari, clickjacking himoyasi, HTTPS uchun HSTS va API/shaxsiy sahifalar uchun no-cache siyosati qo‘llanadi.
- Xaridor va sotuvchi JWT tokenlari `sessionStorage` da saqlanadi, brauzer doimiy `localStorage` ida emas.

**Muhim cheklovlar:** hech bir web-ilova uchun “100% yoki mukammal xavfsizlik” kafolatlanmaydi. Hozirgi HTML sahifalarda eski inline JavaScript borligi sabab CSP `unsafe-inline` ni ham ruxsat qiladi; keyingi kuchaytirish bosqichida skriptlarni alohida fayllarga yoki nonce asosidagi qat’iy CSP ga o‘tkazish kerak. Telefon/SMS OTP, WAF, tashqi Redis rate-limit, to‘lov provayderi, escrow va avtomatik payout hali ulanmagan. Ishga tushirishdan oldin kuchli `SECRET_KEY`, noyob admin paroli, PostgreSQL backup va Render Environment sozlamalarini tekshiring. Eski guest buyurtmalarida maxfiy tracking kodi bo‘lmasa, ular yangi token usulida kuzatilmaydi; xaridor akkauntiga bog‘langan buyurtmalar kabinetda ko‘rinadi.
