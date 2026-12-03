# MEVORA — Marketplace va avtomatlashtirish yo‘l xaritasi

## Mahsulot maqsadi
MEVORA — O‘zbekiston bozorida quritilgan mevalar va yong‘oqlar bo‘yicha sotuvchilar hamda xaridorlarni bog‘laydigan marketplace. MEVORA o‘z omboridagi mahsulotni sotuvchi sifatida ko‘rsatmaydi; mahsulot e’lonlari mustaqil sotuvchilarga tegishli bo‘ladi.

## Hozirgi kod auditi (2026-12-03)
- FastAPI + SQLAlchemy backend.
- PostgreSQL uchun DATABASE_URL qo‘llab-quvvatlanadi; lokal rejimda SQLite.
- Mijoz telefon/parol bilan ro‘yxatdan o‘tishi va kirishi mavjud.
- Sotuvchi profili, telefon/parol bilan login, do‘kon tasdig‘i va sotuvchiga tegishli mahsulot e’lonlari qo‘shildi.
- Sotuvchi kabineti `/seller` sahifasida ishlaydi; admin panelida sotuvchilar va e’lonlarni moderatsiya qilish oynalari bor.
- Sotuvchi arizasi, e’lon holati va yangi buyurtma kelganda kabinet ichida avtomatik bildirishnoma yaratiladi.
- Eski products jadvaliga `seller_id` va `approval_status` ustunlari moslik migratsiyasi bilan qo‘shiladi; eski ma’lumotlar saqlanadi.
- Premium landing page katalog, savat va buyurtma rasmiylashtirish oqimiga ulanadi; chakana/ulgurji tarif, kg/dona miqdor va ombor qoldig‘i tekshiriladi.
- Buyurtma sotuvchilar bo‘yicha alohida sub-buyurtmalarga ajratiladi; sotuvchi yetkazish bosqichlarini o‘zgartiradi, xaridor esa telefon raqam orqali kuzatib, yetkazilgach qabul qilganini tasdiqlaydi.
- Telegram xarid boti `bot.py` orqali katalog, savat, chakana/ulgurji narx, checkout, buyurtmalar tarixi va kuzatishni qo‘llaydi.
- Telegram admin xabarnomasi `TELEGRAM_BOT_TOKEN` va `TELEGRAM_ADMIN_CHAT_ID` sozlangandagina yuboriladi.
- Ko‘p sotuvchili payout/escrow, haqiqiy onlayn to‘lov va Telegram/SMS orqali sotuvchiga alohida xabarlar hali ulanmagan.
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

## Birinchi texnik vazifa — ishlab chiqildi (alohida branch)
`feature/marketplace-automation-foundation` tarmog‘ida seller model, seller autentifikatsiyasi, seller-owned product CRUD, admin moderatsiyasi, sotuvchi kabineti va ichki bildirishnomalar yozildi. Eski bazalar uchun schema mosligi, regressiya testlari va GitHub Actions test workflow qo‘shildi.

## Keyingi texnik vazifa
To‘lov provayderi (marketplace/split-payment imkoniyati bilan) tanlash va test muhiti orqali integratsiya qilish; shuningdek sotuvchi Telegram akkauntini xavfsiz bog‘lash va Telegram orqali real buyurtma status xabarnomalarini yoqish.
