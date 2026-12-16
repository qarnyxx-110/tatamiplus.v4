/* Tatami Plus manual-transfer page interactions.
 * Loaded by the Preview shell and by the native Django page. All server-side
 * authorization, validation, expiry and payment decisions remain authoritative.
 */
(() => {
  'use strict';

  if (window.__tpManualTransferInteractionsLoaded) return;
  window.__tpManualTransferInteractionsLoaded = true;

  const PAGE_SELECTOR = '.tp-manual-transfer-page';
  const MAX_RECEIPT_BYTES = 8 * 1024 * 1024;
  const toAsciiDigits = (value) => String(value || '').replace(/[۰-۹]/g, (digit) =>
    String('۰۱۲۳۴۵۶۷۸۹'.indexOf(digit))).replace(/[٠-٩]/g, (digit) =>
    String('٠١٢٣٤٥٦٧٨٩'.indexOf(digit)));

  function canonicalCopyValue(raw, kind) {
    let value = toAsciiDigits(String(raw || '').trim());
    if (kind === 'compact') return value.replace(/[\s\u200c-]+/g, '');
    value = value.replace(/[\s٬،,]/g, '').replace(/٫/g, '.');
    if (value.includes('.')) value = value.replace(/0+$/, '').replace(/\.$/, '');
    return value;
  }

  function fallbackCopy(value) {
    const helper = document.createElement('textarea');
    helper.value = value;
    helper.setAttribute('readonly', '');
    helper.setAttribute('aria-hidden', 'true');
    helper.tabIndex = -1;
    helper.style.position = 'fixed';
    helper.style.insetInlineStart = '-10000px';
    helper.style.top = '0';
    document.body.appendChild(helper);
    helper.select();
    let copied = false;
    try {
      copied = document.execCommand('copy');
    } finally {
      helper.remove();
    }
    if (!copied) throw new Error('copy_failed');
  }

  function setCopyFeedback(button, message) {
    const root = button.closest(PAGE_SELECTOR);
    const feedback = root && root.querySelector('[data-copy-feedback]');
    if (feedback) feedback.textContent = message;
  }

  async function copyFromButton(button) {
    const value = canonicalCopyValue(button.dataset.copyValue, button.dataset.copyKind);
    if (!value) {
      setCopyFeedback(button, 'اطلاعاتی برای کپی وجود ندارد.');
      return;
    }

    try {
      if (navigator.clipboard && window.isSecureContext) {
        try {
          await navigator.clipboard.writeText(value);
        } catch (_) {
          fallbackCopy(value);
        }
      } else {
        fallbackCopy(value);
      }

      const originalLabel = button.dataset.copyLabel || button.textContent.trim();
      setCopyFeedback(button, `${originalLabel} با موفقیت کپی شد.`);
      button.textContent = 'کپی شد';
      button.disabled = true;
      window.setTimeout(() => {
        if (!button.isConnected) return;
        button.textContent = originalLabel;
        button.disabled = false;
      }, 1400);
    } catch (_) {
      setCopyFeedback(button, 'کپی خودکار ممکن نشد؛ متن را از کنار دکمه انتخاب و دستی کپی کنید.');
    }
  }

  function initCountdown(root) {
    const counter = root.querySelector('[data-countdown]');
    if (!counter || counter.dataset.tpCountdownBound === 'true') return;
    counter.dataset.tpCountdownBound = 'true';

    const initialSeconds = Math.max(0, Number(counter.dataset.remainingSeconds) || 0);
    const startTime = window.performance && typeof performance.now === 'function'
      ? performance.now() : Date.now();
    const now = () => window.performance && typeof performance.now === 'function'
      ? performance.now() : Date.now();
    const receiptForm = root.querySelector('.tp-manual-transfer-form');
    let intervalId = null;

    const renderCountdown = () => {
      if (!root.isConnected) {
        if (intervalId !== null) window.clearInterval(intervalId);
        return false;
      }

      const elapsed = Math.floor(Math.max(0, now() - startTime) / 1000);
      const secondsLeft = Math.max(0, initialSeconds - elapsed);
      if (secondsLeft <= 0) {
        counter.textContent = 'مهلت پایان یافته';
        counter.setAttribute('aria-label', 'مهلت ارسال رسید پایان یافته است');
        counter.setAttribute('aria-live', 'polite');

        const submissionBusy = receiptForm && (
          receiptForm.dataset.tpManualTransferSubmitting === 'true' ||
          receiptForm.getAttribute('aria-busy') === 'true'
        );
        if (submissionBusy) return true;

        if (receiptForm) {
          receiptForm.querySelectorAll('input, button').forEach((control) => {
            control.disabled = true;
          });
        }
        if (!counter.dataset.expiryRefreshScheduled) {
          counter.dataset.expiryRefreshScheduled = 'true';
          window.setTimeout(() => {
            // Reload preserves the Preview fragment. The bridge then asks Django
            // for the authoritative expired/late-receipt state.
            if (root.isConnected) window.location.reload();
          }, 650);
        }
        return false;
      }

      const hours = Math.floor(secondsLeft / 3600);
      const minutes = Math.floor((secondsLeft % 3600) / 60);
      const seconds = secondsLeft % 60;
      counter.textContent = [hours, minutes, seconds]
        .map((value) => String(value).padStart(2, '0')).join(':');
      counter.setAttribute('aria-label',
        `زمان باقی‌مانده ${hours} ساعت و ${minutes} دقیقه و ${seconds} ثانیه`);
      return true;
    };

    if (renderCountdown()) {
      intervalId = window.setInterval(() => {
        if (!renderCountdown() && intervalId !== null) {
          window.clearInterval(intervalId);
          intervalId = null;
        }
      }, 1000);
    }
  }

  function initPage(root) {
    if (!root || root.dataset.tpManualTransferBound === 'true') return;
    root.dataset.tpManualTransferBound = 'true';
    initCountdown(root);
  }

  function scan(node) {
    if (!node) return;
    if (node.nodeType === Node.ELEMENT_NODE && node.matches(PAGE_SELECTOR)) initPage(node);
    if (typeof node.querySelectorAll === 'function') {
      node.querySelectorAll(PAGE_SELECTOR).forEach(initPage);
    }
  }

  // The Preview bridge replaces #app with a cloned Django content area. A
  // document-level observer initializes interactions on every new server page.
  const observer = new MutationObserver((records) => {
    for (const record of records) {
      for (const node of record.addedNodes || []) scan(node);
      if (record.type === 'attributes' && record.target instanceof Element) {
        const form = record.target.matches('[data-receipt-submit-once]')
          ? record.target : null;
        if (form && form.dataset.tpManualTransferSubmitting === 'true' &&
            form.getAttribute('aria-busy') !== 'true' &&
            form.querySelector('.tp-bridge-submit-status [role="alert"]')) {
          delete form.dataset.tpManualTransferSubmitting;
          const button = form.querySelector('button[type="submit"]');
          if (button && button.dataset.tpOriginalLabel) {
            button.textContent = button.dataset.tpOriginalLabel;
            button.removeAttribute('aria-busy');
            delete button.dataset.tpOriginalLabel;
          }
        }
      }
    }
  });
  if (document.documentElement) {
    observer.observe(document.documentElement, {
      childList: true,
      subtree: true,
      attributes: true,
      attributeFilter: ['aria-busy']
    });
  }
  document.querySelectorAll(PAGE_SELECTOR).forEach(initPage);

  document.addEventListener('click', (event) => {
    const source = event.target;
    const element = source instanceof Element ? source : source && source.parentElement;
    const button = element && element.closest('[data-copy-value]');
    if (!button || !button.closest(PAGE_SELECTOR)) return;
    event.preventDefault();
    void copyFromButton(button);
  });

  document.addEventListener('change', (event) => {
    const input = event.target;
    if (!(input instanceof HTMLInputElement) ||
        !input.matches('.tp-manual-transfer-form input[type="file"]')) return;
    const root = input.closest(PAGE_SELECTOR);
    const feedback = root && root.querySelector('[data-receipt-file-feedback]');
    if (!feedback) return;

    const file = input.files && input.files[0];
    if (!file) {
      feedback.textContent = 'هنوز فایلی انتخاب نشده است.';
      feedback.setAttribute('role', 'status');
      return;
    }

    const sizeMiB = file.size / (1024 * 1024);
    const sizeText = `${sizeMiB.toLocaleString('fa-IR', { maximumFractionDigits: 2 })} مگابایت`;
    if (file.size > MAX_RECEIPT_BYTES) {
      feedback.textContent = `حجم فایل ${sizeText} است و از سقف ۸ مگابایت بیشتر است. فایل کوچک‌تری انتخاب کنید.`;
      feedback.setAttribute('role', 'alert');
    } else {
      feedback.textContent = `فایل انتخاب‌شده: ${file.name} · حجم: ${sizeText}. اعتبارسنجی نهایی در سرور انجام می‌شود.`;
      feedback.setAttribute('role', 'status');
    }
  });

  // Capture at window level so the checks run before the Preview bridge's
  // document-level submit handler. Valid forms continue to the bridge, which
  // keeps POST, cookies, CSRF and returned Django content inside Preview.
  window.addEventListener('submit', (event) => {
    const form = event.target;
    if (!(form instanceof HTMLFormElement)) return;

    if (form.matches('[data-cancel-confirm]')) {
      if (!window.confirm('لغو پرداخت باعث بازگشت اقلام سفارش به سبد خرید می‌شود. تأیید می‌کنید که هیچ وجهی واریز نکرده‌اید؟')) {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
      return;
    }

    if (!form.matches('[data-receipt-submit-once]')) return;

    if (form.dataset.tpManualTransferSubmitting === 'true') {
      event.preventDefault();
      event.stopImmediatePropagation();
      return;
    }

    const input = form.querySelector('input[type="file"]');
    const file = input && input.files && input.files[0];
    const root = form.closest(PAGE_SELECTOR);
    const feedback = root && root.querySelector('[data-receipt-file-feedback]');
    if (!file) {
      event.preventDefault();
      event.stopImmediatePropagation();
      if (feedback) {
        feedback.textContent = 'ابتدا تصویر رسید را انتخاب کنید.';
        feedback.setAttribute('role', 'alert');
      }
      if (input) input.focus();
      return;
    }
    if (file.size > MAX_RECEIPT_BYTES) {
      event.preventDefault();
      event.stopImmediatePropagation();
      if (feedback) {
        feedback.textContent = 'حجم فایل بیشتر از ۸ مگابایت است. قبل از ارسال، تصویر کوچک‌تری انتخاب کنید.';
        feedback.setAttribute('role', 'alert');
      }
      if (input) input.focus();
      return;
    }

    form.dataset.tpManualTransferSubmitting = 'true';
    const button = form.querySelector('button[type="submit"]');
    if (button) {
      button.dataset.tpOriginalLabel = button.textContent;
      button.textContent = 'در حال ارسال رسید…';
      button.setAttribute('aria-busy', 'true');
    }
  }, true);
})();
