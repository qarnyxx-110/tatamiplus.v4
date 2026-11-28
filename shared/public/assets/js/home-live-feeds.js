/* Live Django-backed feeds for the Preview homepage. */
(() => {
  'use strict';

  // Django-backed homepage feeds belong only to the Preview shell. Standalone role PWAs do not expose Django /store or /coaches routes.
  const previewPath = window.location.pathname.replace(/index\.html$/i, '').replace(/\/+$/, '');
  const feeds = Array.from(document.querySelectorAll('[data-tp-home-feed]'));

  const make = (tag, className, text) => {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = String(text);
    return node;
  };

  function showMessage(feed, title, copy, isError = false, onRetry = () => loadFeed(feed)) {
    const box = make('div', 'tp-home-live-feed-empty' + (isError ? ' is-error' : ''));
    if (isError) box.setAttribute('role', 'status');
    box.append(make('strong', '', title), make('p', '', copy));
    if (isError) {
      const retryButton = make('button', 'btn o s', 'تلاش دوباره');
      retryButton.type = 'button';
      retryButton.addEventListener('click', onRetry);
      box.append(retryButton);
    }
    feed.replaceChildren(box);
    feed.dataset.state = isError ? 'error' : 'empty';
  }

  async function loadRss(feed) {
    feed.setAttribute('aria-busy', 'true');
    try {
      const url = new URL(feed.dataset.source || '/rss.xml', window.location.origin);
      if (url.origin !== window.location.origin) throw new Error('Cross-origin RSS blocked');
      const response = await fetch(url.href, { credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/rss+xml, application/xml, text/xml' } });
      if (!response.ok) throw new Error('RSS returned HTTP ' + response.status);
      const xml = new DOMParser().parseFromString(await response.text(), 'application/xml');
      if (xml.querySelector('parsererror') || xml.documentElement.localName !== 'rss') throw new Error('Invalid RSS document');
      const items = Array.from(xml.querySelectorAll('channel > item')).slice(0, Math.max(1, Math.min(6, Number.parseInt(feed.dataset.limit || '4', 10) || 4)));
      if (!items.length) {
        showMessage(feed, 'هنوز خبری منتشر نشده است', 'به‌محض انتشار خبرهای واقعی جودو، آن‌ها را در همین بخش می‌بینید.');
        return;
      }
      const list = make('div', 'tp-judo-news-list');
      items.forEach((item) => {
        const title = item.querySelector('title')?.textContent?.trim();
        const rawLink = item.querySelector('link')?.textContent?.trim();
        if (!title || !rawLink) return;
        let href;
        try { href = new URL(rawLink, response.url); } catch { return; }
        if (!['http:', 'https:'].includes(href.protocol)) return;
        const card = make('article', 'tp-judo-news-item');
        const anchor = make('a', '', title);
        anchor.href = href.href;
        anchor.target = '_blank';
        anchor.rel = 'noopener noreferrer';
        card.append(anchor);
        const rawDescription = item.querySelector('description')?.textContent?.trim();
        if (rawDescription) {
          const plainText = new DOMParser().parseFromString(rawDescription, 'text/html').body.textContent.trim();
          if (plainText) card.append(make('p', 'mu', plainText));
        }
        const date = item.querySelector('pubDate')?.textContent?.trim();
        if (date && Number.isFinite(Date.parse(date))) card.append(make('time', 'mu sm', new Date(date).toLocaleDateString('fa-IR')));
        list.append(card);
      });
      if (list.childElementCount) {
        feed.replaceChildren(list);
        feed.dataset.state = 'ready';
      } else showMessage(feed, 'هنوز خبری منتشر نشده است', 'خبرهای معتبر پس از انتشار از طریق RSS نمایش داده می‌شوند.');
    } catch (error) {
      showMessage(feed, 'خبرها فعلاً در دسترس نیستند', feed.dataset.errorCopy || 'اتصال به فید RSS را بررسی کنید.', true, () => loadRss(feed));
      console.error('[Tatami judo news RSS]', error);
    } finally {
      feed.setAttribute('aria-busy', 'false');
    }
  }

  if (previewPath !== '/preview') {
    feeds.forEach((feed) => {
      showMessage(feed, 'فهرست زنده در این نسخه در دسترس نیست',
        'برای مشاهدهٔ مربیان و محصولات منتشرشده، از پیش‌نمایش وب متصل به سامانه استفاده کنید.');
      feed.setAttribute('aria-busy', 'false');
    });
    return;
  }

  function serverHash(pathname, search) {
    return '#/server/' + encodeURIComponent(pathname + (search || ''));
  }

  function routeCardLinks(card, sourceUrl, layout) {
    const links = card.matches('a[href]') ? [card] : card.querySelectorAll('a[href]');
    links.forEach((link) => {
      const raw = link.getAttribute('href');
      if (!raw) return;
      try {
        const url = new URL(raw, sourceUrl);
        if (url.origin !== window.location.origin) return;
        const isCoachProfile = layout === 'coaches' && /^\/coaches\/\d+\/?$/.test(url.pathname);
        const isStoreProduct = layout === 'products' && /^\/store\/(?!cart(?:\/|$))[^/]+\/?$/.test(url.pathname);
        const isCourse = layout === 'courses' && /^\/club\/course\/[^/]+\/?$/.test(url.pathname);
        const isBlogPost = layout === 'blog' && /^\/blog\/(?:post\/\d+|[^/]+)\/?$/.test(url.pathname);
        if (isCoachProfile || isStoreProduct || isCourse || isBlogPost) {
          link.setAttribute('href', serverHash(url.pathname, url.search));
        }
      } catch {
        // Leave malformed or non-local links unchanged; never invent a destination.
      }
    });
    card.querySelectorAll('img').forEach((image) => {
      image.loading = 'lazy';
      image.decoding = 'async';
    });
  }

  async function loadFeed(feed) {
    const source = feed.dataset.source;
    const selector = feed.dataset.selector;
    const layout = feed.dataset.layout;
    const limit = Math.max(1, Math.min(6, Number.parseInt(feed.dataset.limit || '3', 10) || 3));
    feed.setAttribute('aria-busy', 'true');
    feed.dataset.state = 'loading';

    try {
      if (!source || !selector || !['coaches', 'products', 'courses', 'blog'].includes(layout)) {
        throw new Error('Invalid live feed configuration');
      }
      const url = new URL(source, window.location.origin);
      if (url.origin !== window.location.origin) throw new Error('Cross-origin feed blocked');

      const response = await fetch(url.href, {
        method: 'GET',
        credentials: 'same-origin',
        cache: 'no-store',
        headers: { Accept: 'text/html' }
      });
      if (!response.ok) throw new Error('Django feed returned HTTP ' + response.status);

      const finalUrl = new URL(response.url, window.location.href);
      const expectedPath = { coaches: /^\/coaches\/?$/, products: /^\/store\/?$/, courses: /^\/club\/?$/, blog: /^\/blog\/?$/ }[layout];
      if (finalUrl.origin !== window.location.origin || !expectedPath.test(finalUrl.pathname)) {
        throw new Error('Unexpected Django feed destination');
      }

      const parsed = new DOMParser().parseFromString(await response.text(), 'text/html');
      const sourceItems = Array.from(parsed.querySelectorAll(selector)).slice(0, limit);
      if (sourceItems.length) {
        const listConfig = {
          coaches: ['ul', 'tp-coaches tp-coach-grid', 'مربیان تأییدشده تاتامی پلاس'],
          products: ['div', 'pg tp-product-grid', 'محصولات فروشگاه تاتامی پلاس'],
          courses: ['div', 'pg tp-course-grid', 'دوره‌های منتشرشده باشگاه مجازی'],
          blog: ['div', 'tp-home-blog-list', 'مطالب منتشرشده وبلاگ تاتامی پلاس']
        }[layout];
        const list = make(listConfig[0], listConfig[1]);
        list.setAttribute('aria-label', listConfig[2]);
        sourceItems.forEach((sourceItem) => {
          const item = sourceItem.cloneNode(true);
          routeCardLinks(item, finalUrl, layout);
          list.append(item);
        });
        feed.replaceChildren(list);
        feed.dataset.state = 'ready';
      } else {
        const empty = parsed.querySelector('.tp-state');
        const title = empty?.querySelector('h2, b, strong')?.textContent?.trim();
        const copy = empty?.querySelector('p')?.textContent?.trim();
        showMessage(feed,
          title || feed.dataset.emptyTitle || 'موردی برای نمایش وجود ندارد',
          copy || feed.dataset.emptyCopy || 'برای مشاهدهٔ اطلاعات بیشتر، صفحهٔ این بخش را باز کنید.');
      }
    } catch (error) {
      showMessage(feed,
        feed.dataset.errorTitle || 'محتوا فعلاً در دسترس نیست',
        feed.dataset.errorCopy || 'برای دریافت اطلاعات واقعی، اتصال به سرور را بررسی کنید.',
        true);
      console.error('[Tatami home live feed]', layout, error);
    } finally {
      feed.setAttribute('aria-busy', 'false');
    }
  }

  function scanFeeds(root) {
    [['[data-tp-home-feed]', loadFeed], ['[data-tp-rss-feed]', loadRss]].forEach(([selector, loader]) => {
      const candidates = [];
      if (root && root.nodeType === 1 && root.matches?.(selector)) candidates.push(root);
      if (root && root.querySelectorAll) candidates.push(...root.querySelectorAll(selector));
      candidates.forEach((feed) => {
        if (feed.dataset.tpFeedStarted === 'true') return;
        feed.dataset.tpFeedStarted = 'true';
        loader(feed);
      });
    });
  }

  scanFeeds(document);
  if (typeof MutationObserver !== 'undefined') {
    const observer = new MutationObserver((records) => {
      records.forEach((record) => record.addedNodes.forEach((node) => {
        if (node.nodeType === 1 && node.closest('#app')) scanFeeds(node);
      }));
    });
    observer.observe(document.body, { childList: true, subtree: true });
  }
})();
