/* Tatami Plus — accessible six-digit OTP enhancement; CSS is loaded independently by the auth layout. */
(() => {
  'use strict';

  const normalizeDigits = value => String(value ?? '')
    .replace(/[۰-۹]/g, digit => String('۰۱۲۳۴۵۶۷۸۹'.indexOf(digit)))
    .replace(/[٠-٩]/g, digit => String('٠١٢٣٤٥٦٧٨٩'.indexOf(digit)))
    .replace(/[^0-9]/g, '')
    .slice(0, 6);

  const initialize = () => {
    const form = document.getElementById('tp-otp-verify-form');
    if (!form || form.dataset.otpUiEnhanced === 'true') return;

    const control = form.querySelector('[data-tp-otp-control]');
    const input = form.querySelector('input[name="code"]');
    const slots = control ? [...control.querySelectorAll('[data-tp-otp-slot]')] : [];
    const slotWrap = control ? control.querySelector('.tp-otp-slots') : null;
    const clientError = document.getElementById('tp-otp-client-error');

    // Keep the native input usable when markup or CSS is incomplete.
    if (!control || !(input instanceof HTMLInputElement) || slots.length !== 6 || !slotWrap) return;

    const setClientError = message => {
      if (clientError) {
        clientError.textContent = message;
        clientError.hidden = !message;
      }
      input.setAttribute('aria-invalid', message ? 'true' : 'false');
    };

    const renderSlots = () => {
      const normalized = normalizeDigits(input.value);
      if (input.value !== normalized) input.value = normalized;

      const focused = document.activeElement === input;
      const activeIndex = Math.min(normalized.length, 5);
      slots.forEach((slot, index) => {
        const digit = normalized[index] || '';
        slot.textContent = digit;
        slot.classList.toggle('is-filled', Boolean(digit));
        slot.classList.toggle('is-active', focused && index === activeIndex && normalized.length < 6);
      });

      if (normalized.length === 6 && clientError && !clientError.hidden) setClientError('');
    };

    // Run after window.load so shared legacy code cannot reset the six-digit limit afterward.
    input.type = 'text';
    input.inputMode = 'numeric';
    input.autocomplete = 'one-time-code';
    input.autocapitalize = 'off';
    input.spellcheck = false;
    input.dir = 'ltr';
    input.maxLength = 6;
    input.pattern = '[0-9۰-۹٠-٩]{6}';
    input.setAttribute('maxlength', '6');
    input.setAttribute('aria-label', 'کد تأیید شش‌رقمی');
    input.setAttribute('aria-describedby', 'tp-otp-entry-help tp-otp-client-error');
    input.setAttribute('aria-invalid', control.classList.contains('has-error') ? 'true' : 'false');

    const cssReady = getComputedStyle(control).getPropertyValue('--tp-otp-ui-ready').trim() === '1';
    if (cssReady) {
      control.classList.add('is-enhanced');
      slotWrap.hidden = false;
    } else {
      control.classList.remove('is-enhanced');
      slotWrap.hidden = true;
    }

    form.dataset.otpUiEnhanced = 'true';

    const onInput = () => {
      renderSlots();
      if (clientError && !clientError.hidden) setClientError('');
      if (control.classList.contains('has-error')) {
        control.classList.remove('has-error');
        form.querySelectorAll('.tp-otp-server-error').forEach(node => { node.hidden = true; });
        input.setAttribute('aria-invalid', 'false');
      }
    };

    input.addEventListener('input', onInput);
    input.addEventListener('change', renderSlots);
    input.addEventListener('compositionend', onInput);
    input.addEventListener('focus', renderSlots);
    input.addEventListener('blur', renderSlots);

    input.addEventListener('paste', event => {
      const pastedText = event.clipboardData?.getData('text/plain');
      if (typeof pastedText !== 'string' || !pastedText) return;
      event.preventDefault();
      input.value = normalizeDigits(pastedText);
      input.dispatchEvent(new Event('input', { bubbles: true }));
    });

    form.addEventListener('reset', () => queueMicrotask(renderSlots));
    window.addEventListener('pageshow', renderSlots);

    // Capture phase prevents shared submit handlers from sending an incomplete code.
    form.addEventListener('submit', event => {
      input.value = normalizeDigits(input.value);
      renderSlots();
      if (input.value.length !== 6) {
        event.preventDefault();
        setClientError('لطفاً هر شش رقم کد تأیید را وارد کن.');
        input.focus();
        return;
      }
      setClientError('');
    }, true);

    renderSlots();
  };

  if (document.readyState === 'complete') {
    initialize();
  } else {
    window.addEventListener('load', initialize, { once: true });
  }
})();
