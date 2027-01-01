# هستهٔ مهندسی محلی TITAN 53 — Android / Termux

این شاخه یک **پایهٔ اجرایی آزمایشگاهی** است: سرویس محلی، پایگاه‌دادهٔ SQLite، صف وظایف، تأیید صریح مالک، گزارش ممیزی و اجرای دو کنترل کیفیت ثابت. این نسخه هنوز معماری کامل TITAN 53، عامل هوش مصنوعی خودمختار، اتصال Ollama یا APK نیست.

## نصب

۱. Termux را از منبع معتبر نصب و باز کنید.
۲. دستورات زیر را اجرا کنید:

```sh
pkg update -y
pkg install -y git python curl
git clone --branch titan53-hardening-2027-01 --single-branch https://github.com/erfanhaghhag-pixel/super-duper-memory.git
cd super-duper-memory/android/titan53
bash install_termux.sh
```

اسکریپت نصب آزمون‌ها را اجرا می‌کند و تنها در صورت موفقیت سرویس را راه می‌اندازد. برای توقف سرویس Ctrl+C را بزنید. سرویس را در یک نشست Termux باز نگه دارید.

اگر مخزن را قبلاً دریافت کرده‌اید، در پوشهٔ آن این دستورات را اجرا کنید:

```sh
git fetch origin titan53-hardening-2027-01
git checkout titan53-hardening-2027-01
git pull --ff-only origin titan53-hardening-2027-01
cd android/titan53
bash install_termux.sh
```

## بررسی سلامت

در نشست دوم Termux:

```sh
curl http://127.0.0.1:8765/health
curl http://127.0.0.1:8765/status
```

## ساخت و اجرای یک وظیفه با تأیید مالک

این نسخه فقط دو عملیات ثابت را می‌پذیرد: compile و unit_tests. هیچ دستور Shell دلخواهی از API پذیرفته نمی‌شود.

```sh
cd ~/super-duper-memory/android/titan53
TOKEN="$(cat .owner_token)"
curl -sS -X POST http://127.0.0.1:8765/tasks \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"title":"بررسی کیفیت هسته","description":"اجرای آزمون‌های پروژه","action":"unit_tests"}'
```

پاسخ یک شناسهٔ وظیفه و وضعیت awaiting_approval می‌دهد. تا وقتی مالک صریحاً آن را تأیید نکند، هیچ عملیاتی اجرا نمی‌شود. پس از جایگزین‌کردن شناسهٔ واقعی:

```sh
TASK_ID="شناسه‌ای که از پاسخ گرفتی"
curl -sS -X POST "http://127.0.0.1:8765/tasks/$TASK_ID/approve" \
  -H "Authorization: Bearer $TOKEN"
```

برای ردکردن وظیفه:

```sh
curl -sS -X POST "http://127.0.0.1:8765/tasks/$TASK_ID/reject" \
  -H "Authorization: Bearer $TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"reason":"نیازمند بازبینی بیشتر"}'
```

مشاهدهٔ فهرست و جزئیات وظایف و گزارش ممیزی:

```sh
curl -sS http://127.0.0.1:8765/tasks -H "Authorization: Bearer $TOKEN"
curl -sS "http://127.0.0.1:8765/tasks/$TASK_ID" -H "Authorization: Bearer $TOKEN"
curl -sS http://127.0.0.1:8765/events -H "Authorization: Bearer $TOKEN"
```

## امنیت و مرزهای دسترسی

- فقط روی 127.0.0.1 گوش می‌دهد؛ از LAN یا اینترنت قابل دسترسی نیست.
- سرویس خودش اتصال خروجی شبکه ایجاد نمی‌کند.
- همهٔ عملیات تغییردهنده و اطلاعات صف وظایف و گزارش ممیزی به توکن مالک نیاز دارند.
- توکن با مجوز فایل 0600 در فایل .owner_token ذخیره و در .gitignore مستثنا شده است. آن را در چت، اسکرین‌شات یا GitHub منتشر نکنید.
- پایگاه‌دادهٔ محلی titan53.sqlite3 کنار کد ذخیره می‌شود و در Git ثبت نمی‌شود.
- هیچ مجوزی برای عکس‌ها، ویدئوها، پیام‌ها، مخاطبین یا حافظهٔ اشتراکی Android درخواست نمی‌شود.
- **محدودیت مهم:** اجرای آزمون‌ها داخل محیط Termux و با مجوزهای خود Termux انجام می‌شود؛ این نسخه هنوز sandbox در سطح سیستم‌عامل نیست. بنابراین فقط کد قابل اعتمادِ همین مخزن را اجرا کنید و مجوز دسترسی به حافظهٔ اشتراکی Android ندهید.

## عملیات مجاز

| عملیات | دستور ثابت | هدف |
|---|---|---|
| compile | python -m compileall -q titan53.py tests | بررسی نحو کد |
| unit_tests | python -m unittest discover -s tests -v | اجرای آزمون‌های پروژه |

خروجی و کد خروج با شناسهٔ وظیفه در SQLite نگه‌داری می‌شوند. هر وظیفه فقط یک بار از وضعیت انتظار تأیید عبور می‌کند؛ تأیید دوباره یا اجرای وظیفهٔ ردشده با خطای تعارض متوقف می‌شود.

## وضعیت قابلیت‌ها

- پیاده‌سازی شده در این شاخه: API محلی، SQLite، ثبت و خواندن رویدادها، صف وظیفه، تأیید/رد مالک، گزارش اجرا، دو کنترل کیفیت مجاز.
- هنوز پیاده‌سازی نشده: مدل زبانی/اتصال Ollama، تولید و اصلاح خودکار کد، workspace تغییرات و patch staging، rollback کد، sandbox واقعی سیستم‌عامل، رابط Android و APK، تطبیق کامل با متن مادر TITAN 53.
- تست CI در GitHub فقط صحت کد را در runner ابری بررسی می‌کند؛ نصب و آزمون روی گوشی باید جداگانه تأیید شود.
