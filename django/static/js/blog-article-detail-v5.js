/* Tatami Plus Journal Article v5 — progressive enhancement, no icon-font dependency. */
(() => {
  'use strict';
  const root = document.querySelector('[data-tj3-article]');
  if (!root) return;

  const content = root.querySelector('[data-tj3-content]');
  const progress = root.querySelector('[data-tj3-progress]');
  const progressFill = root.querySelector('[data-tj3-progress-fill]');
  const status = root.querySelector('[data-tj3-status]');
  const tocWrap = root.querySelector('[data-tj3-toc-wrap]');
  const toc = root.querySelector('[data-tj3-toc]');
  const topButton = root.querySelector('[data-tj3-action="top"]');
  const articleId = root.dataset.articleId || window.location.pathname;
  const storagePrefix = `tatami.blog.article.${articleId}.`;
  const fontKey = 'tatami.blog.article.reader-font.v3';
  const savedKey = storagePrefix + 'saved';
  let statusTimer = null;
  let scrollFrame = 0;
  let fontSize = 18;

  const safeStorage = {
    get(key) { try { return window.localStorage.getItem(key); } catch (_) { return null; } },
    set(key, value) { try { window.localStorage.setItem(key, value); return true; } catch (_) { return false; } },
    remove(key) { try { window.localStorage.removeItem(key); return true; } catch (_) { return false; } }
  };
  const announce = (message) => {
    if (!status) return;
    status.textContent = message;
    if (statusTimer) window.clearTimeout(statusTimer);
    statusTimer = window.setTimeout(() => { status.textContent = ''; }, 3200);
  };
  const copyText = async (value) => {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(value);
      return true;
    }
    const field = document.createElement('textarea');
    field.value = value;
    field.setAttribute('readonly', '');
    field.style.position = 'fixed';
    field.style.insetInlineStart = '-9999px';
    field.style.opacity = '0';
    document.body.appendChild(field);
    field.select();
    let ok = false;
    try { ok = document.execCommand('copy'); } catch (_) { ok = false; }
    field.remove();
    return ok;
  };
  const setFont = (value, tell = true) => {
    fontSize = Math.max(16, Math.min(24, value));
    if (content) content.style.setProperty('--tj3-reader-size', `${fontSize}px`);
    safeStorage.set(fontKey, String(fontSize));
    if (tell) announce(`اندازهٔ متن روی ${fontSize.toLocaleString('fa-IR')} تنظیم شد.`);
  };

  const storedFont = Number(safeStorage.get(fontKey));
  if (Number.isFinite(storedFont) && storedFont >= 16 && storedFont <= 24) fontSize = storedFont;
  setFont(fontSize, false);

  const words = content ? (content.innerText || content.textContent || '').trim().split(/\s+/u).filter(Boolean).length : 0;
  const minutes = Math.max(1, Math.ceil(words / 180));
  const timeNode = root.querySelector('[data-tj3-reading-time]');
  if (timeNode) timeNode.textContent = `${minutes.toLocaleString('fa-IR')} دقیقه`;

  // Build a usable table of contents from real headings only; never invent article sections.
  if (content && toc && tocWrap) {
    const headings = Array.from(content.querySelectorAll('h2, h3'));
    if (headings.length) {
      const list = document.createElement('ol');
      list.className = 'tj3-toc-list';
      headings.forEach((heading, index) => {
        const text = (heading.textContent || '').trim();
        if (!text) return;
        if (!heading.id) heading.id = `tj3-section-${articleId}-${index + 1}`.replace(/[^\w\u0600-\u06FF-]/gu, '-');
        const item = document.createElement('li');
        item.className = 'tj3-toc-item';
        const link = document.createElement('a');
        link.className = 'tj3-toc-link';
        link.href = `#${encodeURIComponent(heading.id)}`;
        link.dataset.targetId = heading.id;
        link.dataset.level = heading.tagName === 'H3' ? '3' : '2';
        link.textContent = text;
        item.appendChild(link);
        list.appendChild(item);
      });
      if (list.children.length) {
        toc.appendChild(list);
        tocWrap.hidden = false;
      }

      if ('IntersectionObserver' in window) {
        const links = Array.from(toc.querySelectorAll('a'));
        const byId = new Map(links.map(link => [link.dataset.targetId, link]));
        const observer = new IntersectionObserver(entries => {
          const visible = entries.filter(entry => entry.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
          if (!visible.length) return;
          links.forEach(link => link.classList.remove('is-active'));
          const active = byId.get(visible[0].target.id);
          if (active) active.classList.add('is-active');
        }, { rootMargin: '-14% 0px -72% 0px', threshold: 0 });
        headings.forEach(heading => observer.observe(heading));
      }
    }
  }

  if (safeStorage.get(savedKey) === '1') {
    const bookmark = root.querySelector('[data-tj3-action="bookmark"]');
    const label = root.querySelector('[data-tj3-bookmark-label]');
    if (bookmark) bookmark.setAttribute('aria-pressed', 'true');
    if (label) label.textContent = 'ذخیره‌شده';
  }

  const updateScrollUI = () => {
    scrollFrame = 0;
    if (content && progress && progressFill) {
      const rect = content.getBoundingClientRect();
      const articleTop = window.scrollY + rect.top;
      const articleHeight = Math.max(1, content.scrollHeight);
      // Measure the reading position at a stable viewport anchor. This lets
      // the bar reach 100% when the article's end reaches the reading line.
      const anchorOffset = Math.max(80, Math.min(window.innerHeight * 0.62, window.innerHeight - 48));
      const readingPosition = window.scrollY + anchorOffset;
      const percent = Math.max(0, Math.min(100, ((readingPosition - articleTop) / articleHeight) * 100));
      progressFill.style.width = `${percent}%`;
      progress.setAttribute('aria-valuenow', String(Math.round(percent)));
    }
    if (topButton) topButton.classList.toggle('is-visible', window.scrollY > 520);
  };
  const requestScrollUpdate = () => {
    if (!scrollFrame) scrollFrame = window.requestAnimationFrame(updateScrollUI);
  };
  window.addEventListener('scroll', requestScrollUpdate, { passive: true });
  window.addEventListener('resize', requestScrollUpdate, { passive: true });
  window.addEventListener('load', requestScrollUpdate, { once: true });
  requestScrollUpdate();

  root.addEventListener('click', async (event) => {
    const button = event.target.closest('[data-tj3-action]');
    if (!button || !root.contains(button)) return;
    const action = button.dataset.tj3Action;

    if (action === 'font-up') setFont(fontSize + 1);
    else if (action === 'font-down') setFont(fontSize - 1);
    else if (action === 'font-reset') setFont(18);
    else if (action === 'bookmark') {
      const isSaved = button.getAttribute('aria-pressed') === 'true';
      const next = !isSaved;
      const ok = next ? safeStorage.set(savedKey, '1') : safeStorage.remove(savedKey);
      if (!ok && next) announce('ذخیره در این مرورگر در دسترس نیست.');
      else {
        button.setAttribute('aria-pressed', String(next));
        const label = root.querySelector('[data-tj3-bookmark-label]');
        if (label) label.textContent = next ? 'ذخیره‌شده' : 'ذخیره برای بعد';
        announce(next ? 'مقاله برای مطالعهٔ بعدی ذخیره شد.' : 'مقاله از فهرست ذخیره‌شده‌ها حذف شد.');
      }
    } else if (action === 'share') {
      const title = root.querySelector('.tj3-title')?.textContent?.trim() || document.title;
      const data = { title, text: title, url: window.location.href };
      if (navigator.share) {
        try { await navigator.share(data); }
        catch (error) { if (error && error.name !== 'AbortError') announce('اشتراک‌گذاری انجام نشد.'); }
      } else {
        try { announce(await copyText(window.location.href) ? 'پیوند مقاله کپی شد.' : 'اشتراک‌گذاری در این مرورگر پشتیبانی نمی‌شود.'); }
        catch (_) { announce('اشتراک‌گذاری در این مرورگر در دسترس نیست.'); }
      }
    } else if (action === 'copy') {
      try { announce(await copyText(window.location.href) ? 'پیوند مقاله کپی شد.' : 'کپی پیوند در این مرورگر انجام نشد.'); }
      catch (_) { announce('کپی پیوند در این مرورگر در دسترس نیست.'); }
    } else if (action === 'focus') {
      const active = !root.classList.contains('is-focus-mode');
      root.classList.toggle('is-focus-mode', active);
      button.setAttribute('aria-pressed', String(active));
      const label = root.querySelector('[data-tj3-focus-label]');
      if (label) label.textContent = active ? 'خروج از تمرکز' : 'تمرکز';
      announce(active ? 'حالت تمرکز فعال شد.' : 'حالت تمرکز غیرفعال شد.');
    } else if (action === 'print') window.print();
    else if (action === 'top') window.scrollTo({ top: 0, behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  });

  document.documentElement.classList.add('tj3-ready');
})();
