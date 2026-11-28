// No tournament API or server pages are connected in this release.
Object.assign(views,{
 tournaments:()=>{PT={t:'تورنمنت‌ها',d:'فهرست مسابقات جودو'};return '<div class="w tp-empty-module"><p class="tp-eyebrow">رویدادهای جودو</p><h1>تورنمنت‌ها</h1><div class="tp-state" role="status"><b>رویدادی برای نمایش وجود ندارد</b><p>اطلاعات مسابقات هنوز از بک‌اند دریافت نمی‌شود؛ زمان، شهر، رده، ثبت‌نام، برنامه و نتایج پس از اتصال منبع رسمی نمایش داده خواهند شد.</p></div><a class="btn o" href="#/">بازگشت به خانه</a></div>'},
 tournament:()=>nfp('رویداد منتشرشده‌ای پیدا نشد','#/tournaments','مشاهده تورنمنت‌ها'),
});
