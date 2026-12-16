/* Quiz-only progressive enhancement. Does not modify global site behavior. */
(() => {
  'use strict';

  const initializedForms = new WeakSet();
  let activeTimerHandle = null;

  const toFaDigits = (value) => String(value).replace(/[0-9]/g, (digit) => '۰۱۲۳۴۵۶۷۸۹'[Number(digit)]);

  function initQuizFrontend(scope = document) {
    const root = scope.matches?.('.tp-quiz-page[data-quiz-take]')
      ? scope
      : scope.querySelector?.('.tp-quiz-page[data-quiz-take]');
    if (!root) return false;

    const form = root.querySelector('[data-quiz-form]');
    if (!form || initializedForms.has(form)) return false;
    initializedForms.add(form);

    if (activeTimerHandle !== null) {
      window.clearInterval(activeTimerHandle);
      activeTimerHandle = null;
    }

    const questionNodes = Array.from(form.querySelectorAll('[data-quiz-question]'));
    const progress = root.querySelector('[data-quiz-progress]');
    const answeredLabels = Array.from(root.querySelectorAll('[data-quiz-answered]'));
    const answeredBadge = root.querySelector('[data-quiz-answered-badge]');
    const questionLinks = Array.from(root.querySelectorAll('[data-quiz-question-link]'));
    const submitNote = root.querySelector('[data-quiz-submit-note]');
    const timer = root.querySelector('[data-quiz-timer]');
    const timeNote = root.querySelector('[data-quiz-time-note]');

    const updateProgress = () => {
      let answered = 0;
      questionNodes.forEach((question, index) => {
        const selectedInput = question.querySelector('input[type="radio"]:checked');
        const selected = Boolean(selectedInput);
        if (selected) answered += 1;
        question.querySelectorAll('.tpq-choice').forEach((choice) => {
          choice.classList.toggle('is-selected', Boolean(selectedInput) && choice.contains(selectedInput));
        });
        question.classList.toggle('is-answered', selected);
        const link = questionLinks[index];
        if (link) {
          link.classList.toggle('is-answered', selected);
          if (selected) link.setAttribute('aria-label', `سؤال ${toFaDigits(index + 1)}، پاسخ داده شده`);
          else link.setAttribute('aria-label', `رفتن به سؤال ${toFaDigits(index + 1)}`);
        }
      });

      if (progress) {
        progress.max = Math.max(questionNodes.length, 1);
        progress.value = answered;
        progress.setAttribute('aria-label', `پاسخ به ${toFaDigits(answered)} سؤال از ${toFaDigits(questionNodes.length)}`);
      }
      answeredLabels.forEach((node) => { node.textContent = toFaDigits(answered); });
      if (answeredBadge) answeredBadge.textContent = `${toFaDigits(answered)} / ${toFaDigits(questionNodes.length)}`;
      if (submitNote) {
        const remaining = questionNodes.length - answered;
        submitNote.textContent = remaining
          ? `${toFaDigits(remaining)} سؤال هنوز پاسخی ندارد؛ پاسخ‌های ثبت‌نشده نادرست محاسبه می‌شوند.`
          : 'همهٔ سؤال‌ها پاسخ دارند؛ پیش از ارسال نهایی مرور کنید.';
      }
    };

    form.addEventListener('change', (event) => {
      if (event.target instanceof HTMLInputElement && event.target.matches('input[type="radio"]')) updateProgress();
    });
    updateProgress();

    questionLinks.forEach((link, index) => {
      link.addEventListener('click', () => {
        questionLinks.forEach((item) => item.removeAttribute('aria-current'));
        link.setAttribute('aria-current', 'location');
        const target = questionNodes[index];
        if (target) {
          target.setAttribute('tabindex', '-1');
          target.focus({ preventScroll: true });
        }
      });
    });

    const confirmDialog = root.querySelector('[data-quiz-confirm-dialog]');
    const confirmMessage = root.querySelector('[data-quiz-confirm-message]');
    const confirmCancel = root.querySelector('[data-quiz-confirm-cancel]');
    const confirmSubmit = root.querySelector('[data-quiz-confirm-submit]');
    const submitControls = Array.from(form.querySelectorAll('button[type="submit"], input[type="submit"]'));
    let submissionStarted = false;

    const buildConfirmationMessage = () => {
      const answered = questionNodes.filter((question) => question.querySelector('input[type="radio"]:checked')).length;
      const unanswered = questionNodes.length - answered;
      return unanswered
        ? `${toFaDigits(unanswered)} سؤال بدون پاسخ باقی مانده است. پاسخ‌های ثبت‌نشده نادرست محاسبه می‌شوند. با این حال ثبت نهایی انجام شود؟`
        : 'پس از ثبت نهایی، امکان تغییر پاسخ‌های این تلاش وجود ندارد. پاسخ‌ها ثبت شوند؟';
    };

    let submitStatus = root.querySelector('[data-quiz-submit-status]');
    if (!submitStatus && submitNote) {
      submitStatus = document.createElement('p');
      submitStatus.className = 'tpq-submit-note';
      submitStatus.dataset.quizSubmitStatus = 'true';
      submitStatus.hidden = true;
      submitStatus.setAttribute('role', 'status');
      submitStatus.setAttribute('aria-live', 'polite');
      submitNote.insertAdjacentElement('afterend', submitStatus);
    }

    const setSubmitBusy = (busy) => {
      if (busy) {
        form.dataset.quizSubmitting = 'true';
        form.setAttribute('aria-busy', 'true');
      } else {
        delete form.dataset.quizSubmitting;
        form.removeAttribute('aria-busy');
      }
      submitControls.forEach((control) => {
        control.disabled = busy;
        control.classList.toggle('is-loading', busy);
      });
    };

    const showSubmitStatus = (message, isError = false) => {
      if (!submitStatus) return;
      submitStatus.hidden = !message;
      submitStatus.textContent = message;
      submitStatus.classList.toggle('tpq-submit-error', isError);
      submitStatus.setAttribute('role', isError ? 'alert' : 'status');
      submitStatus.setAttribute('aria-live', isError ? 'assertive' : 'polite');
    };

    async function submitDirectQuiz() {
      if (submissionStarted) return;

      let action;
      let formData;
      try {
        action = new URL(form.getAttribute('action') || window.location.href, window.location.href);
        if (action.origin !== window.location.origin || String(form.method).toUpperCase() !== 'POST') {
          throw new Error('آدرس ارسال آزمون معتبر نیست. صفحه را تازه کنید.');
        }
        formData = new FormData(form);
        const csrf = form.querySelector('input[name="csrfmiddlewaretoken"]');
        if (!csrf?.value || !formData.has('csrfmiddlewaretoken')) {
          throw new Error('توکن امنیتی فرم دریافت نشد. صفحه را تازه کنید و دوباره تلاش کنید.');
        }
      } catch (error) {
        showSubmitStatus(error.message || 'فرم آزمون آمادهٔ ارسال نیست.', true);
        delete form.dataset.quizConfirmed;
        return;
      }

      submissionStarted = true;
      setSubmitBusy(true);
      showSubmitStatus('در حال ثبت پاسخ‌ها و دریافت نتیجه…');

      const controller = new AbortController();
      const timeoutHandle = window.setTimeout(() => controller.abort(), 60000);
      try {
        const csrf = form.querySelector('input[name="csrfmiddlewaretoken"]')?.value || '';
        const response = await fetch(action.href, {
          method: 'POST',
          credentials: 'same-origin',
          cache: 'no-store',
          redirect: 'follow',
          headers: {
            Accept: 'text/html',
            ...(csrf ? { 'X-CSRFToken': csrf } : {})
          },
          body: formData,
          signal: controller.signal
        });

        const finalUrl = new URL(response.url || action.href, action.href);
        if (finalUrl.origin !== window.location.origin) {
          throw new Error('سرور پاسخ را به نشانی خارج از دامنه هدایت کرد. ارسال متوقف شد.');
        }
        if (!response.ok) {
          throw new Error(`سرور درخواست ثبت آزمون را نپذیرفت (HTTP ${response.status}).`);
        }
        if (finalUrl.pathname === action.pathname) {
          throw new Error('نتیجهٔ نهایی از سرور دریافت نشد. پاسخ‌های شما حفظ شده‌اند؛ دوباره تلاش کنید.');
        }

        // Django redirects a completed attempt to its result page. Keep the
        // navigation native after the same-origin POST has completed.
        window.location.assign(finalUrl.href);
      } catch (error) {
        submissionStarted = false;
        delete form.dataset.quizConfirmed;
        setSubmitBusy(false);
        const message = controller.signal.aborted
          ? 'مهلت ارسال پاسخ‌ها تمام شد. وضعیت آزمون را بررسی کنید؛ سپس دوباره تلاش کنید.'
          : error instanceof TypeError
            ? 'ارتباط با سرور برقرار نشد. پاسخ‌های انتخابی شما حفظ شده‌اند؛ دوباره تلاش کنید.'
            : error?.message || 'ثبت پاسخ‌ها انجام نشد. پاسخ‌های انتخابی شما حفظ شده‌اند؛ دوباره تلاش کنید.';
        showSubmitStatus(message, true);
      } finally {
        window.clearTimeout(timeoutHandle);
      }
    }

    const requestConfirmedSubmission = () => {
      if (submissionStarted || form.dataset.quizConfirmed === 'true') return;
      // The Preview Bridge only intercepts the POST after this explicit flag is set.
      // On a normal Django page the same request remains a native POST.
      form.dataset.quizConfirmed = 'true';
      if (confirmDialog?.open) confirmDialog.close();

      if (typeof form.requestSubmit === 'function') {
        form.requestSubmit();
        return;
      }

      // Compatibility fallback: dispatch a submit event so the Preview Bridge can
      // intercept it. On a regular Django page, follow through with native submit.
      const submitEvent = new Event('submit', { bubbles: true, cancelable: true });
      const notCancelled = form.dispatchEvent(submitEvent);
      if (notCancelled && typeof HTMLFormElement.prototype.submit === 'function') {
        HTMLFormElement.prototype.submit.call(form);
      }
    };

    form.addEventListener('submit', (event) => {
      if (form.dataset.quizConfirmed === 'true') {
        if (submissionStarted) {
          event.preventDefault();
          return;
        }
        // In Preview, the document-level Bridge consumes this confirmed POST
        // during capture. On a normal Django page, handle the same-origin POST
        // here so network/HTTP failures remain visible and retryable in the form.
        event.preventDefault();
        void submitDirectQuiz();
        return;
      }

      event.preventDefault();
      const message = buildConfirmationMessage();
      if (confirmDialog && typeof confirmDialog.showModal === 'function') {
        if (confirmMessage) confirmMessage.textContent = message;
        if (!confirmDialog.open) confirmDialog.showModal();
        return;
      }

      if (window.confirm(message)) requestConfirmedSubmission();
    });

    if (confirmCancel && confirmDialog) {
      confirmCancel.addEventListener('click', () => {
        delete form.dataset.quizConfirmed;
        if (confirmDialog.open) confirmDialog.close();
      });
    }
    if (confirmSubmit && confirmDialog) {
      confirmSubmit.addEventListener('click', requestConfirmedSubmission);
    }

    if (timer) {
      const deadlineValue = timer.dataset.deadline;
      const deadline = deadlineValue ? new Date(deadlineValue).getTime() : Number.NaN;
      if (Number.isFinite(deadline)) {
        const renderTimer = () => {
          if (!timer.isConnected) return false;
          const remainingMs = deadline - Date.now();
          if (remainingMs <= 0) {
            timer.textContent = '۰۰:۰۰';
            timer.classList.add('is-ended');
            if (timeNote) timeNote.textContent = 'مهلت به پایان رسیده است؛ اعتبار زمان هنگام ثبت پاسخ در سرور بررسی می‌شود.';
            return false;
          }
          const totalSeconds = Math.ceil(remainingMs / 1000);
          const hours = Math.floor(totalSeconds / 3600);
          const minutes = Math.floor((totalSeconds % 3600) / 60);
          const seconds = totalSeconds % 60;
          const pad = (part) => String(part).padStart(2, '0');
          const raw = hours > 0 ? `${pad(hours)}:${pad(minutes)}:${pad(seconds)}` : `${pad(minutes)}:${pad(seconds)}`;
          timer.textContent = toFaDigits(raw);
          return true;
        };
        renderTimer();
        activeTimerHandle = window.setInterval(() => {
          if (!renderTimer()) {
            window.clearInterval(activeTimerHandle);
            activeTimerHandle = null;
          }
        }, 1000);
      } else {
        timer.textContent = 'نامشخص';
        if (timeNote) timeNote.textContent = 'زمان معتبر از سرور دریافت نشد؛ وضعیت نهایی در سرور بررسی می‌شود.';
      }
    }

    return true;
  }

  // Public initializer is used by the Preview Bridge after it swaps Django content.
  window.tpInitQuizFrontend = initQuizFrontend;
  initQuizFrontend(document);
})();
