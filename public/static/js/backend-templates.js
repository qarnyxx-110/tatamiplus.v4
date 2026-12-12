(() => {
  'use strict';
  const $ = (selector, root = document) => root.querySelector(selector);

  // Django's field names and server-side validation remain authoritative.
  const phone = $('#id_phone');
  if (phone) {
    phone.type = 'tel';
    phone.inputMode = 'tel';
    phone.autocomplete = 'tel';
    phone.dir = 'ltr';
    phone.maxLength = 20;
    const help = phone.closest('.form-field')?.querySelector('.field-help');
    if (help) {
      if (!help.id) help.id = 'tp-phone-help';
      phone.setAttribute('aria-describedby', help.id);
    }
  }

  const otp = $('#id_code');
  if (otp) {
    otp.inputMode = 'numeric';
    otp.autocomplete = 'one-time-code';
    otp.dir = 'ltr';
    otp.maxLength = 5;
    otp.pattern = '[0-9۰-۹٠-٩]{5}';
    otp.setAttribute('aria-label', 'کد یک‌بارمصرف پنج‌رقمی');
  }

  // Native dialog provides keyboard focus handling and Escape support.
  const dialog = $('#tp-mobile-menu');
  const open = $('#tp-menu-toggle');
  const close = $('#tp-mobile-menu-close');
  if (dialog && open && typeof dialog.showModal === 'function') {
    open.hidden = false;
    open.addEventListener('click', () => {
      dialog.showModal();
      open.setAttribute('aria-expanded', 'true');
    });
    close?.addEventListener('click', () => dialog.close());
    dialog.addEventListener('close', () => {
      open.setAttribute('aria-expanded', 'false');
      open.focus();
    });
    dialog.addEventListener('click', event => {
      if (event.target === dialog) dialog.close();
    });
  }

  // Avoid accidental double submission without replacing native POST/CSRF.
  document.querySelectorAll('form[method="post"]').forEach(form => {
    form.addEventListener('submit', () => {
      const submit = form.querySelector('button[type="submit"], input[type="submit"]');
      if (!submit) return;
      submit.dataset.originalText = submit.textContent || '';
      submit.disabled = true;
      submit.setAttribute('aria-busy', 'true');
    });
  });
})();
