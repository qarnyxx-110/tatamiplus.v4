// Progressive enhancement for the Django-backed homepage.
// Data is read from existing same-origin Django pages; no demo records are generated.
(() => {
  'use strict';

  const feeds = Array.from(document.querySelectorAll('[data-home-feed]'));
  const rssFeeds = Array.from(document.querySelectorAll('[data-tp-rss-feed]'));

  if ('IntersectionObserver' in window && !matchMedia('(prefers-reduced-motion: reduce)').matches) {
    const observer = new IntersectionObserver((entries) => {
      entries.forEach(({ isIntersecting, target }) => {
        if (!isIntersecting) return;
        target.dataset.tpReveal = 'entered';
        observer.unobserve(target);
      });
    });

    document.querySelectorAll('#tp-home-main > section:not(.tp-home-hero)').forEach((section) => {
      if (section.getBoundingClientRect().top < window.innerHeight) return;
      section.dataset.tpReveal = 'pending';
      observer.observe(section);
    });
  }

  function renderMessage(feed, title, copy, isError = false) {
    const box = document.createElement('div');
    box.className = 'tp-home-feed-empty' + (isError ? ' is-error' : '');
    if (isError) box.setAttribute('role', 'status');
    const heading = document.createElement('strong');
    heading.textContent = title;
    const paragraph = document.createElement('p');
    paragraph.textContent = copy;
    box.append(heading, paragraph);
    feed.replaceChildren(box);
  }


  async function loadFeed(feed) {
    const source = feed.dataset.source;
    const selector = feed.dataset.selector;
    const layout = feed.dataset.layout;
    const limit = Math.max(1, Math.min(6, Number.parseInt(feed.dataset.limit || '3', 10) || 3));

    try {
      if (!source || !selector) throw new Error('Missing feed configuration');
      const url = new URL(source, window.location.href);
      if (url.origin !== window.location.origin) throw new Error('Cross-origin feed blocked');

      const response = await fetch(url.href, {
        method: 'GET',
        credentials: 'same-origin',
        headers: { Accept: 'text/html' }
      });
      if (!response.ok) throw new Error('Feed request failed');

      const finalUrl = new URL(response.url, window.location.href);
      if (finalUrl.origin !== window.location.origin) throw new Error('Unexpected feed origin');

      const markup = await response.text();
      const parsed = new DOMParser().parseFromString(markup, 'text/html');
      const sourceItems = Array.from(parsed.querySelectorAll(selector)).slice(0, limit);

      if (sourceItems.length) {
        const list = document.createElement(layout === 'coaches' ? 'ul' : 'div');
        list.className = layout === 'blog'
          ? 'tp-home-blog-list'
          : layout === 'products'
          ? 'pg tp-product-grid'
          : layout === 'courses'
            ? 'pg tp-course-grid'
            : 'tp-coaches';
        list.setAttribute('aria-label', feed.closest('section')?.querySelector('h2')?.textContent || 'محتوای تاتامی پلاس');

        sourceItems.forEach((sourceItem) => {
          const item = sourceItem.cloneNode(true);
          item.querySelectorAll('.tp-course-card').forEach((card) => {
            const summary = card.querySelector('[data-course-card-summary]');
            const episodes = Array.from(card.querySelectorAll('[data-course-card-episode]'));
            if (!summary || !episodes.length) return;
            const seconds = episodes.reduce((sum, row) => sum + Math.max(0, Number(row.dataset.durationSeconds || 0)), 0);
            const watchable = episodes.filter((row) => row.dataset.canWatch === 'true').length;
            summary.textContent = Math.floor(seconds / 60).toLocaleString('fa-IR') + ' دقیقه · ' + watchable.toLocaleString('fa-IR') + ' جلسهٔ قابل‌تماشا';
          });
          item.querySelectorAll('img').forEach((image) => {
            image.loading = 'lazy';
            image.decoding = 'async';
          });
          list.append(item);
        });

        feed.replaceChildren(list);
        feed.dataset.state = 'ready';
      } else {
        const emptySelector = feed.dataset.emptySelector || '.tp-state';
        const sourceEmpty = parsed.querySelector(emptySelector);
        const sourceTitle = sourceEmpty?.querySelector('h2, b, strong')?.textContent?.trim();
        const sourceCopy = sourceEmpty?.querySelector('p')?.textContent?.trim();

        renderMessage(
          feed,
          sourceTitle || feed.dataset.emptyTitle || 'موردی برای نمایش وجود ندارد',
          sourceCopy || feed.dataset.emptyCopy || 'برای مشاهده اطلاعات بیشتر، صفحه این بخش را باز کنید.'
        );
        feed.dataset.state = 'empty';
      }
    } catch (error) {
      renderMessage(
        feed,
        feed.dataset.errorTitle || 'محتوا فعلاً در دسترس نیست',
        feed.dataset.errorCopy || 'برای مشاهده اطلاعات، صفحه این بخش را باز کنید.',
        true
      );
      feed.dataset.state = 'error';
    } finally {
      feed.setAttribute('aria-busy', 'false');
    }
  }

  feeds.forEach(loadFeed);

  async function loadRss(feed) {
    feed.setAttribute('aria-busy', 'true');
    try {
      const url = new URL(feed.dataset.source || '/rss.xml', location.href);
      if (url.origin !== location.origin) throw new Error('Cross-origin RSS is not allowed');
      const response = await fetch(url.href, { credentials: 'same-origin', cache: 'no-store', headers: { Accept: 'application/rss+xml, application/xml, text/xml' } });
      if (!response.ok) throw new Error('RSS request failed');
      const xml = new DOMParser().parseFromString(await response.text(), 'application/xml');
      if (xml.querySelector('parsererror') || xml.documentElement.localName !== 'rss') throw new Error('Invalid RSS');
      const list = document.createElement('div');
      list.className = 'tp-judo-news-list';
      Array.from(xml.querySelectorAll('channel > item')).slice(0, 4).forEach((item) => {
        const title = item.querySelector('title')?.textContent?.trim();
        const rawLink = item.querySelector('link')?.textContent?.trim();
        if (!title || !rawLink) return;
        let href;
        try { href = new URL(rawLink, response.url); } catch { return; }
        if (!['http:', 'https:'].includes(href.protocol)) return;
        const card = document.createElement('article');
        card.className = 'tp-judo-news-item';
        const link = document.createElement('a');
        link.href = href.href;
        link.target = '_blank';
        link.rel = 'noopener noreferrer';
        link.textContent = title;
        card.append(link);
        const description = item.querySelector('description')?.textContent?.trim();
        if (description) {
          const summary = document.createElement('p');
          summary.className = 'mu';
          summary.textContent = new DOMParser().parseFromString(description, 'text/html').body.textContent.trim();
          if (summary.textContent) card.append(summary);
        }
        const date = item.querySelector('pubDate')?.textContent?.trim();
        if (date && Number.isFinite(Date.parse(date))) {
          const time = document.createElement('time');
          time.className = 'mu sm';
          time.textContent = new Date(date).toLocaleDateString('fa-IR');
          card.append(time);
        }
        list.append(card);
      });
      if (list.childElementCount) feed.replaceChildren(list);
      else renderMessage(feed, 'هنوز خبری منتشر نشده است', 'به‌محض انتشار خبرهای جودو از طریق RSS، آن‌ها را اینجا می‌بینید.');
    } catch {
      renderMessage(feed, 'خبرها فعلاً در دسترس نیستند', feed.dataset.errorCopy || 'فید اخبار را بررسی کنید.', true);
    } finally { feed.setAttribute('aria-busy', 'false'); }
  }
  rssFeeds.forEach(loadRss);

  // Mirror the scroll-led .cine/.sc stack used by the original Preview shell.
  const story = document.querySelector('[data-home-cine]');
  if (story) {
    const slides = Array.from(story.querySelectorAll('.sc'));
    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)');
    let frame = 0;
    const clamp = (value, min, max) => Math.min(max, Math.max(min, value));

    function updateStory() {
      frame = 0;
      if (reducedMotion.matches) {
        slides.forEach((slide) => {
          slide.style.opacity = '1';
          slide.style.transform = 'none';
          slide.style.pointerEvents = 'auto';
        });
        return;
      }

      const rect = story.getBoundingClientRect();
      const travel = Math.max(1, story.offsetHeight - window.innerHeight);
      const progress = clamp((-rect.top / travel) * 3, 0, 3);
      slides.forEach((slide, index) => {
        const distance = progress - (index + 0.5);
        const opacity = Math.max(0, 1 - Math.abs(distance) * 1.7);
        slide.style.opacity = String(opacity);
        slide.style.transform = 'translateY(' + (distance * -50) + 'px) scale(' + (0.92 + opacity * 0.08) + ')';
        slide.style.pointerEvents = opacity > 0.5 ? 'auto' : 'none';
      });
    }

    function scheduleStory() {
      if (!frame) frame = window.requestAnimationFrame(updateStory);
    }

    if (slides.length) {
      window.addEventListener('scroll', scheduleStory, { passive: true });
      window.addEventListener('resize', scheduleStory, { passive: true });
      reducedMotion.addEventListener?.('change', scheduleStory);
      updateStory();
    }
  }
})();
