# راهنمای نصب اصلاح‌شدهٔ رابط ورود و OTP

این بسته باید از Artifact کامل **tatami-django-frontend-handoff** گرفته شود، نه از ZIP پنج‌فایلی قدیمی.

## پیش‌نیاز
مسیرهای cPanel باید با این مقادیر مطابقت داشته باشند:

- برنامه: `/home/pvchubir/tatamiplus_app`
- ریشه عمومی: `/home/pvchubir/tatamiplus.ir`
- Python: `/home/pvchubir/virtualenv/tatamiplus_app/3.13/bin/python`
- `STATIC_ROOT` در تنظیمات Django باید به `/home/pvchubir/tatamiplus.ir/static` برسد.
- `STATIC_URL` باید دقیقاً `/static/` باشد؛ نصب‌کننده در صورت تفاوت، بدون تغییر فایل‌ها متوقف می‌شود.

## اجرا
1. Artifact کامل را در پوشه‌ای خارج از `public_html` استخراج کنید.
2. از Terminal وارد پوشه استخراج‌شده شوید.
3. دستور زیر را اجرا کنید:

```bash
APP="/home/pvchubir/tatamiplus_app" \
PY="/home/pvchubir/virtualenv/tatamiplus_app/3.13/bin/python" \
PUBLIC_ROOT="/home/pvchubir/tatamiplus.ir" \
SITE_ORIGIN="https://tatamiplus.ir" \
bash deploy/install-auth-ui-cpanel.sh .
```

اسکریپت فقط سه قالب و سه فایل استاتیک مربوط به ورود/OTP را در مسیرهای تأییدشده جایگزین می‌کند. فایل‌های قبلی را در پوشه‌ای یکتا مانند `/home/pvchubir/tatami_backups/auth-ui-<timestamp>-XXXXXX` نگه می‌دارد. نام یکتا مانع بازنویسی نسخهٔ پشتیبان در دو نصب نزدیک به هم می‌شود. در صورت شکست یک بررسی یا دریافت سیگنال توقف، Rollback اجرا و محتوای بازگردانده‌شده کنترل می‌شود. برای متن فارسی، فونت Vazirmatn در صورت نصب بودن استفاده می‌شود و در غیر این صورت Tahoma، Segoe UI و Noto Sans Arabic به‌ترتیب fallback هستند؛ فونت اختصاصی در این بسته embed نشده است.

## کنترل‌های اجباری
- SHA-256 و اندازهٔ شش فایل با `DEPLOYMENT.json` تطبیق داده می‌شود.
- مسیر واقعی `BASE_DIR`، قالب‌ها، `STATICFILES_DIRS`، `STATIC_ROOT` و `STATIC_URL` از تنظیمات Django خوانده می‌شود.
- `findstatic` باید دقیقاً فایل‌های داخل `APP/static` را پیدا کند.
- فقط فایل‌های CSS/JS مجاز به `STATIC_ROOT` کپی می‌شوند.
- پاسخ HTTP پنج دارایی اصلی باید 200 باشد و بایت CSS/JS عمومی با فایل نصب‌شده تطبیق کند.
- اگر کنترل پس از شروع نصب شکست بخورد، اسکریپت فایل‌های قبلی را خودکار برمی‌گرداند.

فقط پس از نمایش `AUTH_UI_INSTALL_FILES_OK` برنامه را در cPanel از **Setup Python App → Restart** راه‌اندازی مجدد کنید.

## کنترل پس از Restart (اجباری)
1. در مرورگر، `https://tatamiplus.ir/auth/login/sms/` را با پنجرهٔ ناشناس باز کنید.
2. مطمئن شوید متن فارسی خواناست، سه کارت نقش دیده می‌شوند و فرم شماره همراه نمایش داده می‌شود.
3. در DevTools → Network بررسی کنید `tatami.css`، `auth-flow.css` و `otp-verify.css` همگی پاسخ 200 دارند. در صفحه ورود، نبود درخواست `otp-verify.js` طبیعی است؛ این فایل فقط در صفحه OTP بارگذاری می‌شود.
4. یک درخواست کد واقعی انجام دهید و صفحه OTP را باز کنید. باید شش خانه دیده شود، متن فارسی بریده نباشد و در Console خطای JavaScript وجود نداشته باشد.
5. Paste کد، پرشدن خودکار در صورت پشتیبانی مرورگر، ورود ارقام فارسی/عربی و مسدود شدن کد ناقص را امتحان کنید.
6. در صورت هرگونه نقص، Passenger را دوباره Restart نکنید و نسخهٔ پشتیبان چاپ‌شده توسط نصب‌کننده را برای بازگردانی دستی نگه دارید.

اسکریپت نصب پیش از Restart، دسترسی عمومی فایل‌های استاتیک را بررسی می‌کند؛ اما به‌دلیل cache قالب در پردازش Django، تأیید HTML واقعی صفحه الزاماً فقط پس از Restart ممکن است. تست مرورگری CI نیز روی CSS/JS واقعی و markup نماینده اجرا شده، نه روی نسخهٔ زندهٔ cPanel.

## مرز تغییرات
این نصب دیتابیس، Python، تنظیمات، Gateway پیامک، هدر و فوتر عمومی یا CSS سراسری تاتامی را بازنویسی نمی‌کند. اگر `tatami.css` عمومی در دسترس یا با فایل منبع هماهنگ نباشد، نصب متوقف می‌شود تا CSS سراسری جداگانه بررسی شود.
