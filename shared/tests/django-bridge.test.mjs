import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { chromium } from 'playwright';
import { build, serve, wait } from './helpers.mjs';

const tempRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'tatami-django-bridge-'));
build(tempRoot);
const server = await serve(tempRoot);
const port = new URL(server.url).port;
const base = `http://tatamiplus.ir:${port}`;
const gatewayRoot = fs.mkdtempSync(path.join(os.tmpdir(), 'tatami-test-gateway-'));
const gatewayDir = path.join(gatewayRoot, 'pay', 'authority-test');
fs.mkdirSync(gatewayDir, { recursive: true });
fs.writeFileSync(path.join(gatewayDir, 'index.html'), '<!doctype html><html lang="fa" dir="rtl"><head><meta charset="utf-8"><title>درگاه پرداخت</title></head><body><h1 id="gateway-target">درگاه پرداخت آزمایشی</h1></body></html>');
const gatewayServer = await serve(gatewayRoot);
const gatewayUrl = gatewayServer.url + '/pay/authority-test/';
const failures = [];
let browser = null;
let postMode = 'success';
const gymOwnerPosts = [];
const gymOwnerResponses = [];

const documentHtml = (content, title = 'Django test page') => `<!doctype html>
<html lang="fa" dir="rtl">
<head><meta charset="utf-8"><title>${title}</title><meta name="description" content="bridge test"></head>
<body><div id="app">${content}</div></body></html>`;

const storeForm = (result = '') => `
  ${result ? `<p id="post-result">${result}</p>` : ''}
  <form id="bridge-form" method="post" action="/store/">
    <input type="hidden" name="csrfmiddlewaretoken" value="test-csrf">
    <label for="bridge-value">مقدار</label><input id="bridge-value" name="value" value="test">
    <button id="bridge-submit" type="submit">ارسال فرم</button>
  </form>
  <form id="video-form" method="post" action="/store/" enctype="multipart/form-data" data-video-upload-form>
    <input type="hidden" name="csrfmiddlewaretoken" value="test-csrf">
    <label for="video-file">ویدئو</label><input id="video-file" type="file" name="video_file">
    <button id="video-submit" type="submit">بارگذاری ویدئو</button>
  </form>
  <label for="invite-copy-value">پیوند دعوت</label>
  <input id="invite-copy-value" readonly value="https://tatami.example/coaches/join/ABCD2345/">
  <button id="invite-copy-button" type="button" data-copy-target="invite-copy-value"
          data-copy-feedback="invite-copy-status" data-copy-success="کپی شد">کپی لینک</button>
  <p id="invite-copy-status" role="status" aria-live="polite"></p>`;

try {
  browser = await chromium.launch({
    headless: true,
    args: ['--host-resolver-rules=MAP tatamiplus.ir 127.0.0.1']
  });
  const page = await browser.newPage();
page.on('response', response => {
  const request = response.request();
  const url = new URL(response.url());
  if (url.pathname.startsWith('/gyms/')) {
    gymOwnerResponses.push({method:request.method(),pathname:url.pathname,status:response.status(),from:request.redirectedFrom()?.url()||''});
  }
});
  page.on('pageerror', error => failures.push('browser error: ' + error.message));

  await page.route('**/store/**', async route => {
    const request = route.request();
    if (request.method() === 'GET') {
      const pathname = new URL(request.url()).pathname;
      if (pathname === '/store/cart/') {
        await route.fulfill({
          status: 200,
          contentType: 'text/html; charset=utf-8',
          body: documentHtml('<h1 id="cart-target">سبد خرید Django</h1>', 'سبد خرید')
        });
        return;
      }
      if (/^\/store\/[^/]+\/$/.test(pathname)) {
        await route.fulfill({
          status: 200,
          contentType: 'text/html; charset=utf-8',
          body: documentHtml('<h1 id="product-target">جزئیات محصول Django</h1>', 'جزئیات محصول')
        });
        return;
      }
      const storeUrl = new URL(request.url());
      const queryMarkers = '<output id="store-query-string">' + storeUrl.search + '</output>' +
        '<output id="store-query-value">' + (storeUrl.searchParams.get('query') || '') + '</output>';
      const productCard = '<article class="tp-product-card"><h3>لباس جودو سامکو مدل Approved (سایز S تا XXL)</h3><a href="/store/samko-approved/">مشاهده محصول</a></article>';
      await route.fulfill({
        status: 200,
        contentType: 'text/html; charset=utf-8',
        body: documentHtml(queryMarkers + storeForm() + productCard, 'فروشگاه آزمایشی')
      });
      return;
    }
    if (postMode === 'network-error') {
      await route.abort('failed');
      return;
    }
    if (postMode === 'delayed') {
      await wait(1200);
      try {
        await route.fulfill({
          status: 200,
          contentType: 'text/html; charset=utf-8',
          body: documentHtml(storeForm('پاسخ دیررس فرم'), 'پاسخ دیررس')
        });
      } catch {
        // The XHR may be aborted by the UI.
      }
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: 'text/html; charset=utf-8',
      body: documentHtml(storeForm('فرم با موفقیت به سرور رسید.'), 'نتیجهٔ فرم')
    });
  });

  await page.route('**/checkout/**', async route => {
    const url = new URL(route.request().url());
    if (route.request().method() === 'POST' && url.pathname === '/checkout/pay/') {
      await route.fulfill({
        status: 302,
        headers: { location: gatewayUrl }
      });
      return;
    }
    const content = url.pathname === '/checkout/review/'
      ? '<form id="payment-form" method="post" action="/checkout/pay/"><input type="hidden" name="csrfmiddlewaretoken" value="test-csrf"><button type="submit">پرداخت و ثبت سفارش</button></form>'
      : '<h1 id="checkout-target">' + url.pathname + '</h1>';
    await route.fulfill({
      status: 200,
      contentType: 'text/html; charset=utf-8',
      body: documentHtml(content, 'تسویه‌حساب')
    });
  });

  await page.route('**/orders/**', async route => {
    const pathname = new URL(route.request().url()).pathname;
    await route.fulfill({
      status: 200,
      contentType: 'text/html; charset=utf-8',
      body: documentHtml('<h1 id="orders-target">' + pathname + '</h1>', 'سفارش‌ها')
    });
  });

  await page.route('**/coaches/**', async route => {
    const pathname = new URL(route.request().url()).pathname;
    if (pathname === '/coaches/') {
      await route.fulfill({
        status: 200,
        contentType: 'text/html; charset=utf-8',
        body: documentHtml(
          '<h1 id="coach-target">فهرست مربیان واقعی</h1><ul class="tp-coaches"><li><article class="card tp-coach-card"><div class="b tp-coach-card-copy"><b>سارا احمدی</b><a href="/coaches/42/">مشاهده پروفایل</a></div></article></li></ul>',
          'مربیان'
        )
      });
      return;
    }
    if (pathname === '/coaches/42/') {
      await route.fulfill({status:200,contentType:'text/html; charset=utf-8',body:documentHtml('<h1 id="coach-profile-target">پروفایل واقعی سارا احمدی</h1>','پروفایل مربی')});
      return;
    }
    await route.fulfill({status:404,contentType:'text/html; charset=utf-8',body:documentHtml('پیدا نشد','۴۰۴')});
  });

  const gymPanelMarkup = () =>
    '<h1 id="gym-panel-target">پنل مدیریت باشگاه</h1>' +
    '<form id="gym-placeholder-add" method="post" action="/gyms/panel/coaches/add/">' +
      '<input type="hidden" name="csrfmiddlewaretoken" value="gym-csrf">' +
      '<input name="name" value="مربی مهمان"><input name="phone" value="09120000000">' +
      '<button type="submit">افزودن مربی</button></form>' +
    '<form id="gym-coach-link" method="post" action="/gyms/panel/coaches/link/">' +
      '<input type="hidden" name="csrfmiddlewaretoken" value="gym-csrf">' +
      '<input name="phone" value="09120000001"><button type="submit">اتصال مربی</button></form>' +
    '<form id="gym-placeholder-remove" method="post" action="/gyms/panel/coaches/42/remove/">' +
      '<input type="hidden" name="csrfmiddlewaretoken" value="gym-csrf">' +
      '<button type="submit">حذف مربی متنی</button></form>' +
    '<form id="gym-coach-unlink" method="post" action="/gyms/panel/coaches/42/unlink/">' +
      '<input type="hidden" name="csrfmiddlewaretoken" value="gym-csrf">' +
      '<button type="submit">قطع اتصال مربی</button></form>';

  // Playwright routes only the first URL in a redirect chain. Serve the redirect target
  // from the temporary HTTP root so the XHR follows Django's 302 -> 200 sequence.
  const gymPanelTarget = path.join(tempRoot, 'gyms', 'panel', 'index.html');
  fs.mkdirSync(path.dirname(gymPanelTarget), { recursive: true });
  fs.writeFileSync(gymPanelTarget, documentHtml(gymPanelMarkup(), 'پنل باشگاه'), 'utf8');

  await page.route('**/gyms/**', async route => {
    const request = route.request();
    const pathname = new URL(request.url()).pathname;
    if (request.method() === 'POST') {
      gymOwnerPosts.push({
        pathname,
        csrf: request.headers()['x-csrftoken'] || '',
        body: request.postData() || ''
      });
      if (pathname === '/gyms/new/') {
        await route.fulfill({status:302,headers:{location:'/gyms/panel/'}});
        return;
      }
      await route.fulfill({
        status: 200,
        contentType: 'text/html; charset=utf-8',
        body: documentHtml(gymPanelMarkup(), 'پنل باشگاه')
      });
      return;
    }
    if (pathname === '/gyms/new/') {
      await route.fulfill({
        status: 200,
        contentType: 'text/html; charset=utf-8',
        body: documentHtml(
          '<h1 id="gym-create-target">ساخت باشگاه</h1><form id="gym-create-form" method="post" action="/gyms/new/"><input type="hidden" name="csrfmiddlewaretoken" value="gym-csrf"><input name="name" value="باشگاه آزمایشی"><input name="phone" value="02112345678"><input name="address" value="نشانی آزمایشی"><input name="latitude" value="35.721900"><input name="longitude" value="51.389000"><button type="submit">ثبت باشگاه</button></form>',
          'ساخت باشگاه'
        )
      });
      return;
    }
    if (pathname === '/gyms/panel/') {
      await route.fulfill({
        status: 200,
        contentType: 'text/html; charset=utf-8',
        body: documentHtml(gymPanelMarkup(), 'پنل باشگاه')
      });
      return;
    }
    if (pathname === '/gyms/') {
      await route.fulfill({
        status: 200,
        contentType: 'text/html; charset=utf-8',
        body: documentHtml(
          '<h1 id="gym-directory-target">فهرست باشگاه‌های فعال</h1><a id="gym-detail-link" href="/gyms/42/">مشاهده جزئیات باشگاه</a>',
          'باشگاه‌های فعال'
        )
      });
      return;
    }
    if (/^\/gyms\/[1-9]\d*\/$/.test(pathname)) {
      await route.fulfill({
        status: 200,
        contentType: 'text/html; charset=utf-8',
        body: documentHtml(
          '<a id="gym-list-back" href="/gyms/">بازگشت به فهرست</a><h1 id="gym-detail-target">جزئیات باشگاه فعال</h1>',
          'جزئیات باشگاه'
        )
      });
      return;
    }
    await route.fulfill({
      status: 404,
      contentType: 'text/html; charset=utf-8',
      body: documentHtml('پیدا نشد', '۴۰۴')
    });
  });

  await page.route('**/blog/**', async route => {
    const url = new URL(route.request().url());
    const parts = url.pathname.split('/').filter(Boolean);
    if (parts.length > 1) {
      const slug = decodeURIComponent(parts[1]);
      await route.fulfill({
        status: 200,
        contentType: 'text/html; charset=utf-8',
        body: documentHtml(
          '<a id="blog-back-link" href="/blog/">بازگشت به وبلاگ</a><h1 id="blog-detail-target">' + slug + '</h1>',
          'جزئیات وبلاگ'
        )
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: 'text/html; charset=utf-8',
      body: documentHtml('<h1 id="blog-list-target">مطالب منتشرشده</h1><a id="blog-post-link" href="/blog/uchi-mata/">اوچی‌ماتا</a>', 'وبلاگ')
    });
  });

  await page.route('**/club/**', async route => {
    const url = new URL(route.request().url());
    if (url.pathname === '/club/') {
      await route.fulfill({
        status: 200,
        contentType: 'text/html; charset=utf-8',
        body: documentHtml(
          '<div class="tp-course-grid"><article class="tp-course-card"><h3>آشنایی با فنون پایه جودو</h3><a href="/club/course/judo-foundations-live/">مشاهده دوره</a></article></div><h1 id="club-target">فهرست دوره‌های واقعی</h1>',
          'باشگاه مجازی'
        )
      });
      return;
    }
    if (url.pathname === '/club/course/judo-foundations-live/') {
      await route.fulfill({
        status: 200,
        contentType: 'text/html; charset=utf-8',
        body: documentHtml('<h1 id="course-detail-target">جزئیات واقعی دوره از Django</h1>', 'جزئیات دوره')
      });
      return;
    }
    await route.fulfill({
      status: 404,
      contentType: 'text/html; charset=utf-8',
      body: documentHtml('پیدا نشد', '۴۰۴')
    });
  });

  await page.goto(`${base}/preview/#/store`, { waitUntil: 'load' });
  await page.locator('#bridge-form').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/store/');

  await page.evaluate(() => { location.hash = '#/store?min_price=100.50&max_price=500.75&page=2'; });
  await page.locator('#bridge-form').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/store/');
  assert.equal(
    (await page.locator('#store-query-string').textContent()).trim(),
    '?min_price=100.50&max_price=500.75&page=2'
  );

  await page.evaluate(() => { location.hash = '#/store?min_price=100.999&page=2'; });
  await page.locator('#bridge-form').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/store/');
  assert.equal((await page.locator('#store-query-string').textContent()).trim(), '?page=2');

  await page.evaluate(() => { location.hash = '#/store'; });
  await page.locator('#bridge-form').waitFor({ state: 'visible', timeout: 15000 });

  // Preview product IDs resolve to Django slugs from the real product cards.
  await page.evaluate(() => { location.hash = '#/product/0'; });
  await page.locator('#product-target').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/store/samko-approved/');

  await page.evaluate(() => { location.hash = '#/cart'; });
  await page.locator('#cart-target').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/store/cart/');

  await page.evaluate(() => { location.hash = '#/checkout'; });
  await page.locator('#checkout-target').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/checkout/address/');

  await page.evaluate(() => { location.hash = '#/orders'; });
  await page.locator('#orders-target').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/orders/');

  await page.evaluate(() => { location.hash = '#/store'; });
  await page.locator('#bridge-form').waitFor({ state: 'visible', timeout: 15000 });

  await page.evaluate(() => { location.hash = '#/search?q=' + encodeURIComponent('اوکمی'); });
  await page.waitForFunction(() => document.querySelector('#app h1')?.textContent.trim() === 'جستجو');
  assert.equal(await page.locator('#app a[href^="#/blog/"]').count(), 0);
  assert.match(await page.locator('#app').innerText(), /مقاله‌های منتشرشدهٔ وبلاگ مستقیماً از Django دریافت می‌شوند/);

  await page.evaluate(() => { location.hash = '#/store'; });
  await page.locator('#bridge-form').waitFor({ state: 'visible', timeout: 15000 });

  await page.evaluate(() => {
    Object.defineProperty(navigator, 'clipboard', {
      configurable: true,
      value: { writeText: async (value) => { window.__copiedInviteLink = value; } }
    });
  });
  await page.locator('#invite-copy-button').click();
  await page.waitForFunction(() => window.__copiedInviteLink === 'https://tatami.example/coaches/join/ABCD2345/');
  assert.equal((await page.locator('#invite-copy-button').textContent()).trim(), 'کپی شد');
  assert.equal((await page.locator('#invite-copy-status').textContent()).trim(), 'پیوند دعوت کپی شد.');

  await page.locator('#bridge-submit').click();
  await page.locator('#post-result').waitFor({ state: 'visible' });
  assert.equal((await page.locator('#post-result').textContent()).trim(), 'فرم با موفقیت به سرور رسید.');

  postMode = 'network-error';
  await page.locator('#bridge-submit').click();
  await page.locator('.tp-bridge-submit-error').waitFor({ state: 'visible' });
  assert.equal(await page.locator('#bridge-submit').isEnabled(), true);
  assert.match(await page.locator('.tp-bridge-submit-error').textContent(), /ارتباط با سرور قطع شد/);

  postMode = 'delayed';
  await page.locator('#video-file').setInputFiles({
    name: 'sample.mp4',
    mimeType: 'video/mp4',
    buffer: Buffer.alloc(2 * 1024 * 1024, 1)
  });
  await page.locator('#video-submit').click();
  await page.locator('.tp-bridge-upload-cancel').waitFor({ state: 'visible' });
  await page.locator('.tp-bridge-upload-cancel').click();
  await page.locator('.tp-bridge-submit-error').filter({ hasText: 'بارگذاری ویدئو لغو شد' }).waitFor({ state: 'visible' });
  assert.equal(await page.locator('#video-submit').isEnabled(), true);

  postMode = 'delayed';
  await page.locator('#bridge-submit').click();
  await page.locator('#bridge-form .tp-bridge-submit-status').waitFor({ state: 'visible' });
  await page.evaluate(() => { location.hash = '#/club'; });
  await page.locator('#club-target').waitFor({ state: 'visible', timeout: 15000 });
  await wait(1400);
  assert.equal(await page.locator('#club-target').count(), 1);
  assert.equal(await page.locator('#post-result').count(), 0);

  await page.evaluate(() => { location.hash = '#/academy'; });
  await page.locator('#coach-target').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/coaches/');

  await page.evaluate(() => { location.hash = '#/coaches/sara-ahmadi'; });
  await page.locator('#coach-profile-target').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/coaches/42/');

  await page.evaluate(() => { location.hash = '#/courses/judo-foundations'; });
  await page.locator('#course-detail-target').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/club/course/judo-foundations-live/');

  // The live Preview keeps the legacy clubs map, but exposes the official Django directory separately.
  await page.evaluate(() => { location.hash = '#/clubs'; });
  await page.locator('#tp-live-gyms-link').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#tp-live-gyms-link').getAttribute('href'), '#/gyms');
  await page.locator('#tp-live-gyms-link').click();
  await page.locator('#gym-directory-target').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/gyms/');
  await page.locator('#gym-detail-link').click();
  await page.locator('#gym-detail-target').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/gyms/42/');
  await page.locator('#gym-list-back').click();
  await page.locator('#gym-directory-target').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/gyms/');
  await page.evaluate(() => { location.hash = '#/gyms/42'; });
  await page.locator('#gym-detail-target').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/gyms/42/');
  await page.evaluate(() => { location.hash = '#/gyms/not-a-number/nested'; });
  await page.locator('#gym-directory-target').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/gyms/');

  // Exercise the existing Django OTP -> create -> owner-panel route contract.
  await page.evaluate(() => { location.hash = '#/gyms/new'; });
  await page.locator('#gym-create-form').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/gyms/new/');
  await page.locator('#gym-create-form button[type="submit"]').click();
  try {
    await page.locator('#gym-panel-target').waitFor({ state: 'visible', timeout: 15000 });
  } catch (error) {
    const pageState = await page.evaluate(() => ({hash:location.hash,title:document.title,appText:(document.querySelector('#app')?.innerText||'').slice(0,1200),appPath:document.querySelector('#app')?.dataset.djangoView||''}));
    throw new Error('Gym owner create did not reach the panel: '+JSON.stringify({pageState,posts:gymOwnerPosts,responses:gymOwnerResponses})+'; '+error.message);
  }
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/gyms/panel/');
  assert.equal(gymOwnerPosts.at(-1)?.pathname, '/gyms/new/');
  assert.equal(gymOwnerPosts.at(-1)?.csrf, 'gym-csrf');

  for (const [formId, expectedPath] of [
    ['gym-placeholder-add', '/gyms/panel/coaches/add/'],
    ['gym-coach-link', '/gyms/panel/coaches/link/'],
    ['gym-placeholder-remove', '/gyms/panel/coaches/42/remove/'],
    ['gym-coach-unlink', '/gyms/panel/coaches/42/unlink/']
  ]) {
    await page.locator('#' + formId + ' button[type="submit"]').click();
    await page.locator('#gym-panel-target').waitFor({ state: 'visible', timeout: 15000 });
    assert.equal(gymOwnerPosts.at(-1)?.pathname, expectedPath);
    assert.equal(gymOwnerPosts.at(-1)?.csrf, 'gym-csrf');
  }
  assert.equal(gymOwnerPosts.length, 5, 'Every owner operation must use the same-origin CSRF-enabled bridge');

  await page.evaluate(() => { location.hash = '#/gyms/panel'; });
  await page.locator('#gym-panel-target').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/gyms/panel/');

  await page.evaluate(() => { location.hash = '#/blog'; });
  await page.locator('#blog-list-target').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/blog/');
  await page.locator('#blog-post-link').click();
  await page.locator('#blog-detail-target').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/blog/uchi-mata/');
  await page.locator('#blog-back-link').click();
  await page.locator('#blog-list-target').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/blog/');

  await page.evaluate(() => { location.hash = '#/blog/اوچی-ماتا'; });
  await page.locator('#blog-detail-target').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal((await page.locator('#blog-detail-target').textContent()).trim(), 'اوچی-ماتا');
  assert.equal(
    await page.locator('#app').getAttribute('data-django-view'),
    '/blog/' + encodeURIComponent('اوچی-ماتا') + '/'
  );

  await page.evaluate(() => { location.hash = '#/blog/' + encodeURIComponent('اوچی-ماتا'); });
  await page.locator('#blog-detail-target').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/blog/' + encodeURIComponent('اوچی-ماتا') + '/');

  await page.evaluate(() => { location.hash = '#/blog/one%252Ftwo'; });
  await page.locator('#blog-list-target').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/blog/');

  await page.route('**/auth/**', async route => {
    const url = new URL(route.request().url());
    await route.fulfill({
      status: 200,
      contentType: 'text/html; charset=utf-8',
      body: documentHtml('<h1 id="auth-target">' + url.pathname + url.search + '</h1>', 'احراز هویت آزمایشی')
    });
  });

  const authRoutes = [
    ['#/login', '/auth/login/'],
    ['#/register?role=coach&next=%23%2Fcart', '/auth/login/sms/?role=coach&next=%2Fstore%2Fcart%2F'],
    ['#/role?role=student', '/auth/login/sms/?role=student'],
    ['#/register?role=gym&next=%23%2Fgyms%2Fnew', '/auth/login/sms/?role=gym&next=%2Fgyms%2Fnew%2F'],
    ['#/password-reset', '/auth/password/reset/'],
    ['#/set-password', '/auth/password/set/'],
    ['#/login?next=%23%2Fblog%2Fuchi-mata', '/auth/login/?next=%2Fblog%2Fuchi-mata%2F'],
    ['#/login?next=%23%2Fblog%2F%D8%A7%D9%88%DA%86%DB%8C-%D9%85%D8%A7%D8%AA%D8%A7', '/auth/login/?next=%2Fblog%2F%D8%A7%D9%88%DA%86%DB%8C-%D9%85%D8%A7%D8%AA%D8%A7%2F'],
    ['#/login?next=%23%2Fgyms%2F42', '/auth/login/?next=%2Fgyms%2F42%2F'],
    ['#/login?next=%23%2Fblog%2F..%2Fauth', '/auth/login/'],
    ['#/login?next=%23%2Fblog%2Fone%2Ftwo', '/auth/login/'],
    ['#/login?next=%23%2Fblog%2Fone%25252Ftwo', '/auth/login/']
  ];
  for (const [hash, expected] of authRoutes) {
    await page.evaluate(value => { location.hash = value; }, hash);
    await page.waitForFunction(
      target => document.querySelector('#auth-target')?.textContent.trim() === target,
      expected,
      { timeout: 15000 }
    );
  }

  // Live search must not present local reference/demo products or coach profiles as Django records.
  await page.evaluate(() => { location.hash = '#/search?q=' + encodeURIComponent('عنوان مقاله واقعی'); });
  await page.locator('#app h1').filter({ hasText: 'جستجو' }).waitFor({ state: 'visible' });
  const publishedBlogLink = page.locator('#app a[href="#/blog"]');
  assert.equal(await publishedBlogLink.count(), 1);
  assert.match(await page.locator('#app').innerText(), /در داده‌های محلی نتیجه‌ای پیدا نشد؛ بخش‌های متصل به سامانه را بررسی کنید/);
  assert.match(await page.locator('#app').innerText(), /جست‌وجوی سمت سرور وبلاگ هنوز قرارداد ندارد/);
  assert.equal(await page.locator('#app a[href^="#/blog/"]').count(), 0);
  await publishedBlogLink.click();
  await page.locator('#blog-list-target').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal(await page.locator('#app').getAttribute('data-django-view'), '/blog/');

  await page.evaluate(() => { location.hash = '#/search?q=' + encodeURIComponent('سامکو'); });
  await page.locator('#app h1').filter({ hasText: 'جستجو' }).waitFor({ state: 'visible' });
  assert.equal(await page.locator('#app a[href^="#/product/"]').count(), 0);
  const liveStoreLink = page.locator('#app a[href^="#/store?query="]');
  assert.equal(await liveStoreLink.count(), 1);
  assert.match(await page.locator('#app').innerText(), /قیمت فروش و موجودی ثبت‌شده در Django/);
  await liveStoreLink.click();
  await page.locator('#store-query-value').waitFor({ state: 'visible', timeout: 15000 });
  assert.equal((await page.locator('#store-query-value').textContent()).trim(), 'سامکو');

  await page.evaluate(() => { location.hash = '#/search?q=' + encodeURIComponent('سارا احمدی'); });
  await page.locator('#app h1').filter({ hasText: 'جستجو' }).waitFor({ state: 'visible' });
  assert.equal(await page.locator('#app a[href="#/coaches/sara-ahmadi"]').count(), 0);
  assert.equal(await page.locator('#app a[href="#/coaches"]').count(), 1);
  assert.match(await page.locator('#app').innerText(), /فقط پروفایل‌های عمومی و منتشرشده در Django/);

  // Sample clubs remain searchable, explicitly labelled, and their detail route stays in Preview.
  await page.evaluate(() => { location.hash = '#/search?q=' + encodeURIComponent('ققنوس'); });
  await page.locator('#app a[href="#/club/0"]').waitFor({ state: 'visible' });
  assert.match(await page.locator('#app').innerText(), /داده نمونه · تهران/);

  await page.locator('#app a[href="#/club/0"]').click();
  await page.locator('#app .tp-club-detail').waitFor({ state: 'visible', timeout: 15000 });
  assert.match(await page.locator('#app').innerText(), /باشگاه جودوی ققنوس/);
  assert.match(await page.locator('#app').innerText(), /اطلاعات نمونه/);
  assert.notEqual(await page.locator('#app').getAttribute('data-django-view'), '/club/');

  // The legacy recorded-videos tab is intentionally a local demo until a real backend feed exists.
  await page.evaluate(() => { location.hash = '#/videos'; });
  await page.locator('#app h1').filter({ hasText: 'باشگاه مجازی' }).waitFor({ state: 'visible' });
  assert.match(await page.locator('#app [role="note"]').innerText(), /نسخهٔ پیش‌نمایش/);
  assert.match(await page.locator('#app [role="note"]').innerText(), /دادهٔ نمونه و محلی‌اند/);
  assert.match(await page.locator('#app [role="note"]').innerText(), /از داده‌های واقعی Django دریافت نمی‌شود/);

  // Payment must leave XHR interception so Django's 302 to the external
  // gateway becomes a real top-level browser navigation.
  await page.evaluate(() => { location.hash = '#/server/' + encodeURIComponent('/checkout/review/'); });
  await page.locator('#payment-form').waitFor({ state: 'visible', timeout: 15000 });
  const duplicatePayBlocked = await page.evaluate(() => {
    const form = document.querySelector('#payment-form');
    form.dataset.tpPaymentSubmitting = 'true';
    const duplicate = new Event('submit', { bubbles: true, cancelable: true });
    form.dispatchEvent(duplicate);
    delete form.dataset.tpPaymentSubmitting;
    return duplicate.defaultPrevented;
  });
  assert.equal(duplicatePayBlocked, true, 'A second payment submit must be blocked while the first navigation is pending');
  await page.locator('#payment-form button[type="submit"]').click();
  await page.waitForURL(gatewayUrl, { timeout: 15000 });
  await page.locator('#gateway-target').waitFor({ state: 'visible' });
  assert.equal(new URL(page.url()).origin, gatewayServer.url);
  assert.equal((await page.locator('#gateway-target').textContent()).trim(), 'درگاه پرداخت آزمایشی');

  await page.close();
} catch (error) {
  failures.push(error?.stack || String(error));
} finally {
  if (browser) await browser.close();
  await gatewayServer.close();
  await server.close();
  fs.rmSync(gatewayRoot, { recursive: true, force: true });
  fs.rmSync(tempRoot, { recursive: true, force: true });
}

if (failures.length) throw new Error(failures.join('\n\n'));
console.log('Django Preview bridge browser checks: existing regression passed; gym-owner create/panel/roster forms, blog and public gym routes, live search provenance, sample club routes and video demo notice passed; auth routes: 12/12 passed');
