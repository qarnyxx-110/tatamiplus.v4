/* Django route bridge for the existing Tatami Plus Preview.
 * This file is bundled by shared/build.js into the generated Preview.
 * It uses real same-origin Django pages and native Django forms only.
 */
(() => {
  'use strict';

  const livePreviewHosts = new Set(['tatamiplus.ir', 'www.tatamiplus.ir']);
  const host = location.hostname.toLowerCase();
  const livePreviewHost = livePreviewHosts.has(host);
  const localLivePreview = ['localhost', '127.0.0.1', '[::1]'].includes(host) &&
    (location.port === '8600' || document.documentElement.hasAttribute('data-tp-django-preview'));
  if ((!livePreviewHost && !localLivePreview) || (location.pathname !== '/preview/' && location.pathname !== '/preview')) return;

  // Remove legacy Preview-only identities; production authentication is Django Session only.
  try {
    localStorage.removeItem('tp:users');
    localStorage.removeItem('tp:me');
    localStorage.removeItem('tp:coachapps');
    if (typeof ME !== 'undefined') ME = null;
    if (typeof authUI === 'function') authUI();
  } catch {
    // Storage may be unavailable; route navigation must still work.
  }


  let requestVersion = 0;
  let activePageRequest = null;
  let activePostRequest = null;

  function abortActivePostRequest() {
    if (activePostRequest && activePostRequest.readyState !== XMLHttpRequest.DONE) {
      try { activePostRequest.abort(); } catch { /* Request may have completed between the check and abort. */ }
    }
  }

  const normalize = (value) => String(value || '')
    .normalize('NFKC')
    .replace(/[\u200c\u200e\u200f\sـ،؛,.!؟:()\[\]{}"'’‘`~_\-/]+/g, '')
    .toLocaleLowerCase('fa');

  async function fetchDjangoPage(path, signal) {
    const response = await fetch(path, {
      method: 'GET',
      credentials: 'same-origin',
      cache: 'no-store',
      signal,
      headers: { Accept: 'text/html' }
    });

    const finalUrl = new URL(response.url, location.origin);
    if (finalUrl.origin !== location.origin || !response.ok) {
      throw new Error('Django page is unavailable');
    }

    return new DOMParser().parseFromString(await response.text(), 'text/html');
  }

  const blogArticlePath = /^\/blog\/(?:post\/\d+|[^/]+)\/?$/;

  async function findPublishedArticleUrl(target, signal) {
    const match = /^\/blog\/([^/]+)\/$/.exec(target.pathname);
    if (!match) return null;
    try {
      const slug = decodeURIComponent(match[1]);
      if (!isSafeBlogSlug(slug)) return null;
      const listing = await fetchDjangoPage('/blog/', signal);
      const link = Array.from(listing.querySelectorAll('a[data-blog-slug][href]'))
        .find((item) => item.dataset.blogSlug === slug);
      if (!link) return null;
      const url = new URL(link.getAttribute('href'), location.origin);
      return url.origin === location.origin && /^\/blog\/post\/\d+\/$/.test(url.pathname) ? url : null;
    } catch {
      return null;
    }
  }

  function realProductPath(href) {
    try {
      const url = new URL(href, location.origin);
      if (url.origin !== location.origin) return '';
      if (!/^\/store\/(?!cart(?:\/|$))[^/]+\/?$/.test(url.pathname)) return '';
      return url.pathname + url.search;
    } catch {
      return '';
    }
  }

  async function resolveStoreFilters(params) {
    const query = new URLSearchParams();

    const textQuery = (params.get('query') || '').trim();
    if (textQuery) query.set('query', textQuery);

    ['min_price', 'max_price', 'page'].forEach((key) => {
      const value = (params.get(key) || '').trim();
      const valid = key === 'page' ? /^\d+$/.test(value) : /^\d+(?:\.\d{1,2})?$/.test(value);
      if (value && valid) query.set(key, value);
    });

    const keys = ['category', 'size', 'color', 'training_level', 'sort'];
    if (keys.some((key) => (params.get(key) || '').trim())) {
      try {
        const djangoStore = await fetchDjangoPage('/store/');
        keys.forEach((key) => {
          const value = (params.get(key) || '').trim();
          if (!value) return;

          const select = djangoStore.querySelector('select[name="' + key + '"]');
          if (!select) return;

          const option = Array.from(select.options).find((item) =>
            item.value === value ||
            normalize(item.textContent) === normalize(value)
          );
          if (option && option.value) query.set(key, option.value);
        });
      } catch {
        // Invalid or unavailable server-side choices are not sent to Django.
      }
    }

    const suffix = query.toString();
    return '/store/' + (suffix ? '?' + suffix : '');
  }

  async function resolveRealCourse(rawSlug) {
    try {
      const directory = await fetchDjangoPage('/club/');
      let publishedPath = '';
      directory.querySelectorAll('.tp-course-grid > .tp-course-card').forEach((card) => {
        const link = card.querySelector('a[href*="/club/course/"]');
        if (!link) return;
        try {
          const url = new URL(link.getAttribute('href') || link.href, location.origin);
          const match = /^\/club\/course\/([^/]+)\/?$/.exec(url.pathname);
          if (url.origin === location.origin && match && decodeURIComponent(match[1]) === rawSlug) publishedPath = url.pathname;
        } catch {
          // Ignore malformed links; never invent a course slug.
        }
      });
      if (publishedPath) return publishedPath;
    } catch {
      // Keep the user on the real published course list if lookup is unavailable.
    }
    return '/club/';
  }

  function safeGymPath(parts, params) {
    if (parts[1]) return /^\d+$/.test(parts[1]) ? '/gyms/' + parts[1] + '/' : '/gyms/';
    const query = new URLSearchParams();
    const city = (params.get('city') || '').trim();
    const q = (params.get('query') || '').trim().slice(0, 80);
    const gender = (params.get('gender') || '').trim();
    const radius = (params.get('radius_km') || '').trim();
    if (city) query.set('city', city);
    if (q) query.set('query', q);
    if (['men', 'women'].includes(gender)) query.set('gender', gender);
    if (['2', '5', '10', '25'].includes(radius)) query.set('radius_km', radius);
    ['lat', 'lng'].forEach((key) => {
      const value = (params.get(key) || '').trim();
      const coordinate = Number(value);
      const valid = value !== '' && Number.isFinite(coordinate) &&
        (key === 'lat' ? coordinate >= -90 && coordinate <= 90 : coordinate >= -180 && coordinate <= 180);
      if (valid) query.set(key, coordinate.toFixed(6));
    });
    const suffix = query.toString();
    return '/gyms/' + (suffix ? '?' + suffix : '');
  }

  async function resolveRealCoach(rawId) {
    let coachName = '';
    try {
      if (typeof COACH_DIRECTORY !== 'undefined' && Array.isArray(COACH_DIRECTORY)) {
        const publicCoach = COACH_DIRECTORY.find((coach) => String(coach.slug) === rawId);
        if (publicCoach) coachName = String(publicCoach.displayName || '').trim();
      }
      if (!coachName && typeof COACHES !== 'undefined' && Array.isArray(COACHES)) {
        const bySlug = COACHES.find((coach) => coach.slug === rawId);
        const numericId = /^\d+$/.test(rawId) ? Number(rawId) : -1;
        const coach = bySlug || COACHES[numericId];
        if (coach) coachName = [coach.firstName, coach.lastName].filter(Boolean).join(' ');
      }
    } catch {
      coachName = '';
    }

    if (!coachName) return '/coaches/';

    try {
      const directory = await fetchDjangoPage('/coaches/');
      const matches = [];

      directory.querySelectorAll('.tp-coaches > li').forEach((item) => {
        const copy = item.querySelector('.tp-coach-card-copy');
        const name = (copy?.querySelector('h3') || copy?.querySelector('b'))?.textContent || '';
        if (normalize(name) !== normalize(coachName)) return;

        const href = item.querySelector('a[href]')?.getAttribute('href') || '';
        try {
          const url = new URL(href, location.origin);
          if (url.origin === location.origin && /^\/coaches\/\d+\/?$/.test(url.pathname)) {
            matches.push(url.pathname);
          }
        } catch {
          // Ignore a malformed directory link.
        }
      });

      const uniqueMatches = Array.from(new Set(matches));
      if (uniqueMatches.length === 1) return uniqueMatches[0];
    } catch {
      // The public directory is still the safe destination when no exact profile match exists.
    }

    return '/coaches/';
  }

  async function resolveRealProduct(rawId) {
    const id = Number(rawId);
    if (!Number.isInteger(id) || id < 0) return '/store/';

    let productName = '';
    try {
      if (typeof P !== 'undefined' && P[id] && P[id].n) {
        productName = String(P[id].n);
      }
    } catch {
      productName = '';
    }

    if (!productName) return '/store/';

    try {
      const djangoStore = await fetchDjangoPage('/store/');
      const matches = [];

      djangoStore.querySelectorAll('.tp-product-card').forEach((card) => {
        const title = card.querySelector('h1, h2, h3')?.textContent || '';
        if (normalize(title) !== normalize(productName)) return;

        const link = card.querySelector('a[href*="/store/"]');
        const path = link && realProductPath(link.getAttribute('href') || link.href);
        if (path) matches.push(path);
      });

      const uniqueMatches = Array.from(new Set(matches));
      if (uniqueMatches.length === 1) return uniqueMatches[0];
    } catch {
      // A failed lookup must not fall back to local demo product details.
    }

    return '/store/?query=' + encodeURIComponent(productName);
  }

  function isSafeBlogSlug(value) {
    return /^[\p{L}\p{M}\p{N}_-]+$/u.test(String(value || ''));
  }

  function nextPathFromHash(value) {
    const raw = String(value || '');
    if (!raw.startsWith('#/')) return '';

    const route = raw.slice(2).split('?')[0].split('/').filter(Boolean);
    switch (route[0]) {
      case 'cart': return '/store/cart/';
      case 'checkout': return '/checkout/address/';
      case 'store': return '/store/';
      case 'coaches': return '/coaches/';
      case 'clubs':
      case 'gyms': return '/gyms/';
      case 'club': return route[1] && /^\d+$/.test(route[1]) ? '/gyms/' + route[1] + '/' : '/club/';
      case 'blog': {
        if (route.length === 1) return '/blog/';
        if (route.length !== 2) return '';
        let slug = '';
        try { slug = decodeURIComponent(route[1]); } catch { return ''; }
        if (!isSafeBlogSlug(slug)) return '';
        return '/blog/' + slug + '/';
      }
      case 'courses':
      case 'club':
      case 'episode': return '/club/';
      case 'gems': return '/account/gems/';
      case 'profile':
      case 'my-profile': return '/account/';
      case 'orders': return '/orders/';
      default: return '';
    }
  }

  async function resolveKnownRoute(route, parts, params) {
    if (route === 'cart') return '/store/cart/';
    if (route === 'checkout') return '/checkout/address/';
    if (route === 'store') return resolveStoreFilters(params);

    if (route === 'product') return resolveRealProduct(parts[1] || params.get('id') || '');

    if (route === 'login' || route === 'register' || route === 'role') {
      const query = new URLSearchParams();
      const role = params.get('role');
      const backendRole = role === 'club' ? 'gym' : role;
      if (backendRole && !['student', 'coach', 'gym'].includes(backendRole)) return '';
      if (backendRole) query.set('role', backendRole);

      const next = nextPathFromHash(params.get('next') || params.get('next_url'));
      if (next) query.set('next', next);

      const suffix = query.toString();
      const target = route === 'login' ? '/auth/login/' : '/auth/login/sms/';
      return target + (suffix ? '?' + suffix : '');
    }

    if (route === 'password-reset') return '/auth/password/reset/';
    if (route === 'set-password') return '/auth/password/set/';
    if (route === 'coach-invite') return '/coaches/join/';
    if (route === 'blog') {
      if (parts.length === 1) return '/blog/';
      if (parts.length !== 2) return '/blog/';
      let slug = '';
      try { slug = decodeURIComponent(parts[1]); } catch { return '/blog/'; }
      if (!isSafeBlogSlug(slug)) return '/blog/';
      if (['ukemi-first-lesson', 'judo-for-kids'].includes(slug)) {
        try {
          const listing = await fetchDjangoPage('/blog/');
          const matches = Array.from(listing.querySelectorAll('.d-s > a.rec[href]')).map((a) => {
            try { return new URL(a.getAttribute('href'), location.origin); } catch { return null; }
          }).filter((url) => url && url.origin === location.origin && blogArticlePath.test(url.pathname));
          const alias = slug === 'ukemi-first-lesson' ? ['اوکمی', 'ukemi'] : ['جودو برای کودکان', 'کودکان', 'children'];
          const matched = Array.from(listing.querySelectorAll('.d-s > a.rec[href]')).filter((a) => {
            const text = normalize(a.textContent);
            return alias.some((term) => text.includes(normalize(term)));
          });
          if (matched.length === 1) {
            const url = new URL(matched[0].getAttribute('href'), location.origin);
            if (url.origin === location.origin && blogArticlePath.test(url.pathname)) return url.pathname;
          }
          if (!matches.length) return '/blog/';
        } catch { return '/blog/'; }
        return '/blog/';
      }
      return '/blog/' + encodeURIComponent(slug) + '/';
    }

    if (route === 'academy') return '/coaches/';
    if (route === 'clubs' || route === 'gyms') return safeGymPath(parts, params);
    if (route === 'coaches') {
      return parts[1] ? resolveRealCoach(parts[1]) : '/coaches/';
    }
    if (route === 'instructor') {
      return parts[1] ? resolveRealCoach(parts[1]) : '/coaches/';
    }
    if (route === 'coach-apply') return '/coaches/apply/';
    if (route === 'coach-application') return '/coaches/application/';
    if (route === 'courses') {
      return parts[1] ? resolveRealCourse(parts[1]) : '/club/';
    }
    if (route === 'episode') {
      const lesson = /^([a-z0-9-]+)-lesson-\d+$/.exec(parts[1] || '');
      return lesson ? resolveRealCourse(lesson[1]) : '/club/';
    }
    if (route === 'club') return parts[1] ? safeGymPath(['gyms', parts[1]], params) : '/club/';
    if (route === 'gems') return '/account/gems/';
    if (route === 'profile' || route === 'my-profile') return '/account/';
    if (route === 'orders') return '/orders/';

    // Maps, dashboards, live coach, AI and other unsupported modules remain in Preview.
    return '';
  }

  let activeDjangoView = false;
  let currentServerUrl = new URL('/', location.origin);

  function isHiddenDjangoSection(url) {
    if (url.origin !== location.origin) return false;
    if (!allowed('courses') && /^\/club(?:\/|$)/.test(url.pathname)) return true;
    if (!allowed('tournaments') && /^\/tournaments?(?:\/|$)/.test(url.pathname)) return true;
    const hashRoute = url.hash.match(/^#\/([^/?]+)/)?.[1];
    return APP.hiddenRoutes?.includes(hashRoute);
  }

  function isAllowedDjangoUrl(value) {
    let url;
    try { url = value instanceof URL ? value : new URL(value, location.origin); } catch { return false; }
    if (url.origin !== location.origin) return false;
    return url.pathname === '/' ||
      /^\/(store|checkout|payment|orders|auth|accounts|account|blog|club|coach|coaches|gyms)(\/|$)/.test(url.pathname);
  }

  function serverHashForUrl(value) {
    const url = value instanceof URL ? value : new URL(value, location.origin);
    return '#/server/' + encodeURIComponent(url.pathname + url.search);
  }

  let djangoStylesReady;
  let gymStylesReady;

  function loadDjangoStylesheet(href) {
    return new Promise((resolve) => {
      const link = document.createElement('link');
      link.rel = 'stylesheet';
      link.href = href;
      link.dataset.tpDjangoStyle = href;
      link.addEventListener('load', resolve, { once: true });
      link.addEventListener('error', resolve, { once: true });
      document.head.append(link);
    });
  }

  function ensureDjangoStyles() {
    if (!djangoStylesReady) {
      const styles = [
        '/static/css/tatami.css',
        '/static/css/backend-templates.css',
        '/static/css/module-pages.css',
        '/static/css/reference-store.css'
      ];
      djangoStylesReady = Promise.all(styles.map(loadDjangoStylesheet));
    }
    return djangoStylesReady;
  }

  function ensureClubMapScript(root) {
    if (!root.querySelector('#tp-clubs-map, #tp-club-detail-map')) return;
    if (typeof window.__tpInitClubMap === 'function') {
      window.__tpInitClubMap(root);
      return;
    }
    if (document.querySelector('script[data-tp-clubs-map]')) return;
    const script = document.createElement('script');
    script.src = '/static/js/clubs-map.js';
    script.async = true;
    script.dataset.tpClubsMap = 'true';
    script.addEventListener('load', () => window.__tpInitClubMap?.(root), { once: true });
    document.body.append(script);
  }

  async function addPublishedRelatedPosts(root, articleUrl) {
    const article = root.querySelector('article.tp-article');
    if (!article || root.querySelector('#related-posts-title')) return;
    try {
      const listing = await fetchDjangoPage('/blog/');
      const current = new URL(articleUrl, location.origin).pathname.replace(/\/$/, '');
      const entries = Array.from(listing.querySelectorAll('.d-s > a.rec[href]')).map((link) => {
        try {
          if (article.dataset.blogSlug && link.dataset.blogSlug === article.dataset.blogSlug) return null;
          const url = new URL(link.getAttribute('href'), location.origin);
          if (url.origin !== location.origin || !blogArticlePath.test(url.pathname) || url.pathname.replace(/\/$/, '') === current) return null;
          return { url, title: link.querySelector('b')?.textContent?.trim() || link.textContent.trim(), summary: link.querySelector('span')?.textContent?.trim() || '' };
        } catch { return null; }
      }).filter((entry) => entry && entry.title).slice(0, 3);
      if (!entries.length || !activeDjangoView || currentServerUrl.pathname.replace(/\/$/, '') !== current) return;
      const section = document.createElement('section');
      section.className = 'd-s';
      section.setAttribute('aria-labelledby', 'related-posts-title');
      const heading = document.createElement('h2');
      heading.id = 'related-posts-title';
      heading.textContent = 'مطالب مرتبط';
      section.append(heading);
      entries.forEach((entry) => {
        const anchor = document.createElement('a');
        anchor.className = 'rec';
        anchor.href = entry.url.pathname;
        const title = document.createElement('b');
        title.textContent = entry.title;
        anchor.append(title);
        if (entry.summary) {
          const summary = document.createElement('span');
          summary.textContent = entry.summary;
          anchor.append(summary);
        }
        section.append(anchor);
      });
      article.after(section);
    } catch {
      // The article remains readable if a related-content lookup is unavailable.
    }
  }

  function showBridgeMessage(title, detail) {
    const root = document.querySelector('#app');
    if (!root) return;
    root.setAttribute('aria-busy', 'false');
    delete root.dataset.loading;
    const box = document.createElement('section');
    box.className = 'w tp-state';
    box.setAttribute('role', 'alert');
    const heading = document.createElement('b');
    heading.textContent = title;
    const paragraph = document.createElement('p');
    paragraph.textContent = detail;
    const retry = document.createElement('button');
    retry.type = 'button';
    retry.className = 'btn o';
    retry.textContent = 'تلاش دوباره';
    retry.addEventListener('click', () => handlePreviewRoute());
    box.append(heading, paragraph, retry);
    root.replaceChildren(box);
  }

  function enhanceDjangoPage(root) {
    const productGrid = root.querySelector('.tp-product-grid:not(.tp-reference-grid)');
    if (productGrid && productGrid.dataset.giPriority !== 'true') {
      const cards = Array.from(productGrid.querySelectorAll('.tp-product-card'));
      const isJudogi = (card) => /لباس\s*جودو|لباس\s*جودوی|judogi/i.test(card.querySelector('h2,h3')?.textContent || card.querySelector('a[aria-label]')?.getAttribute('aria-label') || '');
      cards.sort((a, b) => Number(isJudogi(b)) - Number(isJudogi(a)));
      cards.forEach((card) => {
        if (isJudogi(card)) card.dataset.productPriority = 'judogi';
        productGrid.append(card);
      });
      productGrid.dataset.giPriority = 'true';
    }
    const filterForm = root.querySelector('form.tp-store-filter');
    const filterCount = root.querySelector('[data-filter-count]');
    if (filterForm && filterCount) {
      const queryInput = filterForm.querySelector('input[name="query"]');
      if (queryInput && !queryInput.placeholder) queryInput.placeholder = 'نام محصول، لباس جودو یا دسته‌بندی…';
      const updateFilterCount = () => {
        const count = Array.from(filterForm.elements).filter(field => field.matches('select,input:not([type="hidden"]):not([type="submit"])'))
          .filter((field) => String(field.value || '').trim() !== '').length;
        filterCount.textContent = count ? '(' + count.toLocaleString('fa-IR') + ')' : '';
        filterCount.setAttribute('aria-label', count ? count.toLocaleString('fa-IR') + ' فیلتر فعال' : 'فیلتر فعالی وجود ندارد');
      };
      updateFilterCount();
      filterForm.addEventListener('input', updateFilterCount);
      filterForm.addEventListener('change', updateFilterCount);
    }
    root.querySelectorAll('.tp-course-card').forEach((card) => {
      const summary = card.querySelector('[data-course-card-summary]');
      const episodes = Array.from(card.querySelectorAll('[data-course-card-episode]'));
      if (!summary || !episodes.length) return;
      const seconds = episodes.reduce((sum, row) => sum + Math.max(0, Number(row.dataset.durationSeconds || 0)), 0);
      const watchable = episodes.filter((row) => row.dataset.canWatch === 'true').length;
      summary.textContent = Math.floor(seconds / 60).toLocaleString('fa-IR') + ' دقیقه · ' + watchable.toLocaleString('fa-IR') + ' جلسهٔ قابل‌تماشا';
    });
    const courseEpisodes = Array.from(root.querySelectorAll('[data-course-episode]'));
    const courseSummary = root.querySelector('[data-course-summary]');
    if (courseSummary) {
      const seconds = courseEpisodes.reduce((sum, row) => sum + Math.max(0, Number(row.dataset.durationSeconds || 0)), 0);
      const watchable = courseEpisodes.filter((row) => row.dataset.canWatch === 'true').length;
      courseSummary.querySelector('b').textContent = Math.floor(seconds / 60).toLocaleString('fa-IR') + ' دقیقه · ' + watchable.toLocaleString('fa-IR') + ' جلسه';
    }
    root.querySelectorAll('[data-copy-target]').forEach((button) => {
      if (button.dataset.tpCopyBound === 'true') return;
      button.dataset.tpCopyBound = 'true';
      button.addEventListener('click', async () => {
        const targetId = button.dataset.copyTarget;
        const field = targetId && root.querySelector('[id="' + targetId + '"]');
        if (!field) return;
        const feedbackId = button.dataset.copyFeedback;
        const feedback = feedbackId && root.querySelector('[id="' + feedbackId + '"]');
        const value = 'value' in field ? field.value : field.textContent.trim();
        let copied = false;

        try {
          if (navigator.clipboard && typeof navigator.clipboard.writeText === 'function') {
            await navigator.clipboard.writeText(value);
            copied = true;
          }
        } catch {
          // Clipboard access may be blocked in insecure contexts or by browser permissions.
        }

        if (!copied) {
          try {
            field.focus();
            if (typeof field.select === 'function') field.select();
            copied = document.execCommand('copy');
          } catch {
            copied = false;
          }
        }

        if (copied) {
          button.textContent = button.dataset.copySuccess || 'کپی شد';
          if (feedback) feedback.textContent = 'پیوند دعوت کپی شد.';
        } else {
          if (feedback) feedback.textContent = 'کپی خودکار انجام نشد؛ پیوند را انتخاب و به‌صورت دستی کپی کنید.';
          if (typeof field.select === 'function') {
            field.focus();
            field.select();
          }
        }
      });
    });

    root.querySelectorAll('[data-gallery-select]').forEach((button) => {
      if (button.dataset.tpBound === 'true') return;
      button.dataset.tpBound = 'true';
      button.addEventListener('click', () => {
        const gallery = button.closest('[data-product-gallery]');
        const image = gallery && gallery.querySelector('[data-gallery-main-image]');
        const figure = gallery && gallery.querySelector('[data-gallery-main]');
        if (!image || !figure || !button.dataset.src) return;
        image.src = button.dataset.src;
        image.alt = button.dataset.alt || '';
        figure.classList.add('ok');
        gallery.querySelectorAll('[data-gallery-select]').forEach((item) => {
          const active = item === button;
          item.classList.toggle('is-active', active);
          item.setAttribute('aria-pressed', String(active));
        });
      });
    });

    root.querySelectorAll('[data-toggle]').forEach((button) => {
      if (button.dataset.tpBound === 'true') return;
      button.dataset.tpBound = 'true';
      button.addEventListener('click', () => {
        const panel = document.getElementById(button.dataset.toggle);
        if (!panel) return;
        const open = panel.classList.toggle('open');
        button.setAttribute('aria-expanded', String(open));
        if (open) panel.querySelector('select,input,button')?.focus();
      });
    });

    root.querySelectorAll('select[name="sort"]').forEach((select) => {
      if (select.dataset.tpBound === 'true') return;
      select.dataset.tpBound = 'true';
      select.addEventListener('change', () => {
        if (select.form && typeof select.form.requestSubmit === 'function') select.form.requestSubmit();
      });
    });

    root.querySelectorAll('form[data-quantity-form]').forEach((form) => {
      if (form.dataset.tpBound === 'true') return;
      form.dataset.tpBound = 'true';
      const input = form.querySelector('input[name="quantity"]');
      if (!input) return;
      form.querySelectorAll('[data-qty-step]').forEach((button) => {
        button.hidden = false;
        button.addEventListener('click', () => {
          const min = Number(input.min || 1);
          const max = input.max ? Number(input.max) : Infinity;
          const current = Number(input.value || min);
          const step = Number(button.dataset.qtyStep || 0);
          input.value = String(Math.max(min, Math.min(max, current + step)));
          input.dispatchEvent(new Event('input', { bubbles: true }));
        });
      });
    });

    const updateCartTotals = () => {
      const lines = Array.from(root.querySelectorAll('[data-cart-line]'));
      if (!lines.length) return;
      let total = 0;
      lines.forEach((line) => {
        const raw = (line.querySelector('input[name="quantity"]')?.value || '0').replace(/[۰-۹]/g, d => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(d))).replace(/[٠-٩]/g, d => String('٠١٢٣٤٥٦٧٨٩'.indexOf(d)));
        const quantity = Math.max(0, Number(raw));
        const amount = Math.max(0, Number(line.dataset.unitPrice || 0)) * quantity;
        total += amount;
        const display = amount.toLocaleString('fa-IR');
        const lineTotal = line.querySelector('[data-line-total]');
        if (lineTotal) lineTotal.textContent = display;
        const price = line.dataset.unitPrice;
        const unit = Number(price).toLocaleString('fa-IR');
        const label = quantity.toLocaleString('fa-IR');
        const calculation = line.querySelector('[data-line-calculation]');
        if (calculation) calculation.textContent = unit + ' × ' + label;
      });
      const cartTotal = root.querySelector('[data-cart-total]');
      if (cartTotal) cartTotal.textContent = total.toLocaleString('fa-IR');
    };
    root.querySelectorAll('[data-cart-line] input[name="quantity"]').forEach((input) => {
      input.addEventListener('input', updateCartTotals);
      input.addEventListener('change', updateCartTotals);
    });

    const otp = root.querySelector('#id_code');
    if (otp) {
      otp.inputMode = 'numeric';
      otp.autocomplete = 'one-time-code';
      otp.maxLength = 5;
      otp.pattern = '[0-9۰-۹٠-٩]{5}';
    }
    const phone = root.querySelector('#id_phone');
    if (phone) {
      phone.type = 'tel';
      phone.inputMode = 'tel';
      phone.autocomplete = 'tel';
      phone.dir = 'ltr';
    }
  }

  const previewHeader = document.querySelector('body > header');
  const previewActions = previewHeader?.querySelector('.hb');
  const previewDrawerActions = document.getElementById('mndf');
  const menuButton = document.getElementById('mnb');
  const navigationStatus = document.createElement('div');
  navigationStatus.className = 'sr';
  navigationStatus.setAttribute('role', 'status');
  document.body.append(navigationStatus);
  previewHeader?.setAttribute('data-django-session', '');
  document.getElementById('hgem')?.remove();
  document.getElementById('cc')?.remove();

  function syncDjangoHeader(serverDocument) {
    const serverHeader = serverDocument.querySelector('[data-django-header]');
    const serverDrawerActions = serverDocument.querySelector('[data-django-drawer-actions]');
    if (!serverHeader || !serverDrawerActions || !previewActions || !previewDrawerActions || !menuButton) return;
    const buttons = [...serverHeader.querySelectorAll('[data-django-header-action]')];
    if (!buttons.some(button => button.id === 'hbu')) return;
    previewActions.querySelectorAll('#hbu, [data-django-header-action]').forEach(button => button.remove());
    const gem = buttons.find(button => button.id === 'hgem');
    if (gem) previewActions.prepend(gem.cloneNode(true));
    menuButton.before(...buttons.filter(button => button !== gem).map(button => button.cloneNode(true)));
    previewDrawerActions.replaceChildren(...[...serverDrawerActions.children].map(action => action.cloneNode(true)));
    previewHeader.dataset.djangoSession = 'ready';
  }

  function loadDjangoHeader() {
    if (!previewHeader || previewHeader.dataset.djangoSession) return;
    previewHeader.dataset.djangoSession = 'loading';
    fetchDjangoPage('/').then((serverDocument) => {
      if (previewHeader.dataset.djangoSession === 'loading') syncDjangoHeader(serverDocument);
    }).catch(() => {}).finally(() => {
      if (previewHeader.dataset.djangoSession === 'loading') previewHeader.dataset.djangoSession = '';
    });
  }

  function enhanceLegacyCoachProfile(root, pathname) {
    const match = /^\/coaches\/(\d+)\/$/.exec(pathname);
    if (!match) return;
    const page = root.querySelector('main.page-main');
    const name = page?.querySelector(':scope > h1');
    const bio = page?.querySelector(':scope > .coach-bio');
    if (!name || !bio) return;

    const headline = page.querySelector(':scope > .page-copy')?.textContent.trim();
    const profile = document.createElement('main');
    profile.className = 'w tp-coach-profile-page';
    profile.innerHTML = `
      <header class="tp-coach-portfolio-hero">
        <figure class="tp-coach-portrait">
          <div class="tp-coach-portrait-placeholder">
            <svg viewBox="0 0 40 40" fill="currentColor" aria-hidden="true"><circle cx="20" cy="10" r="6"/><path d="M7 36c1-10 5-16 13-16s12 6 13 16z"/></svg>
            <span>تصویر مربی در دسترس نیست</span>
          </div>
        </figure>
        <div class="tp-coach-portfolio-copy">
          <span class="tag g">مربی تأییدشده</span>
          <h1></h1>
          <p class="tp-coach-profile-headline" hidden></p>
          <div class="tp-coach-profile-tags" hidden></div>
          <div class="tp-cluster">
            <a class="btn" data-coach-courses>دوره‌های این مربی</a>
            <a class="btn o" href="/coaches/">فهرست مربیان</a>
          </div>
        </div>
      </header>
      <div class="tp-coach-profile-sections">
        <section class="d-c" aria-labelledby="coach-bio-title">
          <h2 id="coach-bio-title">معرفی مربی</h2>
          <div class="mu" data-coach-bio></div>
        </section>
      </div>`;
    profile.querySelector('h1').textContent = name.textContent.trim();
    profile.querySelector('[data-coach-courses]').href = '/club/coach/' + match[1] + '/';
    if (headline && headline !== 'نامشخص') {
      const intro = profile.querySelector('.tp-coach-profile-headline');
      intro.textContent = headline;
      intro.hidden = false;
    }
    bio.querySelector('.empty-index')?.remove();
    bio.querySelectorAll('p').forEach((item) => { if (!item.textContent.trim()) item.remove(); });
    const biography = profile.querySelector('[data-coach-bio]');
    if (bio.textContent.trim() && bio.textContent.trim() !== 'نامشخص') biography.append(...bio.childNodes);
    else biography.textContent = 'معرفی مربی هنوز منتشر نشده است.';
    page.replaceWith(profile);

    void fetchDjangoPage('/coaches/').then((directory) => {
      if (!profile.isConnected) return;
      const card = directory.querySelector(`.tp-coaches > li a[href="${pathname}"]`)?.closest('li');
      if (!card) return;

      const tags = profile.querySelector('.tp-coach-profile-tags');
      card.querySelectorAll('.tp-coach-card-copy .tag').forEach((item) => {
        const label = item.textContent.trim();
        if (!label || label === 'نامشخص') return;
        const tag = document.createElement('span');
        tag.className = 'tag';
        tag.textContent = label;
        tags.append(tag);
      });
      tags.hidden = !tags.childElementCount;

      const source = card.querySelector('figure img')?.getAttribute('src');
      if (!source) return;
      const imageUrl = new URL(source, location.origin);
      if (!/^https?:$/.test(imageUrl.protocol)) return;
      const portrait = profile.querySelector('.tp-coach-portrait');
      const placeholder = portrait.firstElementChild;
      const image = document.createElement('img');
      image.className = 'tp-coach-portrait-image';
      image.alt = profile.querySelector('h1').textContent;
      image.addEventListener('load', () => placeholder.hidden = true, { once: true });
      image.addEventListener('error', () => image.remove(), { once: true });
      image.src = imageUrl.href;
      portrait.append(image);
    }).catch(() => { /* The biography still works if the public directory is unavailable. */ });
  }

  function renderDjangoDocument(markup, finalUrl) {
    const documentFromServer = new DOMParser().parseFromString(markup, 'text/html');
    syncDjangoHeader(documentFromServer);
    const remoteApp = documentFromServer.querySelector('#app');
    const localApp = document.querySelector('#app');
    if (!remoteApp || !localApp) {
      throw new Error('The server response did not contain a Django content area.');
    }

    const clonedApp = remoteApp.cloneNode(true);
    const messages = documentFromServer.querySelector('.tp-msgs');
    if (messages) clonedApp.insertBefore(messages.cloneNode(true), clonedApp.firstChild);
    localApp.replaceWith(clonedApp);

    currentServerUrl = finalUrl instanceof URL ? finalUrl : new URL(finalUrl, location.origin);
    activeDjangoView = true;
    clonedApp.dataset.djangoView = currentServerUrl.pathname;
    document.title = documentFromServer.title || 'تاتامی پلاس';
    const description = documentFromServer.querySelector('meta[name="description"]');
    const localDescription = document.querySelector('meta[name="description"]');
    if (description && localDescription) localDescription.content = description.content;

    ensureClubMapScript(clonedApp);
    enhanceDjangoPage(clonedApp);
    enhanceLegacyCoachProfile(clonedApp, currentServerUrl.pathname);
    if (APP.hiddenRoutes?.length) {
      clonedApp.querySelectorAll('a[href]').forEach((link) => {
        try {
          if (isHiddenDjangoSection(new URL(link.getAttribute('href'), currentServerUrl))) link.remove();
        } catch { /* Ignore malformed links. */ }
      });
    }
    if (blogArticlePath.test(currentServerUrl.pathname)) void addPublishedRelatedPosts(clonedApp, currentServerUrl.href);
    if (typeof tpRevealInView === 'function') tpRevealInView(clonedApp);
    if (clonedApp.querySelector('[data-reference-store]')) {
      const script = document.createElement('script');
      script.src = '/static/js/reference-store.js';
      script.async = false;
      document.head.append(script);
    }
    if (clonedApp.querySelector('[data-product-gallery], [data-product-form], [data-product-tabs], [data-coach-belt], [data-coach-portrait]')) {
      const script = document.createElement('script');
      script.src = '/static/js/module-pages.js';
      script.async = false;
      document.head.append(script);
    }
    if (clonedApp.querySelector('[data-home-feed]')) {
      const script = document.createElement('script');
      script.src = '/static/js/home-restored.js';
      script.async = false;
      document.head.append(script);
    }
    clonedApp.setAttribute('aria-busy', 'false');
  }

  async function loadDjangoPath(path, version, expectedHash) {
    let target;
    try { target = new URL(path, location.origin); } catch { return; }
    if (isHiddenDjangoSection(target)) {
      location.replace('#/');
      return;
    }
    if (!isAllowedDjangoUrl(target)) return;

    abortActivePostRequest();
    activePageRequest?.abort();
    const request = new AbortController();
    activePageRequest = request;
    const stylesReady = ensureDjangoStyles();
    if (expectedHash.startsWith('#/server/')) {
      const section = target.pathname.split('/')[1];
      const navRoute = target.pathname.startsWith('/account/gems/') ? 'gems' : { club: 'courses' }[section] || section;
      tpUpdateNavigation(navRoute);
    }

    const app = document.querySelector('#app');
    if (app) {
      app.setAttribute('aria-busy', 'true');
      app.dataset.loading = 'true';
      const status = document.createElement('p');
      status.className = 'w tp-state';
      status.textContent = 'در حال دریافت اطلاعات…';
      navigationStatus.textContent = status.textContent;
      status.setAttribute('aria-hidden', 'true');
      app.replaceChildren(status);
      window.scrollTo(0, 0);
    }

    try {
      const options = {
        method: 'GET',
        credentials: 'same-origin',
        cache: 'no-store',
        signal: request.signal,
        headers: { Accept: 'text/html' }
      };
      let response = await fetch(target.href, options);
      if (response.status === 404 && blogArticlePath.test(target.pathname)) {
        const publishedUrl = await findPublishedArticleUrl(target, request.signal);
        if (publishedUrl) response = await fetch(publishedUrl.href, options);
      }
      const finalUrl = new URL(response.url, target.href);
      if (finalUrl.origin !== location.origin || !isAllowedDjangoUrl(finalUrl)) {
        throw new Error('The server redirected to an unsupported address.');
      }
      if (!response.ok) {
        throw new Error('Django returned HTTP ' + response.status);
      }
      const markup = await response.text();
      await stylesReady;
      if (version !== requestVersion || expectedHash !== location.hash) return;
      if (/^\/gyms(?:\/|$)/.test(finalUrl.pathname) && /href=["']\/static\/css\/gyms\.css["']/.test(markup)) {
        gymStylesReady ??= loadDjangoStylesheet('/static/css/gyms.css');
        await gymStylesReady;
      }
      if (version !== requestVersion || expectedHash !== location.hash) return;
      renderDjangoDocument(markup, finalUrl);
      if (app) delete app.dataset.loading;
    } catch (error) {
      if (version !== requestVersion || expectedHash !== location.hash) return;
      activeDjangoView = true;
      if (app) {
        delete app.dataset.loading;
        app.setAttribute('aria-busy', 'false');
      }
      const detail = error && error.message && error.message.startsWith('Django returned HTTP ')
        ? 'سرور پاسخ ناموفق داد. کد پاسخ: ' + error.message.replace('Django returned HTTP ', '')
        : 'ارتباط با صفحهٔ واقعی Django برقرار نشد. اتصال را بررسی کنید و دوباره تلاش کنید.';
      showBridgeMessage('این بخش فعلاً از سرور دریافت نشد', detail);
    } finally {
      if (activePageRequest === request) {
        activePageRequest = null;
        navigationStatus.textContent = '';
      }
    }
  }

  function navigateToDjangoUrl(value) {
    let url;
    try { url = value instanceof URL ? value : new URL(value, currentServerUrl); } catch { return false; }
    if (!isAllowedDjangoUrl(url)) return false;
    const nextHash = serverHashForUrl(url);
    if (location.hash === nextHash) {
      const version = ++requestVersion;
      loadDjangoPath(url.href, version, nextHash);
    } else {
      location.hash = nextHash;
    }
    return true;
  }

  async function handlePreviewRoute() {
    const hash = location.hash;
    activePageRequest?.abort();
    if (!hash.startsWith('#/')) {
      ++requestVersion;
      abortActivePostRequest();
      activeDjangoView = false;
      loadDjangoHeader();
      return;
    }

    const version = ++requestVersion;
    abortActivePostRequest();
    const routeText = hash.slice(2);
    const separator = routeText.indexOf('?');
    const routePath = separator < 0 ? routeText : routeText.slice(0, separator);
    const queryText = separator < 0 ? '' : routeText.slice(separator + 1);
    const parts = routePath.split('/').filter(Boolean).map((part) => {
      try { return decodeURIComponent(part); } catch { return part; }
    });
    const route = parts[0] || '';
    const params = new URLSearchParams(queryText);

    if (route === 'server') {
      const serverPath = parts[1] || '/';
      await loadDjangoPath(serverPath, version, hash);
      return;
    }

    let target = resolveKnownRoute(route, parts, params);
    if (target && typeof target.then === 'function') target = await target;

    if (version !== requestVersion || hash !== location.hash) return;
    if (!target) {
      activeDjangoView = false;
      loadDjangoHeader();
      return;
    }
    await loadDjangoPath(target, version, hash);
  }

  // Keep the Preview shell and its original navigation visible. Django supplies
  // the real page content, forms, session, CSRF and business data in-place.
  document.addEventListener('click', (event) => {
    if (event.defaultPrevented || event.button !== 0 ||
        event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const source = event.target;
    const element = source && source.nodeType === 1 ? source : source && source.parentElement;
    const selector = activeDjangoView ? 'body > header a[href], #mnd a[href], #app a[href]' : 'body > header a[href], #mnd a[href]';
    const link = element?.closest?.(selector);
    if (!link || link.hasAttribute('download') || (link.target && link.target.toLowerCase() !== '_self')) return;

    const rawHref = link.getAttribute('href') || '';
    if (!rawHref || rawHref.startsWith('#/')) return;
    let target;
    try { target = new URL(rawHref, currentServerUrl); } catch { return; }
    if (target.origin === location.origin && target.pathname === '/' && !target.search && !target.hash) {
      event.preventDefault();
      location.hash = '#/';
      return;
    }
    if (target.pathname === currentServerUrl.pathname && target.search === currentServerUrl.search &&
        target.hash) {
      event.preventDefault();
      const anchorId = decodeURIComponent(target.hash.slice(1));
      const anchor = anchorId ? document.getElementById(anchorId) : null;
      if (anchor) anchor.scrollIntoView({ behavior: 'smooth', block: 'start' });
      else if (!anchorId) window.scrollTo({ top: 0, behavior: 'smooth' });
      return;
    }
    if (!isAllowedDjangoUrl(target)) return;

    event.preventDefault();
    event.stopImmediatePropagation();
    const drawer = document.getElementById('mnd');
    if (drawer?.open) drawer.close();
    navigateToDjangoUrl(target);
  }, true);

  document.addEventListener('submit', (event) => {
    const form = event.target;
    if (!form || form.tagName !== 'FORM') return;

    if (!activeDjangoView && (form.id === 'rg-f' || form.id === 'lg-f')) {
      event.preventDefault();
      event.stopImmediatePropagation();
      location.hash = '#/login';
      return;
    }
    if (!activeDjangoView || !document.querySelector('#app')?.contains(form) ||
        (form.target && form.target.toLowerCase() !== '_self')) return;

    const method = String(form.method || 'get').toUpperCase();
    let action;
    try {
      action = new URL(form.getAttribute('action') || currentServerUrl.href, currentServerUrl);
    } catch { return; }
    if (!isAllowedDjangoUrl(action)) return;

    // Django's pay view redirects to an external gateway. Keep this one POST
    // as a native top-level navigation; XHR cannot safely follow a cross-origin
    // payment redirect and would leave the customer stranded after order creation.
    // Guard a second submit while the browser is navigating: the pay endpoint
    // creates an order per POST and must not receive duplicate clicks from this form.
    if (method === 'POST' && action.pathname === '/checkout/pay/') {
      if (form.dataset.tpPaymentSubmitting === 'true') {
        event.preventDefault();
        event.stopImmediatePropagation();
        return;
      }
      form.dataset.tpPaymentSubmitting = 'true';
      form.setAttribute('aria-busy', 'true');
      form.querySelectorAll('button[type="submit"],input[type="submit"]').forEach((node) => {
        node.setAttribute('aria-disabled', 'true');
        node.classList.add('is-loading');
      });
      return;
    }

    event.preventDefault();
    event.stopImmediatePropagation();

    if (method === 'GET') {
      const query = new URLSearchParams(action.search);
      const formData = new FormData(form);
      for (const [key, value] of formData.entries()) {
        if (typeof value === 'string') query.append(key, value);
      }
      action.search = query.toString();
      navigateToDjangoUrl(action);
      return;
    }
    if (method !== 'POST' || activePostRequest) return;

    let formData;
    try { formData = event.submitter ? new FormData(form, event.submitter) : new FormData(form); }
    catch { formData = new FormData(form); }

    form.querySelectorAll('.tp-bridge-submit-status').forEach((item) => item.remove());
    const submitControls = Array.from(form.elements).filter(node => node.type === 'submit')
      .map((node) => ({ node, wasDisabled: node.disabled }));
    submitControls.forEach(({ node }) => { node.disabled = true; node.classList.add('is-loading'); });
    form.setAttribute('aria-busy', 'true');

    const statusArea = document.createElement('div');
    statusArea.className = 'tp-bridge-submit-status';
    const status = document.createElement('p');
    status.className = 'tp-hint';
    status.setAttribute('role', 'status');
    status.setAttribute('aria-live', 'polite');
    status.textContent = 'در حال ارسال اطلاعات به سامانه...';
    statusArea.append(status);

    const isVideoUpload = form.hasAttribute('data-video-upload-form') || !!form.querySelector('[data-video-upload-form]');
    const request = new XMLHttpRequest();
    const submittedVersion = requestVersion;
    const submittedHash = location.hash;
    const isCurrentRequest = () =>
      submittedVersion === requestVersion && submittedHash === location.hash;
    const releaseControls = (removeStatus) => {
      submitControls.forEach(({ node, wasDisabled }) => {
        if (!node.isConnected) return;
        node.disabled = wasDisabled;
        node.classList.remove('is-loading');
      });
      if (form.isConnected) form.removeAttribute('aria-busy');
      if (removeStatus && statusArea.isConnected) statusArea.remove();
      if (activePostRequest === request) activePostRequest = null;
    };
    let cancelUpload = null;
    const showInlineFailure = (message) => {
      releaseControls(false);
      status.className = 'tp-error-text tp-bridge-submit-error';
      status.setAttribute('role', 'alert');
      status.setAttribute('aria-live', 'assertive');
      status.textContent = message;
      if (cancelUpload) cancelUpload.remove();
    };

    if (isVideoUpload) {
      cancelUpload = document.createElement('button');
      cancelUpload.type = 'button';
      cancelUpload.className = 'btn o s tp-bridge-upload-cancel';
      cancelUpload.textContent = 'لغو بارگذاری';
      cancelUpload.addEventListener('click', () => {
        if (request.readyState === XMLHttpRequest.DONE) return;
        cancelUpload.disabled = true;
        status.textContent = 'در حال لغو بارگذاری...';
        request.abort();
      });
      statusArea.append(cancelUpload);
    }
    form.append(statusArea);

    request.open('POST', action.href, true);
    request.withCredentials = true;
    request.setRequestHeader('Accept', 'text/html');
    const csrf = form.querySelector('input[name="csrfmiddlewaretoken"]');
    if (csrf && csrf.value) request.setRequestHeader('X-CSRFToken', csrf.value);

    request.upload.addEventListener('progress', (progress) => {
      if (!isCurrentRequest() || !progress.lengthComputable || progress.total <= 0) return;
      const percent = Math.round((progress.loaded / progress.total) * 100);
      status.textContent = (isVideoUpload ? 'بارگذاری ویدئو: ' : 'ارسال اطلاعات: ') +
        percent.toLocaleString('fa-IR') + '٪';
    });

    request.addEventListener('load', () => {
      if (!isCurrentRequest()) {
        releaseControls(true);
        return;
      }
      const finalUrl = new URL(request.responseURL || action.href, action.href);
      if (finalUrl.origin !== location.origin) {
        showInlineFailure('سرور درخواست را به نشانی پشتیبانی‌نشده هدایت کرد. صفحه را تازه کنید.');
        return;
      }
      // Logout is shared by student, coach and gym accounts. Only its successful
      // same-origin redirect to the public Preview shell should trigger a full reload.
      const isLogoutAction = action.pathname.replace(/\/+$/, '') === '/accounts/logout';
      const isSuccessfulResponse = request.status >= 200 && request.status < 400;
      const isPreviewShell = finalUrl.pathname === '/' || /^\/preview\/?$/.test(finalUrl.pathname);
      if (isLogoutAction && isSuccessfulResponse && isPreviewShell) {
        releaseControls(true);
        window.location.assign(finalUrl.href);
        return;
      }
      if (!isAllowedDjangoUrl(finalUrl)) {
        showInlineFailure('سرور درخواست را به نشانی پشتیبانی‌نشده هدایت کرد. صفحه را تازه کنید.');
        return;
      }
      if (request.status < 200 || request.status >= 400) {
        showInlineFailure('سامانه درخواست را نپذیرفت (HTTP ' + request.status + '). ورودی‌ها را بررسی و دوباره تلاش کنید.');
        return;
      }

      const finalHash = serverHashForUrl(finalUrl);
      const samePath = finalUrl.pathname === action.pathname && finalUrl.search === action.search;
      try {
        renderDjangoDocument(request.responseText || '', finalUrl);
        if (!samePath && location.hash !== finalHash) {
          history.pushState(null, '', finalHash);
          window.scrollTo(0, 0);
        }
        releaseControls(true);
      } catch {
        showInlineFailure('پاسخ دریافت شد، اما قالب HTML قابل شناسایی نبود. صفحه را تازه کنید.');
      }
    });

    request.addEventListener('error', () => {
      if (!isCurrentRequest()) {
        releaseControls(true);
        return;
      }
      showInlineFailure('ارتباط با سرور قطع شد. اتصال را بررسی کنید و دوباره ارسال کنید.');
    });

    request.addEventListener('abort', () => {
      if (!isCurrentRequest()) {
        releaseControls(true);
        return;
      }
      showInlineFailure(isVideoUpload
        ? 'بارگذاری ویدئو لغو شد. فایل را بررسی کنید و در صورت نیاز دوباره ارسال کنید.'
        : 'ارسال اطلاعات لغو شد. می‌توانید دوباره تلاش کنید.');
    });

    activePostRequest = request;
    request.send(formData);
  }, true);

  window.addEventListener('hashchange', handlePreviewRoute);
  handlePreviewRoute();
})();
