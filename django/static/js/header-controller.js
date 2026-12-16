/* Tatami Plus unified public header controller v1.3.2 + cart counter persistence fix v1.0.0. */
(() => {
  'use strict';
  if (window.__TP_HEADER_UNIFIED_V131__) return;
  window.__TP_HEADER_UNIFIED_V131__ = true;

  const header = document.querySelector('body > header');
  if (!header) return;

  const isPreview = header.hasAttribute('data-tp-header-shell');
  if (isPreview) {
    const unverifiedGem = document.getElementById('hgem');
    if (unverifiedGem) unverifiedGem.hidden = true;
  }
  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const faNumber = value => new Intl.NumberFormat('fa-IR', { maximumFractionDigits: 0 }).format(value);

  function routeNavigationKey(route) {
    const aliases = {
      '': 'home',
      cart: 'store',
      checkout: 'store',
      product: 'store',
      orders: 'store',
      payment: 'store',
      club: 'gyms',
      clubs: 'gyms',
      'nutrition-coaches': 'specialist-services',
      'sports-clinics': 'specialist-services',
      'sports-psychologists': 'specialist-services',
      academy: 'coaches',
      instructor: 'coaches',
      'online-coach': 'coaches',
      'coach-apply': 'coaches',
      'coach-application': 'coaches'
    };
    if (Object.prototype.hasOwnProperty.call(aliases, route)) return aliases[route];
    const normalizedRoute = route || 'home';
    return EXPECTED_NAVIGATION_KEYS.has(normalizedRoute) ? normalizedRoute : '';
  }

  const EXPECTED_NAVIGATION_KEYS = new Set([
    'home', 'store', 'game', 'quizzes', 'coaches', 'specialist-services',
    'gyms', 'courses', 'blog', 'sponsors', 'search', 'gems'
  ]);

  function pathNavigationKey(pathname) {
    const path = String(pathname || '/').replace(/\/+$/, '') || '/';
    if (path === '/' || path === '/preview') return 'home';
    if (path === '/game') return 'game';
    if (/^\/(?:store|checkout|payment|orders)(?:\/|$)/.test(path)) return 'store';
    if (/^\/quizzes(?:\/|$)/.test(path)) return 'quizzes';
    if (/^\/(?:coaches|coach)(?:\/|$)/.test(path)) return 'coaches';
    if (/^\/services(?:\/|$)/.test(path)) return 'specialist-services';
    if (/^\/(?:courses|virtual-club)(?:\/|$)/.test(path)) return 'courses';
    if (/^\/club\/virtual(?:\/|$)/.test(path)) return 'courses';
    if (/^\/(?:gyms|clubs|club)(?:\/|$)/.test(path)) return 'gyms';
    if (/^\/blog(?:\/|$)/.test(path)) return 'blog';
    if (/^\/(?:account\/gems|gems)(?:\/|$)/.test(path)) return 'gems';
    if (/^\/sponsors(?:\/|$)/.test(path)) return 'sponsors';
    if (/^\/search(?:\/|$)/.test(path)) return 'search';
    return '';
  }

  function currentNavigationKey() {
    if (location.hash.startsWith('#/')) {
      const routeParts = location.hash.slice(2).split(/[?#]/, 1)[0].split('/').filter(Boolean);
      if (routeParts[0] === 'server' && routeParts[1]) {
        try {
          const serverPath = decodeURIComponent(routeParts.slice(1).join('/'));
          return pathNavigationKey(new URL(serverPath, location.origin).pathname);
        } catch (_) {
          return '';
        }
      }
      return routeNavigationKey(routeParts[0] || '');
    }
    return pathNavigationKey(location.pathname);
  }

  function navKeyForLink(link) {
    if (link.dataset.navKey) return link.dataset.navKey === 'quiz' ? 'quizzes' : link.dataset.navKey;
    const href = link.getAttribute('href');
    if (!href) return '';
    try {
      const url = new URL(href, location.href);
      if (url.origin !== location.origin) return '';
      if (url.hash.startsWith('#/')) {
        const route = url.hash.slice(2).split(/[/?#]/, 1)[0] || '';
        return routeNavigationKey(route);
      }
      return pathNavigationKey(url.pathname);
    } catch (_) {
      return '';
    }
  }

  function updateActiveNavigation() {
    const active = currentNavigationKey();
    ['#nv', '#nvd'].forEach(selector => {
      const nav = $(selector, header) || $(selector);
      if (!nav) return;
      $$('a[href]', nav).forEach(link => {
        const isActive = !!active && navKeyForLink(link) === active;
        link.classList.toggle('on', isActive);
        if (isActive) link.setAttribute('aria-current', 'page');
        else link.removeAttribute('aria-current');
      });
    });
    const desktopNav = $('#nv', header) || $('#nv');
    const moreMenu = desktopNav && desktopNav.querySelector('details.tp-nav-more');
    if (moreMenu) {
      moreMenu.classList.toggle('tp-has-active', !!moreMenu.querySelector('a.on'));
      const summary = moreMenu.querySelector('summary');
      if (summary) summary.setAttribute('aria-expanded', String(moreMenu.open));
    }
  }

  function ensureCartCounter(cartLink) {
    if (!cartLink) return null;
    let counter = $('#cc', cartLink);
    if (!counter) {
      counter = document.createElement('b');
      counter.id = 'cc';
      counter.className = 'tp-cart-header-count';
      counter.setAttribute('aria-hidden', 'true');
      cartLink.append(counter);
    }
    return counter;
  }

  function setCartCount(count) {
    const cartLink = $('#hcart', header);
    const counter = ensureCartCounter(cartLink);
    if (!cartLink || !counter || !Number.isFinite(count) || count < 0) return;
    const normalized = Math.floor(count);
    counter.textContent = normalized > 0 ? faNumber(normalized) : '';
    cartLink.setAttribute('aria-label', normalized > 0 ? `سبد خرید، ${faNumber(normalized)} کالا` : 'سبد خرید');
    cartLink.dataset.cartCount = String(normalized);
    cartLink.setAttribute('aria-live', 'polite');
    cartLink.setAttribute('aria-atomic', 'true');
  }

  function normalizeDigits(value) {
    return String(value || '')
      .replace(/[۰-۹]/g, digit => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(digit)))
      .replace(/[٠-٩]/g, digit => String('٠١٢٣٤٥٦٧٨٩'.indexOf(digit)));
  }

  async function readServerCartCount() {
    const response = await fetch('/store/cart/', {
      method: 'GET',
      credentials: 'same-origin',
      cache: 'no-store',
      headers: { Accept: 'text/html' }
    });
    if (!response.ok) return null;
    const finalUrl = new URL(response.url || '/store/cart/', location.origin);
    if (finalUrl.origin !== location.origin || finalUrl.pathname.replace(/\/+$/, '') !== '/store/cart') return null;
    const html = await response.text();
    const page = new DOMParser().parseFromString(html, 'text/html');
    const lines = $$('[data-cart-line]', page);
    if (lines.length) {
      let total = 0;
      let hasQuantity = false;
      lines.forEach(line => {
        const input = $('input[name="quantity"]', line);
        if (!input) return;
        hasQuantity = true;
        const parsed = Number.parseInt(normalizeDigits(input.value), 10);
        if (Number.isFinite(parsed) && parsed > 0) total += parsed;
      });
      return hasQuantity ? total : lines.length;
    }
    if ($('.tp-cart-empty', page)) return 0;
    return null;
  }

  let cartRequest = null;
  let cartRefreshQueued = false;
  let cartRefreshTimer = 0;
  function refreshCartCount() {
    if (cartRequest) {
      cartRefreshQueued = true;
      return cartRequest;
    }
    cartRequest = readServerCartCount()
      .then(count => { if (count !== null) setCartCount(count); })
      .catch(() => { /* Keep the last known count during a temporary network/server failure. */ })
      .finally(() => {
        cartRequest = null;
        if (cartRefreshQueued) {
          cartRefreshQueued = false;
          window.setTimeout(refreshCartCount, 100);
        }
      });
    return cartRequest;
  }

  function scheduleCartRefresh(delay = 220) {
    window.clearTimeout(cartRefreshTimer);
    cartRefreshTimer = window.setTimeout(refreshCartCount, delay);
  }

  let previewSessionSyncPromise = null;
  let lastPreviewSessionSyncAt = 0;
  async function syncPreviewSessionActions(force = false) {
    if (!isPreview) return;
    if (!force && header.dataset.tpHeaderSynced === 'true') return;
    if (previewSessionSyncPromise) return previewSessionSyncPromise;
    previewSessionSyncPromise = (async () => {
    const actions = $('.hb', header);
    const menuButton = $('#mnb', header);
    const drawer = $('#mnd');
    const drawerActions = $('#mndf');
    if (!actions || !menuButton || !drawer || !drawerActions) return;

    try {
      // /services/ is the stable, public Django page; the site's root URL may rewrite to /preview/.
      const response = await fetch('/services/', {
        method: 'GET',
        credentials: 'same-origin',
        cache: 'no-store',
        headers: { Accept: 'text/html' }
      });
      if (!response.ok) return;
      const finalUrl = new URL(response.url || '/services/', location.origin);
      if (finalUrl.origin !== location.origin || !finalUrl.pathname.startsWith('/services/')) return;
      const serverPage = new DOMParser().parseFromString(await response.text(), 'text/html');
      const serverHeader = $('[data-django-header]', serverPage);
      const serverDrawerActions = $('[data-django-drawer-actions]', serverPage);
      if (!serverHeader || !serverDrawerActions) return;

      const serverCart = $('#hcart', serverHeader);
      const serverAccount = $('#hbu', serverHeader);
      if (!serverCart || !serverAccount) return;

      const gem = $('#hgem', serverHeader)?.cloneNode(true) || null;
      const currentCartLink = $('#hcart', header);
      const currentCartCounter = currentCartLink ? $('#cc', currentCartLink) : null;
      const currentCartCountRaw = currentCartLink?.dataset.cartCount
        ?? normalizeDigits(currentCartCounter?.textContent);
      const currentCartCount = Number.parseInt(currentCartCountRaw, 10);
      const cart = serverCart.cloneNode(true);
      // Keep the Preview's established route bridge; it resolves #/cart to the same Django cart.
      cart.setAttribute('href', '#/cart');
      const account = serverAccount.cloneNode(true);
      const register = $('.tp-header-register', serverHeader)?.cloneNode(true) || null;
      const orderedActions = [gem, cart, account, register].filter(Boolean);
      actions.replaceChildren(...orderedActions, menuButton);
      // Session sync replaces #hcart with server markup. Carry over the last verified count
      // so the blank server-side badge cannot erase it after an otherwise successful refresh.
      if (Number.isFinite(currentCartCount) && currentCartCount >= 0) setCartCount(currentCartCount);
      drawerActions.replaceChildren(...Array.from(serverDrawerActions.children, node => node.cloneNode(true)));
      header.dataset.tpHeaderSynced = 'true';
      header.dataset.djangoSession = 'ready';
      lastPreviewSessionSyncAt = Date.now();
    } catch (_) {
      // Preserve the last known server state if the Django shell is temporarily unavailable.
    }
    })();
    try { await previewSessionSyncPromise; }
    finally { previewSessionSyncPromise = null; }
  }

  let previewSessionSyncTimer = 0;
  function schedulePreviewSessionSync(delay = 900, force = true) {
    if (!isPreview) return;
    window.clearTimeout(previewSessionSyncTimer);
    previewSessionSyncTimer = window.setTimeout(() => {
      // Avoid excessive requests during rapid client-side rendering.
      if (force || Date.now() - lastPreviewSessionSyncAt > 15000) syncPreviewSessionActions(force);
    }, delay);
  }

  function initDrawer() {
    const dialog = $('#mnd');
    const button = $('#mnb', header);
    const closeButton = $('#mnx', dialog || document);
    if (!dialog || !button) return;
    button.hidden = false;
    button.setAttribute('aria-label', 'باز کردن منوی اصلی');
    if (!dialog.hasAttribute('aria-labelledby')) dialog.setAttribute('aria-label', 'منوی اصلی');

    if (typeof dialog.showModal === 'function') {
      // Existing Preview and Django scripts already bind the native showModal trigger.
      dialog.addEventListener('close', () => {
        button.setAttribute('aria-expanded', 'false');
        button.setAttribute('aria-label', 'باز کردن منوی اصلی');
      });
      button.addEventListener('click', () => {
        if (dialog.open) {
          button.setAttribute('aria-expanded', 'true');
          button.setAttribute('aria-label', 'بستن منوی اصلی');
        }
      });
      dialog.addEventListener('click', event => {
        if (event.target === dialog && dialog.open) { dialog.close(); return; }
        const link = event.target && event.target.closest ? event.target.closest('a[href]') : null;
        if (link && dialog.open) dialog.close();
      });
      if (closeButton) closeButton.addEventListener('click', () => { if (dialog.open) dialog.close(); });
      return;
    }

    if (button.dataset.tpDrawerFallbackBound === 'true') return;
    button.dataset.tpDrawerFallbackBound = 'true';
    dialog.classList.add('tp-drawer-fallback');
    dialog.setAttribute('role', 'dialog');
    dialog.setAttribute('aria-modal', 'true');

    let previousFocus = null;
    const focusable = () => $$('a[href],button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])', dialog)
      .filter(node => !node.hidden && node.getAttribute('aria-hidden') !== 'true');
    const closeFallback = () => {
      if (!dialog.hasAttribute('open')) return;
      dialog.removeAttribute('open');
      dialog.classList.remove('tp-drawer-fallback');
      document.documentElement.classList.remove('tp-drawer-fallback-open');
      button.setAttribute('aria-expanded', 'false');
      button.setAttribute('aria-label', 'باز کردن منوی اصلی');
      if (previousFocus && typeof previousFocus.focus === 'function') previousFocus.focus();
      previousFocus = null;
    };
    const openFallback = () => {
      previousFocus = document.activeElement;
      dialog.classList.add('tp-drawer-fallback');
      dialog.setAttribute('open', '');
      document.documentElement.classList.add('tp-drawer-fallback-open');
      button.setAttribute('aria-expanded', 'true');
      button.setAttribute('aria-label', 'بستن منوی اصلی');
      const first = focusable()[0];
      if (first) first.focus();
      else dialog.focus();
    };

    button.addEventListener('click', openFallback);
    dialog.addEventListener('click', event => {
      if (event.target === dialog) closeFallback();
      const link = event.target && event.target.closest ? event.target.closest('a[href]') : null;
      if (link) closeFallback();
    });
    if (closeButton) closeButton.addEventListener('click', closeFallback);
    document.addEventListener('pointerdown', event => {
      if (!dialog.hasAttribute('open')) return;
      if (dialog.contains(event.target) || event.target === button) return;
      closeFallback();
    }, true);
    dialog.addEventListener('keydown', event => {
      if (event.key === 'Escape') {
        event.preventDefault();
        closeFallback();
        return;
      }
      if (event.key !== 'Tab') return;
      const items = focusable();
      if (!items.length) { event.preventDefault(); dialog.focus(); return; }
      const first = items[0], last = items[items.length - 1];
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus(); }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus(); }
    });
  }


  function initDesktopMoreMenu() {
    const nav = $('#nv', header) || $('#nv');
    if (!nav) return;
    const menu = nav.querySelector('details.tp-nav-more');
    if (!menu || menu.dataset.tpBound === '1') return;
    menu.dataset.tpBound = '1';
    const summary = menu.querySelector('summary');
    if (!summary) return;
    const syncExpanded = () => summary.setAttribute('aria-expanded', String(menu.open));
    menu.addEventListener('toggle', syncExpanded);
    syncExpanded();
    document.addEventListener('pointerdown', event => {
      if (menu.open && !menu.contains(event.target)) menu.open = false;
    });
    menu.addEventListener('click', event => {
      const target = event.target;
      const link = target instanceof Element ? target.closest('a[href]') : null;
      if (link) menu.open = false;
    });
    document.addEventListener('keydown', event => {
      if (event.key !== 'Escape' || !menu.open) return;
      event.preventDefault();
      menu.open = false;
      summary.focus();
    });
  }

  function initHeaderScrollState() {
    const sync = () => header.classList.toggle('tp-header-scrolled', window.scrollY > 24);
    sync();
    window.addEventListener('scroll', sync, { passive: true });
  }

  function initHeaderFeedback() {
    if (typeof MutationObserver !== 'function') return;
    let lastCartText = null;
    let lastGemText = null;
    const pulse = (element, className) => {
      if (!element) return;
      element.classList.remove(className);
      void element.offsetWidth;
      element.classList.add(className);
      window.setTimeout(() => element.classList.remove(className), 700);
    };
    const scan = () => {
      const counter = $('#cc', header);
      if (counter) {
        const value = counter.textContent.trim();
        if (lastCartText !== null && value && value !== lastCartText) pulse(counter, 'tp-cart-count-pop');
        lastCartText = value;
      }
      const gemValue = $('.tp-gem-header-value', header);
      if (gemValue) {
        const value = gemValue.textContent.trim();
        if (lastGemText !== null && value && value !== '—' && value !== lastGemText) {
          pulse(gemValue.closest('.tp-gem-header') || gemValue, 'tp-gem-updated');
        }
        lastGemText = value;
      }
    };
    scan();
    const observer = new MutationObserver(scan);
    observer.observe(header, { childList: true, characterData: true, subtree: true });
  }

  function observeCartChanges() {
    const app = $('#app');
    if (app && typeof MutationObserver === 'function') {
      let timer = 0;
      const observer = new MutationObserver(() => {
        window.clearTimeout(timer);
        timer = window.setTimeout(() => scheduleCartRefresh(120), 180);
      });
      observer.observe(app, { childList: true, subtree: true });
      if (isPreview) {
        let sessionTimer = 0;
        const sessionObserver = new MutationObserver(() => {
          window.clearTimeout(sessionTimer);
          sessionTimer = window.setTimeout(() => schedulePreviewSessionSync(250, true), 900);
        });
        sessionObserver.observe(app, { childList: true, subtree: true });
      }
    }
    document.addEventListener('submit', event => {
      const form = event.target;
      if (!(form instanceof HTMLFormElement)) return;
      const action = form.getAttribute('action') || '';
      if (form.hasAttribute('data-cart-mutation') || /cart|checkout/i.test(action)) scheduleCartRefresh(900);
      if (isPreview && /auth|login|logout|account|gems/i.test(action)) schedulePreviewSessionSync(1400, true);
    }, true);
    window.addEventListener('pageshow', () => { scheduleCartRefresh(80); schedulePreviewSessionSync(200, true); });
    window.addEventListener('focus', () => { scheduleCartRefresh(150); schedulePreviewSessionSync(300, true); });
    document.addEventListener('visibilitychange', () => { if (document.visibilityState === 'visible') { scheduleCartRefresh(100); schedulePreviewSessionSync(250, true); } });
    document.addEventListener('tp:cart-updated', () => scheduleCartRefresh(120));
    window.addEventListener('hashchange', () => { updateActiveNavigation(); scheduleCartRefresh(180); if (isPreview) schedulePreviewSessionSync(1100, true); });
    window.addEventListener('popstate', updateActiveNavigation);
  }

  ensureCartCounter($('#hcart', header));
  updateActiveNavigation();
  initDrawer();
  initDesktopMoreMenu();
  initHeaderScrollState();
  initHeaderFeedback();
  observeCartChanges();
  syncPreviewSessionActions().finally(() => {
    ensureCartCounter($('#hcart', header));
    updateActiveNavigation();
    refreshCartCount();
  });
})();
