# رجیستری مسیرها و سطح اتصال

**تاریخ ممیزی اولیه:** ۲۸ نوامبر ۲۰۲۶  
**مبنای فرانت‌اند:** شاخهٔ `design/new-design-system`، HEAD ممیزی‌شده `436ff75d5258ad58d2a86fc318841f60d847acbb`؛ مبنای انشعاب از main برابر `8818cd18c9f418f207f6d2049e2199eff0f30d73`  
**مبنای Django:** 5f3a416d0aa5aa0363b2064ed23051a9273d8f75  
**قاعده:** این فهرست رجیستری شروع است؛ وجود route در UI به معنی وجود backend یا فعال بودن عملیاتی آن نیست.

## ۱. مسیرهای Hash فرانت‌اند

منبع allowlist فعلی: shared/src/js/shared/router.js

| گروه | Route keyهای فعلی | فایل/مالک اصلی شناخته‌شده | وضعیت اولیه |
|---|---|---|---|
| عمومی | خانه، search، dashboard | views-core.js | بخشی وابسته به دادهٔ محلی/نقش |
| حساب | login، register، password-reset، set-password، coach-apply، coach-application، profile، my-profile | auth.js و Viewهای مشترک | مسیرهای Preview باید با مسیرهای واقعی OTP تفکیک شوند |
| فروشگاه | store، product، cart، checkout | store.js، views-store.js | Django برای دامنهٔ زنده مرجع است؛ کاتالوگ باید از DB بیاید |
| باشگاه مجازی | academy، courses، episode، videos، video | views-academy.js، views-videos.js | دادهٔ دوره/ویدئو در Preview می‌تواند نمونه باشد |
| مربیان | coaches، instructor | views-coaches.js، views-portfolio.js | فهرست/پروفایل واقعی از Django |
| باشگاه و نقشه | clubs، club | views-clubs-map.js و Viewهای دیگر | نقشهٔ محلی از directory واقعی Django جداست |
| تخصصی | specialist-services، nutrition-coaches، sports-clinics، sports-psychologists | views-specialist-services.js | در View و allowlist فعلی Router وجود دارد؛ قرارداد عملیاتی Django تأیید نشده است |
| خدمات هوشمند | online-coach، ai | views-online-coach.js و Viewهای مربوط | فقط طراحی/رابط؛ قرارداد عملیاتی تأیید نشده |
| محتوا | blog، tatamipedia | views-blog.js، views-tatamipedia.js | blog به Django متصل؛ tatamipedia بدون route/model متناظر |
| سایر | tournaments، tournament، gems، sponsors | Viewهای feature | اتصال و مالکیت هر route باید در Page Spec ثبت شود |

## ۲. مسیرهایی که پل Django در Preview می‌شناسد

در `MAXSEG` فعلی Router، کلیدهای عمومی شامل خانه، login، register، password-reset، set-password، coach-apply، coach-application، dashboard، store، online-coach، courses، episode، search، cart، checkout، tournaments، videos، academy، ai، clubs، gyms، profile، gems، sponsors، چهار مسیر خدمات تخصصی، my-profile، coaches، tatamipedia، blog، product، video، tournament، instructor و club هستند. این فهرست فقط مجازبودن hash در Router را نشان می‌دهد، نه اتصال Django.

مسیرهای `role` و `orders` در دامنهٔ زندهٔ Preview به‌صورت ویژه در Bridge/Router زودتر واگذار می‌شوند، اما کلید مستقل آن‌ها در `MAXSEG` نیست. مسیر `coach-invite` در resolve منطق Bridge دیده می‌شود ولی در `MAXSEG` و فهرست واگذاری زنده ثبت نشده است؛ باید پیش از معرفی عمومی رفع و تست شود. کلید `gyms` اکنون در `MAXSEG` و Bridge شناخته می‌شود؛ `gym` همچنان نام نقش Django است، نه مسیر صفحه.

این allowlist به معنی اتصال همهٔ مسیرها با یک عمق یکسان نیست. resolver بعضی مسیرها از دادهٔ واقعی Django استفاده می‌کند و بعضی مسیرهای hash از نام/slug دادهٔ محلی برای پیدا کردن معادل واقعی کمک می‌گیرند؛ اگر تطبیق یکتا نباشد باید به فهرست امن واقعی برگردد.

## ۳. قراردادهای Django تأییدشده در handoff فعلی

### احراز هویت و حساب
- GET/POST `/auth/login/` برای ورود با رمز (`PasswordLoginForm`).
- GET/POST `/auth/login/sms/` برای ورود/ثبت‌نام پیامکی (`PhoneLoginForm`).
- POST `/auth/otp/send/` و GET/POST `/auth/otp/verify/` برای تأیید OTP.
- GET/POST `/auth/complete-profile/`؛ فرم جاری شامل name، city، role، password و password_confirm است.
- `/auth/password/reset/` و `/auth/password/reset/confirm/` برای بازیابی؛ `/auth/password/set/` برای ساخت رمز حساب قدیمی.
- POST `/accounts/logout/` با CSRF.
- /account/ برای هاب حساب و نقش کاربر.

**نکته:** ثبت‌نام جداگانه وجود ندارد؛ مسیر SMS، ورود حساب موجود و ایجاد حساب جدید را پس از تأیید OTP پوشش می‌دهد. در کد جاری، `/auth/login/` ورود با رمز و `/auth/login/sms/` مسیر پیامکی است. handoff در این بخش با کد اختلاف دارد؛ قالب فرانت‌اند فعلی نیز action پیامکی را اشتباه به `/auth/login/` می‌فرستد و باید پیش از تأیید اتصال اصلاح شود. نقش‌های بک‌اند student، coach و gym هستند.

### مربی
- /coaches/ و /coaches/<profile_id>/ برای پروفایل‌های تأییدشده/منتشرشده.
- /coaches/apply/ و /coaches/application/ برای ثبت و پیگیری CoachPortfolio.
- /coaches/join/ و /coaches/join/<code>/ برای جریان دعوت، مطابق handoff.
- /coach/courses/، /coach/students/ و مسیرهای ساخت/ویرایش دوره و قسمت.
- فایل مدرک مربی خصوصی است و نباید به URL عمومی media تبدیل شود.

### فروشگاه و سفارش
- /store/، /store/<slug>/، /store/cart/.
- POST /store/cart/items/<item_id>/update/ و /remove/.
- /checkout/address/، /checkout/review/، /checkout/pay/ و /payment/callback/.
- /orders/ و /orders/<order_number>/.

قیمت، تنوع، موجودی، هزینه و وضعیت پرداخت را مرورگر تعیین نمی‌کند. خرید و نتیجهٔ پرداخت باید به پاسخ معتبر Django/درگاه متکی باشد.

### باشگاه مجازی و دوره
- /club/، /club/coach/<profile_id>/ و /club/course/<slug>/.
- مسیر خرید دوره، تماشای قسمت، stream خصوصی و ثبت اتمام قسمت.
- مسیرهای پنل مربی برای دوره/قسمت و هنرجوها.

پخش قسمت پولی فقط از مسیر محافظت‌شدهٔ stream و با مجوز سرور انجام می‌شود؛ URL مستقیم فایل ویدیو نباید ساخته شود.

### باشگاه ورزشی
- /gyms/، /gyms/<gym_id>/، /gyms/new/ و /gyms/panel/.
- مسیرهای پنل برای افزودن/پیوند/حذف/قطع پیوند مربی.
- نقش رسمی Django برابر gym است. PWA فعلی club را به‌عنوان role دارد؛ این دو نباید بدون adapter/تصمیم روشن یکی فرض شوند.

### جم و محتوا
- /account/gems/ دفتر تراکنش و موجودی جم.
- /blog/ و /blog/<slug>/ برای پست‌های منتشرشده.
- نوشتن و مدیریت محتوای بلاگ از Django Admin است.

## ۴. شکاف‌ها و اولویت‌های ممیزی

| اولویت | شکاف | اثر | اقدام فرانت‌اند |
|---|---|---|---|
| P0 | مسیرهای gyms در Router و Bridge پوشش ندارند | فهرست/جزئیات/پنل واقعی باشگاه از Preview قابل پیمایش نیست | **رفع شد در بازطراحی جاری:** مسیر canonical و aliasهای قدیمی به `/gyms/` و `/gyms/<id>/` می‌روند؛ پنل‌ها خارج از محدودهٔ مسیر عمومی‌اند |
| P1 | coach-invite در resolver هست ولی route allowlist/واگذاری Preview ندارد | لینک دعوت می‌تواند به 404 برسد | تعیین route پایدار و تست قرارداد دعوت |
| P1 | role=club در PWA در برابر role=gym در Django | انتخاب نقش، منو و کنترل دسترسی ناسازگار می‌شود | تعیین mapping صریح و طراحی حالت‌های انتقال |
| P1 | design-system در build config از Preview منع شده، در حالی که سند آن را راهنمای زنده Preview معرفی می‌کند | راهنمای طراحی ممکن است قابل دسترسی نباشد | تصمیم: ابزار توسعه داخلی یا صفحهٔ عمومی؟ سپس هماهنگ‌سازی |
| P1 | چند View کلیدهای routes مشترک مانند club، academy یا profile را تعریف می‌کنند | ترتیب Object.assign/Build می‌تواند مالک نهایی را تغییر دهد | استخراج مالک نهایی هر route و یک منبع route registry |
| P1 | docs/API_CONTRACT.md و marketing API client ممکن است API JSON را القا کنند | خطر پیاده‌سازی اتصال جعلی | صرفاً قرارداد تاریخی/تستی تلقی شود تا backend آن را تأیید کند |
| P1 | auth.js و dashboard-kit دارای state یا مقادیر محلی‌اند | احتمال نمایش هویت/آمار غیرواقعی | تفکیک PWA مستقل از Preview متصل به Django |
| P1 | MockGateway در پرداخت | خطر پیام موفقیتِ گمراه‌کننده | همهٔ حالت‌های پرداخت را طراحی کن؛ موفقیت فقط با نتیجهٔ تأییدشده |
| P2 | صفحه‌های فاقد endpoint، از جمله مربی آنلاین، AI، نقشهٔ جغرافیایی و دانشنامه | ظاهر ممکن است با قابلیت عملیاتی اشتباه شود | طراحی کامل با empty/disabled state روشن |

## ۴-الف. وضعیت راهنمای Design System و routeهای ویژه

- فایل‌های طراحی فعلی رنگ‌بندی جدید دارند، اما `preview.deny` در `shared/build.js` هنوز `design-system` را مسدود می‌کند؛ بنابراین راهنمای زندهٔ معرفی‌شده در مستندات، فعلاً با تنظیم Build هم‌خوان نیست.
- مسیرهای `specialist-services`، `nutrition-coaches`، `sports-clinics` و `sports-psychologists` در `MAXSEG` حاضرند؛ مسئلهٔ آن‌ها نبود قرارداد Django است، نه 404 ناشی از allowlist.
- `clubs` و `club/<id>` aliasهای قدیمی‌اند؛ در Preview متصل به فهرست/جزئیات Django (`/gyms/`) می‌روند. Preview محلی بدون backend حالت unavailable نشان می‌دهد.

## ۵. سیاست ثبت هر Route

برای هر route باید این اطلاعات تکمیل شود:
- نام صفحه و هدف کاربر؛
- route hash و URL واقعی مستقیم؛
- نقش مجاز و حالت مهمان؛
- فایل View و ترتیب بارگذاری آن در shared/build.js؛
- مالک render و root DOM؛
- URLهای Django و روش HTTP؛
- نام دقیق فیلدهای Form، CSRF و redirect؛
- منبع داده و وضعیت اتصال؛
- حالت‌های loading/empty/error/success/forbidden؛
- تست‌های مستقیم، ناوبری و رگرسیون.

**هیچ صفحه‌ای صرفاً به‌خاطر وجود نام route، متصل تلقی نمی‌شود.**

## ۶. نقشهٔ مقصد canonical پس از بازطراحی (۲۸ نوامبر ۲۰۲۶)

| مسیر Preview | مقصد اصلی در نسخهٔ متصل | منبع داده | وضعیت در Preview محلی بدون Django |
|---|---|---|---|
| `#/` | صفحهٔ خانه؛ بخش‌های زنده از `/club/`، `/coaches/`، `/blog/` و `/store/` | قالب Django و صفحات منتشرشدهٔ سرور | بخش‌های زنده حالت خطا/خالی مستقل دارند؛ CTA اصلی به فهرست باشگاه‌هاست |
| `#/gyms`, `#/clubs` (قدیمی), `#/club/<id>` (قدیمی) | `/gyms/`, `/gyms/<id>/` | باشگاه‌های فعال و مختصات ثبت‌شدهٔ Django | پیام عدم دسترسی به فهرست زنده؛ هیچ کارت ساختگی |
| `#/courses`, `#/courses/<slug>`, `#/episode/<id>` | `/club/`, `/club/course/<slug>/` | دوره‌های منتشرشده و قسمت‌های قابل‌تماشا | حالت خالی با پیوند به مربیان؛ slug نامعتبر به فهرست واقعی برمی‌گردد |
| `#/blog`, `#/blog/<slug>` | `/blog/`, `/blog/<slug>/` | مقاله‌های منتشرشدهٔ Django | فقط مقاله‌های API با نشان انتشار؛ دادهٔ seed پنهان است |
| `#/blog/ukemi-first-lesson`, `#/blog/judo-for-kids` (قدیمی) | مقالهٔ منتشرشدهٔ هم‌نام، در صورت یافتن یکتای آن در فهرست؛ در غیر این صورت `/blog/` | پیوندهای همان فهرست منتشرشدهٔ Django | به صفحهٔ ساختگی یا 404 هدایت نمی‌شوند |
| `#/search?q=…` | همان صفحهٔ جستجوی Preview | فقط مدخل‌های منتشرشدهٔ تاتامی‌پدیا (`TPD.terms`) | پیشنهادها و نتایج از یک مجموعه ساخته می‌شوند؛ عنوان «جستجو در دانشنامه جودو» است |
| `#/coaches`, `#/coaches/<slug>`، `#/instructor/<id>` | `/coaches/`, `/coaches/<profile-id>/` | پروفایل عمومی تأیید و منتشرشدهٔ Django | snapshot ساخت زمان build به‌عنوان دادهٔ زنده ارائه نمی‌شود |
| `#/tournaments`, `#/tournament/<id>` | فعلاً مقصد بک‌اند ندارد | قرارداد/endpoint مسابقات در handoff موجود نیست | empty state؛ رویداد یا دکمهٔ ثبت‌نام ساختگی نمایش داده نمی‌شود |
| `#/store`, `#/product/<id>` | `/store/`, `/store/<slug>/` | کالا، ویژگی تنوع، قیمت فروش و موجودی Django | خرید نمایشی از کاتالوگ ثابت حذف شده؛ جریان واقعی فقط از فرم‌های سرور |
| `#/cart`, `#/checkout` | `/store/cart/`, `/checkout/address/` سپس `/checkout/review/` و `/checkout/pay/` | session سبد و قیمت/موجودی سمت سرور | قالب‌های سرور مرحله‌نما، خلاصهٔ سفارش، بازبینی و نمایش فوری جمع سبد دارند |
| `#/login`, `#/register`, `#/role` | `/auth/login/` یا `/auth/login/sms/` | جلسهٔ Django و OTP | Bridge مقصد امن `next` را نگه می‌دارد و پس از ورود بازمی‌گرداند |
| `#/profile`, `#/my-profile`, `#/gems` | `/account/`, `/account/gems/` | حساب و دفتر تراکنش Django | نماهای بدون backend آمار ساختگی نشان نمی‌دهند |
| `#/dashboard` | داشبورد نقش در Preview | اتصال پیشرفت هنوز در backend ارائه نشده | میان‌برهای واقعی به مسیرهای موجود؛ بدون KPI نمونه |
| `#/specialist-services` و سه شاخهٔ تغذیه، کلینیک، روان‌شناسی | فعلاً مسیر Preview با قالب مشترک | ارائه‌دهندگان/نوبت‌دهی در backend موجود نیست | empty state کوتاه و مسیر بازگشت؛ بدون ارائه‌دهندهٔ نمونه |
| `#/sponsors` | مسیر Preview | فقط حامی منتشرشده در dataset | رکوردهای `demo` فیلتر می‌شوند؛ جایگاه نمونه نمایش داده نمی‌شود |

**زیرساخت زندهٔ باشگاه‌ها:** مسیرهای Django و قالب‌های فهرست/جزئیات در handoff ثبت شده‌اند؛ نمایش نشان به Web Key و JSON endpoint مختصات وابسته است. Bridge اسکریپت نقشه را پس از بارگذاری محتوای سرور راه‌اندازی می‌کند. تا وقتی این تنظیمات در محیط مقصد موجود نباشند، نقشه قابل تأیید نیست.

**وابستگی محتوای وبلاگ:** صفحهٔ فهرست HTML مرجع مقاله‌های منتشرشده است و API جستجوی سراسری ندارد؛ دو slug قدیمی فقط در همان فهرست برای عنوان متناظر بررسی می‌شوند. جستجوی مستقل فقط دانشنامه است.

**یادداشت اعتبار:** بخش‌های route، bridge و صفحه‌های سروری در این پروژه همگی در یک checkout قابل مشاهده‌اند؛ اما خود backend اجرایی در این workspace موجود نیست. وضعیت زنده باید با محیط Django متصل تأیید شود.

