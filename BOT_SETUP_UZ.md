# MEVORA Telegram bot — o‘rnatish va ishga tushirish

## 1. Token olish
1. Telegram'da rasmiy **@BotFather** botini oching.
2. `/newbot` yuboring va ko‘rsatmalarga amal qiling.
3. BotFather bergan tokenni maxfiy saqlang. Tokenni GitHub'ga yoki chatga yubormang.

## 2. Windows kompyuterda ishga tushirish
Loyiha papkasini ochib, yangi branch'ni oling:

```bat
git fetch origin
git checkout feature/marketplace-automation-foundation
git pull origin feature/marketplace-automation-foundation
py -m pip install -r requirements.txt
```

Loyiha papkasidagi mavjud `.env` faylini Notepad bilan oching. Fayl yo‘q bo‘lsa, `.env.example` nusxasini `.env` deb saqlang. Quyidagi qiymatlarni kiriting:

```env
TELEGRAM_BOT_TOKEN=BOTFATHER_BERGAN_TOKEN
MEVORA_API_URL=http://127.0.0.1:8000
```

Mavjud `ADMIN_USERNAME`, `ADMIN_PASSWORD`, `SECRET_KEY` va `DATABASE_URL` qiymatlarini o‘chirib yubormang.

**1-terminal — sayt:**

```bat
py -m uvicorn app.main:app --reload
```

**2-terminal — Telegram bot:**

```bat
py bot.py
```

Telegram'da yangi botni oching va `/start` yuboring. Bot katalogni ko‘rsatadi; mahsulot tanlash, miqdorni savatga qo‘shish, chakana/ulgurji narx tanlash, ism/telefon/manzil bilan buyurtma berish va buyurtmani kuzatish ishlaydi.

## 3. Render'da 24/7 ishlatish
Web Service bilan bir xil repository va branch asosida alohida **Background Worker** yarating.

- Build Command: `pip install -r requirements.txt`
- Start Command: `python bot.py`

Background Worker Environment:
- `TELEGRAM_BOT_TOKEN` — BotFather tokeni.
- `MEVORA_API_URL` — saytning ommaviy HTTPS manzili, masalan `https://mevora.example.onrender.com`.
- `DATABASE_URL` — web service ishlatayotgan **o‘sha PostgreSQL** connection string.

Web Service Environment'iga ham quyidagilarni qo‘shing:
- `TELEGRAM_BOT_TOKEN` — bot tokeni.
- `TELEGRAM_ADMIN_CHAT_ID` — buyurtma bildirishnomalarini oladigan admin chat ID.

Botni ishga tushirgach Telegram'da botga `/myid` yuboring. Javobdagi chat ID'ni Render Web Service'dagi `TELEGRAM_ADMIN_CHAT_ID` qiymatiga qo‘ying. Environment o‘zgargach xizmatlarni qayta ishga tushiring.

**Muhim:** Render'dagi web service va bot worker bir xil PostgreSQL bazasidan foydalanishi kerak. Alohida SQLite fayllari ishlatilsa, ular bir-birining savat/session ma’lumotlarini ko‘rmaydi.

## 4. Xavfsizlik va to‘lov
- Tokenni faqat lokal `.env` yoki Render Environment ichiga kiriting.
- Tokenni menga yubormang; men uni kiritishim shart emas.
- Hozircha bot buyurtmalarni MEVORA API'ga yuboradi. Haqiqiy onlayn to‘lov, escrow va sotuvchiga avtomatik pul chiqarish ulanmagan; buyurtma tasdiqlanishi pul to‘langanini anglatmaydi.
