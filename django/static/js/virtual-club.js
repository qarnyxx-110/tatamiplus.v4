(() => {
  'use strict';

  const faNumber = new Intl.NumberFormat('fa-IR', { maximumFractionDigits: 0 });

  const toNumber = (value) => {
    const parsed = Number.parseFloat(value);
    return Number.isFinite(parsed) && parsed > 0 ? parsed : 0;
  };

  const formatDuration = (seconds) => {
    const totalMinutes = Math.ceil(Math.max(0, seconds) / 60);
    if (!totalMinutes) return 'مدت ثبت نشده';
    const hours = Math.floor(totalMinutes / 60);
    const minutes = totalMinutes % 60;
    if (hours && minutes) return `${faNumber.format(hours)} ساعت و ${faNumber.format(minutes)} دقیقه`;
    if (hours) return `${faNumber.format(hours)} ساعت`;
    return `${faNumber.format(minutes)} دقیقه`;
  };

  function initializeVirtualClub(scope) {
    if (!scope) return;

    const roots = [];
    if (scope instanceof Element && scope.matches('.tp-vc')) roots.push(scope);
    if (typeof scope.querySelectorAll === 'function') {
      roots.push(...scope.querySelectorAll('.tp-vc'));
    }

    roots.forEach((root) => {
      if (root.dataset.tpVcInitialized === 'true') return;
      root.dataset.tpVcInitialized = 'true';

      const summary = root.querySelector('[data-vc-course-summary]');
      if (summary) {
        const episodes = root.querySelectorAll('[data-vc-episode]');
        let totalSeconds = 0;
        let watchableCount = 0;
        episodes.forEach((episode) => {
          totalSeconds += toNumber(episode.dataset.durationSeconds);
          if (episode.dataset.canWatch === 'true') watchableCount += 1;
        });
        const durationTarget = summary.querySelector('[data-vc-summary-duration]');
        const watchableTarget = summary.querySelector('[data-vc-summary-watchable]');
        if (durationTarget) durationTarget.textContent = formatDuration(totalSeconds);
        if (watchableTarget) {
          watchableTarget.textContent = `${faNumber.format(watchableCount)} از ${faNumber.format(episodes.length)} قسمت`;
        }
      }

      const player = root.querySelector('[data-vc-player]');
      if (!player) return;

      const video = player.querySelector('[data-vc-video]');
      if (!video) return;

      const status = root.querySelector('[data-vc-player-status]');
      const speedSelect = root.querySelector('[data-vc-speed]');
      const fullscreenButton = root.querySelector('[data-vc-fullscreen]');
      const pipButton = root.querySelector('[data-vc-pip]');

      const announce = (message) => {
        if (status) status.textContent = message;
      };

      if (speedSelect) {
        speedSelect.addEventListener('change', () => {
          const allowedRates = [0.75, 1, 1.25, 1.5, 1.75, 2];
          const selectedRate = Number.parseFloat(speedSelect.value);
          const rate = allowedRates.includes(selectedRate) ? selectedRate : 1;
          video.playbackRate = rate;
          announce(`سرعت پخش روی ${faNumber.format(rate)} برابر تنظیم شد.`);
        });
      }

      const supportsFullscreen = Boolean(
        player.requestFullscreen || video.webkitEnterFullscreen
      );
      if (fullscreenButton && !supportsFullscreen) fullscreenButton.hidden = true;

      if (fullscreenButton) {
        fullscreenButton.addEventListener('click', async () => {
          try {
            if (document.fullscreenElement) {
              await document.exitFullscreen();
              announce('پخش‌کننده از حالت تمام‌صفحه خارج شد.');
            } else if (player.requestFullscreen) {
              await player.requestFullscreen();
              announce('پخش‌کننده در حالت تمام‌صفحه است.');
            } else if (video.webkitEnterFullscreen) {
              video.webkitEnterFullscreen();
            } else {
              announce('حالت تمام‌صفحه در این مرورگر پشتیبانی نمی‌شود.');
            }
          } catch (_error) {
            announce('فعال‌سازی حالت تمام‌صفحه ممکن نشد.');
          }
        });
      }

      if (pipButton) {
        const supportsPip = Boolean(
          document.pictureInPictureEnabled &&
          typeof video.requestPictureInPicture === 'function'
        );
        pipButton.hidden = !supportsPip;
        if (supportsPip) {
          pipButton.addEventListener('click', async () => {
            try {
              if (document.pictureInPictureElement) {
                await document.exitPictureInPicture();
              } else {
                await video.requestPictureInPicture();
              }
            } catch (_error) {
              announce('حالت تصویر در تصویر در حال حاضر در دسترس نیست.');
            }
          });
          video.addEventListener('enterpictureinpicture', () => announce('ویدئو در حالت تصویر در تصویر پخش می‌شود.'));
          video.addEventListener('leavepictureinpicture', () => announce('ویدئو به پخش‌کننده بازگشت.'));
        }
      }

      video.addEventListener('loadedmetadata', () => announce('ویدئو آمادهٔ پخش است.'));
      video.addEventListener('playing', () => announce('ویدئو در حال پخش است.'));
      video.addEventListener('pause', () => {
        if (!video.ended && video.currentTime > 0) announce('پخش ویدئو متوقف شده است.');
      });
      video.addEventListener('ended', () => {
        announce('پخش این جلسه به پایان رسید. برای ثبت تکمیل، دکمهٔ ثبت پیشرفت را انتخاب کنید.');
      });
      video.addEventListener('error', () => {
        announce('بارگذاری ویدئو با مشکل روبه‌رو شد. صفحه را تازه‌سازی کنید یا دوباره تلاش کنید.');
      });
    });
  }

  // Preview replaces #app on every Django navigation, so expose an idempotent
  // initializer that its loader can call for each newly-rendered page.
  window.tpInitVirtualClub = initializeVirtualClub;

  // Keep normal full-page Django navigation working without the Preview loader.
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', () => initializeVirtualClub(document), { once: true });
  } else {
    initializeVirtualClub(document);
  }
})();
