import fs from 'node:fs';
import { Suite } from './helpers.mjs';

const read = path => fs.readFileSync(new URL(path, import.meta.url), 'utf8');

export async function runAuthUi(browser) {
  const S = new Suite('Tatami Django auth UI browser regression');
  const tatamiCss = read('../../django/static/css/tatami.css');
  const authCss = read('../../django/static/css/auth-flow.css');
  const otpCss = read('../../django/static/css/otp-verify.css');
  const otpJs = read('../../django/static/js/otp-verify.js');

  const loginContent = `
    <main class="w tp-auth-layout" data-page-layout="auth" data-auth-design="editorial">
      <section class="tp-auth-main" aria-labelledby="auth-page-title">
        <div class="tp-auth-card">
          <p class="tp-auth-kicker">TATAMI PLUS / حساب کاربری</p>
          <div class="tp-auth-progress" aria-label="مرحله اول از دو">
            <div class="tp-auth-progress-step is-current"><span class="tp-auth-progress-index">۰۱</span><span>شماره همراه</span></div>
            <span class="tp-auth-progress-line"></span>
            <div class="tp-auth-progress-step"><span class="tp-auth-progress-index">۰۲</span><span>تأیید کد</span></div>
            <span class="tp-auth-progress-count">۱ / ۲</span>
          </div>
          <div class="tp-auth-intro">
            <span class="tp-auth-overline">شروع مسیر شما</span>
            <h1 id="auth-page-title">ورود یا ثبت‌نام</h1>
            <p class="mu">شماره همراهتان را وارد کنید. اگر حساب داشته باشید وارد می‌شوید و در غیر این صورت پس از تأیید شماره، حساب ساخته می‌شود.</p>
          </div>
          <form id="tp-sms-login-form">
            <div class="tp-field tp-auth-phone-field"><label>شماره همراه</label><input type="tel" value="09123456789"></div>
            <fieldset class="tp-auth-role-field">
              <legend>نوع حساب کاربری</legend>
              <div class="tp-auth-role-grid">
                <label class="tp-auth-role-option"><input type="radio" name="role" checked><span class="tp-auth-role-icon">◎</span><span class="tp-auth-role-copy"><strong>هنرجو</strong><small>یادگیری و پیشرفت ورزشی</small></span><span class="tp-auth-role-check">✓</span></label>
                <label class="tp-auth-role-option"><input type="radio" name="role"><span class="tp-auth-role-icon">◇</span><span class="tp-auth-role-copy"><strong>مربی</strong><small>آموزش و مدیریت هنرجویان</small></span><span class="tp-auth-role-check">✓</span></label>
                <label class="tp-auth-role-option"><input type="radio" name="role"><span class="tp-auth-role-icon">▦</span><span class="tp-auth-role-copy"><strong>باشگاه</strong><small>مدیریت و فعالیت باشگاه</small></span><span class="tp-auth-role-check">✓</span></label>
              </div>
            </fieldset>
            <button class="btn tp-auth-btn" type="submit">ارسال کد تأیید</button>
          </form>
          <p class="tp-auth-footnote">برای ادامه مسیر ورزشی خود، شماره همراهتان را وارد کنید.</p>
        </div>
      </section>
      <aside class="tp-auth-aside"><p class="tp-auth-kicker">فراتر از تمرین</p><h2>مسیر پیشرفتت را در تاتامی پلاس ادامه بده.</h2><p class="mu">فضایی یکپارچه برای هنرجویان، مربیان و باشگاه‌ها.</p></aside>
    </main>`;

  const otpContent = `
    <main class="w tp-auth-layout" data-page-layout="auth" data-auth-design="editorial">
      <section class="tp-auth-main">
        <div class="tp-auth-card">
          <p class="tp-auth-kicker">TATAMI PLUS / تأیید حساب</p>
          <div class="tp-auth-intro"><span class="tp-auth-overline">امنیت حساب شما</span><h1 id="auth-page-title">تأیید شماره همراه</h1><p class="mu tp-otp-intro">کد شش‌رقمی پیامک‌شده را وارد کنید تا شماره همراهتان تأیید شود.</p></div><div class="tp-otp-server-errors"><p>کد واردشده نامعتبر است.</p></div>
          <div class="tp-auth-phone-summary"><span class="tp-auth-phone-label">کد ارسال‌شده به</span><bdi dir="ltr">0912***6789</bdi><a href="#">تغییر شماره</a></div>
          <form id="tp-otp-verify-form" novalidate>
            <div class="tp-field tp-otp-field">
              <label for="id_code">کد تأیید شش‌رقمی</label>
              <div class="tp-otp-control" data-tp-otp-control dir="ltr">
                <div class="tp-otp-slots" aria-hidden="true">
                  <span class="tp-otp-slot" data-tp-otp-slot="0"></span><span class="tp-otp-slot" data-tp-otp-slot="1"></span><span class="tp-otp-slot" data-tp-otp-slot="2"></span><span class="tp-otp-slot" data-tp-otp-slot="3"></span><span class="tp-otp-slot" data-tp-otp-slot="4"></span><span class="tp-otp-slot" data-tp-otp-slot="5"></span>
                </div>
                <input type="text" name="code" id="id_code" maxlength="6" inputmode="numeric" autocomplete="one-time-code" pattern="[0-9۰-۹٠-٩]{6}" dir="ltr" aria-label="کد تأیید شش‌رقمی" aria-describedby="tp-otp-entry-help tp-otp-client-error">
              </div>
              <p class="tp-hint tp-otp-help" id="tp-otp-entry-help">کد را از پیامک کپی کنید یا هر شش رقم آن را وارد کنید. ارقام فارسی و انگلیسی پذیرفته می‌شوند.</p>
              <p class="tp-error-text tp-otp-client-error" id="tp-otp-client-error" role="alert" aria-live="assertive" hidden></p>
            </div>
            <button class="btn tp-auth-btn" type="submit">تأیید و ادامه</button>
          </form>
          <form id="tp-otp-resend-form" class="tp-auth-alt"><button class="btn o s" type="submit">ارسال دوباره کد</button></form>
        </div>
      </section>
      <aside class="tp-auth-aside"><p class="tp-auth-kicker">فراتر از تمرین</p><h2>امنیت حساب شما برای ما مهم است.</h2></aside>
    </main>`;

  const makeDocument = (content, includeCore = true, includeOtp = true) => `<!doctype html>
    <html lang="fa" dir="rtl"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    ${includeCore ? '<style id="tatami-css">' + tatamiCss + '</style>' : ''}
    <style id="auth-css">${authCss}</style>
    ${includeOtp ? '<style id="otp-css">' + otpCss + '</style>' : ''}
    </head><body><div id="app">${content}</div></body></html>`;

  const ctx = await browser.newContext({ viewport: { width: 390, height: 900 }, serviceWorkers: 'block' });
  const page = await ctx.newPage();
  const pageErrors = [];
  page.on('pageerror', error => pageErrors.push(error.message));

  try {
    await page.setContent(makeDocument(loginContent), { waitUntil: 'load' });
    const widths = [320, 360, 390, 768, 1024, 1440];
    const loginMetrics = [];
    for (const width of widths) {
      await page.setViewportSize({ width, height: 900 });
      loginMetrics.push(await page.evaluate(() => {
        const layout = document.querySelector('.tp-auth-layout');
        const card = document.querySelector('.tp-auth-card');
        const small = [...document.querySelectorAll('.tp-auth-role-copy small')];
        return {
          width: innerWidth,
          pageWidth: Math.max(document.documentElement.scrollWidth, document.body.scrollWidth),
          layoutWidth: layout.getBoundingClientRect().width,
          layoutDisplay: getComputedStyle(layout).display,
          cardWidth: card.getBoundingClientRect().width,
          roleColumns: getComputedStyle(document.querySelector('.tp-auth-role-grid')).gridTemplateColumns,
          roleFontSize: Math.min(...small.map(node => parseFloat(getComputedStyle(node).fontSize))),
          roleTextOverflow: small.some(node => node.scrollWidth > node.clientWidth + 1),
          fontFamily: getComputedStyle(card).fontFamily,
          textDirection: getComputedStyle(card).direction
        };
      }));
    }
    S.ok('فرم ورود در ۶ اندازه بدون اسکرول افقی است', loginMetrics.every(x => x.pageWidth <= x.width + 1), JSON.stringify(loginMetrics));
    S.ok('ساختار فرم با CSS سراسری سالم است', loginMetrics.every(x => x.layoutDisplay === 'grid' && x.layoutWidth > 0 && x.cardWidth > 0));
    S.ok('فونت جایگزین فارسی و جهت راست‌به‌چپ اعمال شده است', loginMetrics.every(x => /Tahoma|Vazirmatn|Segoe UI|Noto Sans Arabic/.test(x.fontFamily) && x.textDirection === 'rtl'));
    S.ok('توضیح نقش‌ها بریده یا از کارت خارج نمی‌شود', loginMetrics.every(x => !x.roleTextOverflow && x.roleFontSize >= 11));
    S.ok('چیدمان موبایل باریک تک‌ستونه است', loginMetrics[0].roleColumns.trim().split(/\s+/).length === 1);

    await page.setContent(makeDocument(otpContent), { waitUntil: 'load' });
    await page.setViewportSize({ width: 390, height: 900 });
    await page.addScriptTag({ content: otpJs });
    const enhanced = await page.evaluate(() => ({
      ready: document.querySelector('[data-tp-otp-control]').classList.contains('is-enhanced'),
      slotsDisplay: getComputedStyle(document.querySelector('.tp-otp-slots')).display,
      maxLength: document.querySelector('input[name="code"]').maxLength,
      otpCssReady: getComputedStyle(document.querySelector('[data-tp-otp-control]')).getPropertyValue('--tp-otp-ui-ready').trim()
    }));
    S.ok('CSS مستقل OTP پیش از جاوااسکریپت آماده و شش خانه فعال است', enhanced.ready && enhanced.slotsDisplay === 'grid' && enhanced.maxLength === 6 && enhanced.otpCssReady === '1', JSON.stringify(enhanced));
    const errorPanelBackground = await page.locator('.tp-otp-server-errors').evaluate(node => getComputedStyle(node).backgroundColor);
    S.ok('کادر خطای OTP پس‌زمینهٔ قابل مشاهده دارد', errorPanelBackground !== 'rgba(0, 0, 0, 0)' && errorPanelBackground !== 'transparent', errorPanelBackground);

    const normalized = await page.evaluate(() => {
      const input = document.querySelector('input[name="code"]');
      input.value = '۱۲٣456';
      input.dispatchEvent(new Event('input', { bubbles: true }));
      return {
        value: input.value,
        slots: [...document.querySelectorAll('[data-tp-otp-slot]')].map(node => node.textContent).join('')
      };
    });
    S.ok('ارقام فارسی و عربی به کد لاتین تبدیل می‌شوند', normalized.value === '123456' && normalized.slots === '123456', JSON.stringify(normalized));

    const paste = await page.evaluate(() => {
      const input = document.querySelector('input[name="code"]');
      const transfer = new DataTransfer();
      transfer.setData('text/plain', '۱۲٣456');
      const event = new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData: transfer });
      input.value = '';
      input.dispatchEvent(event);
      return input.value;
    });
    S.ok('Paste کد کامل کار می‌کند', paste === '123456', paste);

    const shortSubmit = await page.evaluate(() => {
      const input = document.querySelector('input[name="code"]');
      const form = document.getElementById('tp-otp-verify-form');
      input.value = '12345';
      input.dispatchEvent(new Event('input', { bubbles: true }));
      const event = new Event('submit', { bubbles: true, cancelable: true });
      form.dispatchEvent(event);
      return { prevented: event.defaultPrevented, message: document.getElementById('tp-otp-client-error').textContent };
    });
    S.ok('ارسال OTP پنج‌رقمی مسدود می‌شود و پیام روشن دارد', shortSubmit.prevented && shortSubmit.message.includes('شش رقم'), JSON.stringify(shortSubmit));

    const fullSubmit = await page.evaluate(() => {
      const input = document.querySelector('input[name="code"]');
      const form = document.getElementById('tp-otp-verify-form');
      input.value = '123456';
      input.dispatchEvent(new Event('input', { bubbles: true }));
      const event = new Event('submit', { bubbles: true, cancelable: true });
      form.dispatchEvent(event);
      return event.defaultPrevented;
    });
    S.ok('کد شش‌رقمی اجازه ارسال به فرم می‌دهد', fullSubmit === false);

    // Failure mode: OTP CSS is unavailable. The real input must remain visible and usable.
    await page.setContent(makeDocument(otpContent, true, false), { waitUntil: 'load' });
    await page.addScriptTag({ content: otpJs });
    const fallback = await page.evaluate(() => {
      const input = document.querySelector('input[name="code"]');
      const slots = document.querySelector('.tp-otp-slots');
      const style = getComputedStyle(input);
      return {
        enhanced: document.querySelector('[data-tp-otp-control]').classList.contains('is-enhanced'),
        slotsHidden: slots.hidden,
        inputVisible: style.display !== 'none' && style.visibility !== 'hidden' && input.getBoundingClientRect().width > 0,
        opacity: style.opacity
      };
    });
    S.ok('در صورت نبود CSS، ورودی بومی OTP همچنان قابل استفاده می‌ماند', !fallback.enhanced && fallback.slotsHidden && fallback.inputVisible, JSON.stringify(fallback));

    // The auth page's core grid, card and Persian font stack must survive a missing global stylesheet.
    await page.setContent(makeDocument(loginContent, false, false), { waitUntil: 'load' });
    const standalone = await page.evaluate(() => {
      const layout = document.querySelector('.tp-auth-layout');
      const card = document.querySelector('.tp-auth-card');
      const roles = document.querySelector('.tp-auth-role-grid');
      return {
        display: getComputedStyle(layout).display,
        direction: getComputedStyle(card).direction,
        font: getComputedStyle(card).fontFamily,
        background: getComputedStyle(card).backgroundImage,
        rolesDisplay: getComputedStyle(roles).display,
        width: layout.getBoundingClientRect().width
      };
    });
    S.ok('ساختار، فونت فارسی و کارت ورود بدون CSS سراسری هم سالم می‌ماند',
      standalone.display === 'grid' && standalone.direction === 'rtl' &&
      /Tahoma|Vazirmatn|Segoe UI|Noto Sans Arabic/.test(standalone.font) &&
      standalone.rolesDisplay === 'grid' && standalone.width > 0,
      JSON.stringify(standalone));

    S.ok('در تست مرورگر خطای JavaScript رخ نداده است', pageErrors.length === 0, pageErrors.join(' | '));
    return S;
  } finally {
    await ctx.close();
  }
}
