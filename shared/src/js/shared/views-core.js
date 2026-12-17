Object.assign(views,{
'':()=>`<section class="tp-home-hero"><img class="tp-home-hero-photo" src="assets/images/judo/judo-home-hero.jpg" alt="" fetchpriority="high" decoding="async"><div class="tp-home-hero-copy"><h1>نسل جدید<br>تجربه <span>جودو</span></h1><h2>جودو را یاد بگیر، هوشمندانه تمرین کن، حرفه‌ای‌تر پیشرفت کن.</h2><p>آموزش تخصصی، پخش زنده، تجهیزات جودو و تحلیل هوشمند حرکت؛ همه در یک پلتفرم.</p><div class="tp-cluster"><a class="btn" href="#/gyms">پیدا کردن باشگاه</a><button class="btn o" type="button" onclick="document.getElementById('tp-home-features')?.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth',block:'start'})">مشاهده امکانات</button></div></div></section>
<section id="tp-home-features" class="w tp-home-paths tp-home-programs"><div class="dh"><div><p class="mu sm">مسیرت را انتخاب کن</p><h2>جودو را از کجا <span>شروع</span> می‌کنی؟</h2></div></div><div class="tp-program-grid">${[['باشگاه‌ها','#/gyms','باشگاه‌های جودو نزدیک تو','home-programs/clubs.jpg'],['مربیان','#/coaches','مربی مناسب مسیرت را پیدا کن','home-programs/coaches.jpg'],['فروشگاه','#/store','تجهیزات تمرین را ببین','home-programs/store.jpg']].map(f=>`<a class="tp-program-card" href="${f[1]}"><div class="tp-program-media"><img src="assets/images/${f[3]}" alt="" loading="lazy" decoding="async" onerror="this.hidden=true;this.parentElement.classList.add('tp-program-media--fallback')"><span class="tp-program-shade"></span><div class="tp-program-copy"><b>${f[0]}</b><span>${f[2]}</span><span class="tp-program-link">مشاهده <span aria-hidden="true">←</span></span></div></div></a>`).join('')}</div></section>
${homeMore()}
<section class="tp-techniques" aria-labelledby="tp-techniques-title">
  <div class="tp-techniques-head">
    <div class="tp-techniques-heading-copy">
      <span class="tp-techniques-eyebrow">JUDO FUNDAMENTALS · مبانی جودو</span>
      <h2 id="tp-techniques-title">سه فن شناخته‌شده جودو</h2>
      <p>نمونه‌هایی از اجرای واقعی این فنون در مسابقات جودو؛ برای آشنایی تصویری با اجرای فن در شرایط رقابت.</p>
    </div>
    <span class="tp-techniques-count"><b>۳</b><span>فن آموزشی</span></span>
  </div>
  <div class="tp-technique-grid">
    <article class="tp-technique-card">
      <div class="tp-technique-visual">
        <img src="https://res.cloudinary.com/duu3v9gfg/image/fetch/t_fit_1920/https%3A/78884ca60822a34fb0e6-082b8fd5551e97bc65e327988b444396.ssl.cf3.rackcdn.com/up/2025/06/PHOTO-2025-06-18-18-50-17-1750-1750271634.jpg" alt="متوی کانیکوفسکی در حال اجرای اوچی‌ماتا در مسابقات جهانی جودو بوداپست ۲۰۲۵" title="منبع تصویر: International Judo Federation" width="640" height="360" loading="lazy" decoding="async" referrerpolicy="no-referrer">
        <a class="tp-technique-visual-label" href="https://www.ijf.org/news/show/100-kg-king-kanikovskiy-claims-the-crown" target="_blank" rel="noopener noreferrer" title="مشاهده منبع عکس در فدراسیون جهانی جودو" style="text-decoration:none;color:inherit">عکس مسابقه · IJF</a>
      </div>
      <div class="tp-technique-copy">
        <div class="tp-technique-title-row"><span class="tp-technique-number">۰۱</span><div><h3>اوچی‌ماتا</h3><span class="tp-technique-latin">UCHI MATA</span></div></div>
        <p class="tp-technique-description">پرتاب با درو کردن بخش داخلی ران حریف؛ اجرای درست به برهم‌زدن تعادل، ورود نزدیک و چرخش هماهنگ لگن و پا وابسته است.</p>
        <div class="tp-technique-tip"><b>نکته فنی</b><span>ابتدا تعادل حریف را به جلو و گوشه هدایت کنید؛ سپس پای دروگر را از داخل وارد کنید.</span></div>
      </div>
    </article>
    <article class="tp-technique-card">
      <div class="tp-technique-visual">
        <img src="https://78884ca60822a34fb0e6-082b8fd5551e97bc65e327988b444396.ssl.cf3.rackcdn.com/up/2021/11/DAAA6811-DE7A-4325-98AA-420C37-1638100531.jpeg" alt="دنیس ویرو در حال اجرای سئوی‌ناگه در فینال گرنداسلم ابوظبی ۲۰۲۱" title="منبع تصویر: International Judo Federation" width="640" height="360" loading="lazy" decoding="async" referrerpolicy="no-referrer">
        <a class="tp-technique-visual-label" href="https://www.ijf.org/news/show/vieru-more-than-everyone-s-favourite-technician" target="_blank" rel="noopener noreferrer" title="مشاهده منبع عکس در فدراسیون جهانی جودو" style="text-decoration:none;color:inherit">عکس مسابقه · IJF</a>
      </div>
      <div class="tp-technique-copy">
        <div class="tp-technique-title-row"><span class="tp-technique-number">۰۲</span><div><h3>سئوی‌ناگه</h3><span class="tp-technique-latin">SEOI NAGE</span></div></div>
        <p class="tp-technique-description">پرتاب از روی شانه؛ با چرخش پشت به حریف، خم‌کردن زانوها و حفظ کنترل آستین و بالاتنه، حریف روی شانه و پشت قرار می‌گیرد.</p>
        <div class="tp-technique-tip"><b>نکته فنی</b><span>ورود باید نزدیک و متعادل باشد؛ بارگیری حریف با پاها انجام می‌شود، نه با خم‌کردن تنهاِ کمر.</span></div>
      </div>
    </article>
    <article class="tp-technique-card">
      <div class="tp-technique-visual">
        <img src="https://res.cloudinary.com/duu3v9gfg/image/fetch/t_fit_1920/https%3A/78884ca60822a34fb0e6-082b8fd5551e97bc65e327988b444396.ssl.cf3.rackcdn.com/up/2025/06/PHOTO-2025-06-17-18-22-57-1750-1750180632.jpg" alt="شیهو تاناکا در حال اجرای اوسوتوگاری در مسابقات جهانی جودو ۲۰۲۵" title="منبع تصویر: International Judo Federation" width="640" height="360" loading="lazy" decoding="async" referrerpolicy="no-referrer">
        <a class="tp-technique-visual-label" href="https://www.ijf.org/news/show/shiho-tanaka-the-most-important-thing-is-to-love-it" target="_blank" rel="noopener noreferrer" title="مشاهده منبع عکس در فدراسیون جهانی جودو" style="text-decoration:none;color:inherit">عکس مسابقه · IJF</a>
      </div>
      <div class="tp-technique-copy">
        <div class="tp-technique-title-row"><span class="tp-technique-number">۰۳</span><div><h3>اوسوتو‌گاری</h3><span class="tp-technique-latin">OSOTO GARI</span></div></div>
        <p class="tp-technique-description">دروگر بزرگ بیرونی؛ با هدایت حریف به عقب و خارج‌کردن تعادل، پای بیرونی از پشت پای تکیه‌گاه او درو می‌شود.</p>
        <div class="tp-technique-tip"><b>نکته فنی</b><span>تماس بالاتنه و جهت هدایت حریف را حفظ کنید؛ حرکت پا و دست‌ها باید هماهنگ باشد.</span></div>
      </div>
    </article>
  </div>
  <p class="tp-techniques-note">این نمودارها برای معرفی مفاهیم پایه‌اند؛ اجرای فنون را با رعایت ایمنی و زیر نظر مربی واجد صلاحیت تمرین کنید.</p>
</section>`,
dashboard:()=>{const r=RN[role]?role:'student';const shortcuts=[['پیدا کردن باشگاه','#/gyms'],['مشاهده مربیان','#/coaches'],['باشگاه مجازی','#/courses'],['فروشگاه','#/store'],['اخبار دنیای جودو','#/blog'],['حساب کاربری','#/profile']];return`<div class="w tp-dashboard-shortcuts"><header><p class="tp-eyebrow">حساب ${RN[r]}</p><h1>${HD[r][0]}</h1><p class="mu">${HD[r][1]}</p></header><div class="grid">${shortcuts.filter(([,href])=>allowed(href.slice(2))).map(([label,href])=>`<a class="card b" href="${href}"><b>${label}</b><span class="mu sm">رفتن به بخش</span></a>`).join('')}</div><p class="mu sm">دادهٔ پیشرفت و فعالیت حساب هنوز از بک‌اند ارائه نمی‌شود.</p></div>`},
search:()=>searchView(),
});
// جستجوی دانشنامه از همان مدخل‌های منتشرشده برای پیشنهاد و نتیجه استفاده می‌کند.
let SQ='';
function searchSet(v){setHashParams({q:v});R('sq')}
function searchView(){const raw=(hashParams().get('q')||'').slice(0,80),query=nz(raw);SQ=raw;PT={t:'جستجو در دانشنامه جودو',d:'جستجو در اصطلاحات منتشرشدهٔ دانشنامه جودو'};const terms=(TPD?.terms||[]).filter(t=>t.status!=='draft'),hits=query?terms.filter(t=>nz([t.nameFa,t.nameJa,t.romaji,t.meaning,t.description].join(' ')).includes(query)):[],suggestions=terms.slice(0,5),row=t=>'<a class="rec" href="#/tatamipedia/'+encodeURIComponent(t.slug)+'"><b>'+esc(t.nameFa)+'</b><span>'+esc([t.romaji,t.meaning].filter(Boolean).join(' · '))+'</span></a>';return '<div class="w tp-search"><h1>جستجو در دانشنامه جودو</h1><p class="mu">نام فن، اصطلاح ژاپنی یا مفهوم جودو را جستجو کنید.</p><div class="sbar" role="search"><label class="sr" for="sq">جستجو در دانشنامه جودو</label><input id="sq" type="search" placeholder="مثلاً اوچی‌ماتا یا اوکمی" value="'+esc(raw)+'" oninput="searchSet(this.value)" autocomplete="off"></div>'+(query?(hits.length?'<section class="d-s" aria-live="polite"><h2>'+F(hits.length)+' نتیجه</h2>'+hits.map(row).join('')+'</section>':'<div class="tp-state" role="status"><b>نتیجه‌ای پیدا نشد</b><p>املای عبارت را بررسی کنید یا کلمهٔ کوتاه‌تری بنویسید.</p></div>'):'<section class="d-s"><h2>پیشنهادها</h2>'+(suggestions.map(row).join('')||'<p class="mu">مدخل منتشرشده‌ای برای پیشنهاد وجود ندارد.</p>')+'</section>')+'<a class="btn o" href="#/tatamipedia">رفتن به دانشنامه</a></div>'}
