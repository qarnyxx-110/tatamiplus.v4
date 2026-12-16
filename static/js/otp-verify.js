/* Tatami Plus — six-digit OTP UI, isolated to the verification form. */
(() => {
  'use strict';

  const scriptNode = document.currentScript;
  const cssHref = scriptNode && scriptNode.dataset ? scriptNode.dataset.otpCss : '';

  const normalizeDigits = value => String(value ?? '')
    .replace(/[۰-۹]/g, digit => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(digit)))
    .replace(/[٠-٩]/g, digit => String('٠١٢٣٤٥٦٧٨٩'.indexOf(digit)))
    .replace(/[^0-9]/g, '')
    .slice(0, 8);

  const loadCss = callback => {
    if (!cssHref) {
      callback(false);
      return;
    }
    const expectedUrl = new URL(cssHref, document.baseURI).href;
    const existing = [...document.querySelectorAll('link[rel="stylesheet"]')]
      .find(link => link.href === expectedUrl);
    if (existing) {
      if (existing.sheet) callback(true);
      else {
        existing.addEventListener('load', () => callback(true), { once: true });
        existing.addEventListener('error', () => callback(false), { once: true });
      }
      return;
    }
    const link = document.createElement('link');
    link.rel = 'stylesheet';
    link.href = expectedUrl;
    link.dataset.tpOtpStylesheet = 'true';
    link.addEventListener('load', () => callback(true), { once: true });
    link.addEventListener('error', () => callback(false), { once: true });
    document.head.appendChild(link);
  };

  const initialize = cssLoaded => {
    const form = document.getElementById('tp-otp-verify-form');
    if (!form || form.dataset.otpUiEnhanced === 'true') return;

    const control = form.querySelector('[data-tp-otp-control]');
    const input = form.querySelector('input[name="code"]');
    const slots = control ? [...control.querySelectorAll('[data-tp-otp-slot]')] : [];
    const slotWrap = control ? control.querySelector('.tp-otp-slots') : null;
    const clientError = document.getElementById('tp-otp-client-error');

    if (!control || !(input instanceof HTMLInputElement) || slots.length !== 8 || !slotWrap) return;

    const setClientError = message => {
      if (!clientError) return;
      clientError.textContent = message;
      clientError.hidden = !message;
      input.setAttribute('aria-invalid', message ? 'true' : 'false');
    };

    const renderSlots = () => {
      const normalized = normalizeDigits(input.value);
      if (input.value !== normalized) input.value = normalized;
      const focused = document.activeElement === input;
      const activeIndex = Math.min(normalized.length, 7);
      slots.forEach((slot, index) => {
        const digit = normalized[index] || '';
        slot.textContent = digit;
        slot.classList.toggle('is-filled', Boolean(digit));
        slot.classList.toggle('is-active', focused && index === activeIndex && normalized.length < 8);
      });
      if (normalized.length >= 4 && normalized.length <= 8 && clientError && !clientError.hidden) setClientError('');
    };

    // Run after window.load so legacy/shared page scripts cannot reset the eight-digit input limit later.
    input.type = 'text';
    input.inputMode = 'numeric';
    input.autocomplete = 'one-time-code';
    input.autocapitalize = 'off';
    input.spellcheck = false;
    input.dir = 'ltr';
    input.maxLength = 8;
    input.pattern = '[0-9۰-۹٠-٩]{4,8}';
    input.setAttribute('maxlength', '8');
    input.setAttribute('aria-label', 'کد تأیید');
    input.setAttribute('aria-describedby', 'tp-otp-entry-help tp-otp-client-error');
    input.setAttribute('aria-invalid', control.classList.contains('has-error') ? 'true' : 'false');

    form.dataset.otpUiEnhanced = 'true';
    const cssReady = cssLoaded && getComputedStyle(control).getPropertyValue('--tp-otp-ui-ready').trim() === '1';
    if (cssReady) control.classList.add('is-enhanced');
    else slotWrap.hidden = true;

    input.addEventListener('input', () => {
      renderSlots();
      if (clientError && !clientError.hidden) setClientError('');
      if (control.classList.contains('has-error')) {
        control.classList.remove('has-error');
        form.querySelectorAll('.tp-otp-server-error').forEach(node => { node.hidden = true; });
        input.setAttribute('aria-invalid', 'false');
      }
    });
    input.addEventListener('change', renderSlots);
    input.addEventListener('focus', renderSlots);
    input.addEventListener('blur', renderSlots);
    input.addEventListener('paste', event => {
      const pastedText = event.clipboardData?.getData('text/plain');
      if (typeof pastedText !== 'string') return;
      event.preventDefault();
      input.value = normalizeDigits(pastedText);
      input.dispatchEvent(new Event('input', { bubbles: true }));
    });

    // Capture phase prevents the shared POST handler from locking an incomplete form.
    form.addEventListener('submit', event => {
      input.value = normalizeDigits(input.value);
      renderSlots();
      if (input.value.length < 4 || input.value.length > 8) {
        event.preventDefault();
        setClientError('لطفاً کد تأیید را با ۴ تا ۸ رقم وارد کن.');
        input.focus();
        return;
      }
      setClientError('');
    }, true);

    renderSlots();
  };

  const boot = cssLoaded => {
    const run = () => initialize(cssLoaded);
    if (document.readyState === 'complete') run();
    else window.addEventListener('load', run, { once: true });
  };

  loadCss(boot);
})();
