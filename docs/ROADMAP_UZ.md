# MEVORA — Marketplace va avtomatlashtirish yo‘l xaritasi

## Mahsulot maqsadi
MEVORA — O‘zbekiston bozorida quritilgan mevalar va yong‘oqlar bo‘yicha sotuvchilar hamda xaridorlarni bog‘laydigan marketplace. MEVORA o‘z omboridagi mahsulotni sotuvchi sifatida ko‘rsatmaydi; mahsulot e’lonlari mustaqil sotuvchilarga tegishli bo‘ladi.

## Hozirgi kod auditi (2026-12-03)
- FastAPI + SQLAlchemy backend.
- PostgreSQL uchun DATABASE_URL qo‘llab-quvvatlanadi; lokal rejimda SQLite.
- Mijoz telefon/parol bilan ro‘yxatdan o‘tishi va kirishi mavjud.
- Mahsulot va buyurtma modellari hozircha bitta umumiy katalog/do‘kon oqimiga moslangan.
- Admin mahsulotlar va buyurtmalarni boshqaradi.
- Premium landing page mavjud, ammo sotuvchi kabineti, sotuvchiga tegishli mahsulotlar, ko‘p sotuvchili buyurtma taqsimoti va avtomatik xabarnomalar backendda hali to‘liq yo‘q.
- To‘lov provayderi ulanmagan. Xaridor puli platformada ushlab turiladi deb hozircha va’da qilinmasin.

## Amalga oshirish bosqichlari

### 1. Marketplace yadrosi
- Seller (sotuvchi) akkaunti, profil, do‘kon va moderatsiya holati.
- Seller autentifikatsiyasi va rolga asoslangan ruxsatlar (admin, seller, buyer).
- Har bir mahsulotni seller_id bilan bog‘lash; sotuvchi faqat o‘z e’lonlarini boshqarishi.
- E’lonni yuborish, admin tasdig‘i, rad etish sababi, vaqtincha yashirish.
- Katalogda sotuvchi nomi, reytingi, tekshirilganlik belgisi va mahsulot holati.

### 2. Buyurtma va ishonch
- Savatdagi mahsulotlar turli sotuvchilarga tegishli bo‘lsa, buyurtmani seller sub-orderlarga ajratish.
- Buyurtma holatlari va status tarixini saqlash.
- Xaridor yetkazib olinganini tasdiqlashi, muammo/da’vo ochishi.
- Sharh va reyting faqat yakunlangan, haqiqiy buyurtmadan keyin.
- To‘lov provayderi integratsiyasi faqat provayderning marketplace/split-payment yoki escrow imkoniyatlari va mahalliy qonunchilik talablari tekshirilgach.

### 3. Avtomatlashtirish
- Hodisaga asoslangan xabarnomalar: yangi buyurtma, status o‘zgarishi, e’lon tasdiqlanishi/rad etilishi, yangi sharh.
- Telegram bot orqali sotuvchi va xaridorga xabar yuborish (bot tokeni server secret sifatida).
- Avtomatik e’lon moderatsiyasi uchun xavf/tekshiruv navbati; yakuniy qaror admin nazoratida.
- Reyting va qidiruv tartibi: sifat, haqiqiy savdo, javob tezligi, mavjudlik va narx; pullik reklama bo‘lsa alohida belgilash.
- Chegirma muddati, eskirgan e’lon va buyurtma eslatmalari uchun rejalashtirilgan vazifalar.
- Xatolarni qayta urinish, idempotency, audit log va monitoring.

### 4. Admin va analitika
- Sotuvchilarni tekshirish va boshqarish.
- E’lonlar, buyurtmalar, shikoyatlar va to‘lov holatlari.
- Komissiya, reklama joylashuvi va chegirma qoidalarini sozlash.
- Savdo hajmi, faol sotuvchilar, konversiya va kategoriya statistikasi.

### 5. Ishga tushirish sifati
- Ma’lumotlar bazasi migratsiyalari (Alembic), testlar va xavfsizlik tekshiruvi.
- Fayl yuklash validatsiyasi, rate limit, CSRF/CORS va maxfiy ma’lumotlarni himoyalash.
- PostgreSQL backup, monitoring, xatolik loglari.
- Render staging deploy va smoke test; shundan keyingina production.

## Muhim biznes qoidalari
- Demo narxlar va mahsulotlar haqiqiy sotuvchi e’loni sifatida ko‘rsatilmasin.
- Sotuvchining shaxsi va mahsulot ma’lumotlari tekshirilmasdan “tasdiqlangan” belgisi berilmasin.
- MEVORA xaridor pulini qabul qilib ushlab turishi yoki sotuvchiga chiqarishi to‘lov provayderi va qonuniy model tasdiqlanmaguncha yoqilmasin.
- Avtomatik reyting sotuvchilarni yashirincha jazolamasin; mezonlar tushunarli bo‘lsin va admin nazorati bo‘lsin.

## Birinchi texnik vazifa
Seller model + role-based authentication + seller-owned product CRUD ni mavjud mijoz/admin oqimlarini buzmasdan qo‘shish. Buning uchun DB migratsiyasi va regressiya testlari birga yoziladi.
