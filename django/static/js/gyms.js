/* Tatami Plus physical gyms. Uses only server-rendered active Gym records; no write API or local persistence. */
(() => {
  'use strict';

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));
  const faDigits = value => String(value ?? '').replace(/[0-9]/g, digit => '۰۱۲۳۴۵۶۷۸۹'[Number(digit)]);
  const toAsciiDigits = value => String(value ?? '').replace(/[۰-۹٠-٩]/g, digit => {
    const fa = '۰۱۲۳۴۵۶۷۸۹'.indexOf(digit);
    return String(fa >= 0 ? fa : '٠١٢٣٤٥٦٧٨٩'.indexOf(digit));
  });
  const normalizeText = value => toAsciiDigits(String(value ?? ''))
    .toLocaleLowerCase('fa-IR')
    .replace(/[يى]/g, 'ی').replace(/ك/g, 'ک')
    .replace(/[\u200c\u200f\u202a-\u202e]/g, ' ')
    .replace(/[،؛]/g, ' ').replace(/\s+/g, ' ').trim();
  const normalizeCoordinateText = value => toAsciiDigits(String(value ?? '').trim())
    .replace(/٫/g, '.').replace(/٬/g, '').replace(/[−–]/g, '-');
  const finiteCoordinate = (value, min, max) => {
    const raw = normalizeCoordinateText(value);
    if (!raw || !/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(raw)) return null;
    const number = Number(raw);
    return Number.isFinite(number) && number >= min && number <= max ? number : null;
  };
  const distanceKm = (lat1, lng1, lat2, lng2) => {
    const rad = degrees => degrees * Math.PI / 180;
    const dLat = rad(lat2 - lat1);
    const dLng = rad(lng2 - lng1);
    const value = Math.sin(dLat / 2) ** 2 + Math.cos(rad(lat1)) * Math.cos(rad(lat2)) * Math.sin(dLng / 2) ** 2;
    const bounded = Math.min(1, Math.max(0, value));
    return 6371.0088 * 2 * Math.atan2(Math.sqrt(bounded), Math.sqrt(1 - bounded));
  };
  const formatKm = value => `${faDigits(value < 10 ? value.toFixed(1) : Math.round(value))} کیلومتر`;
  const setStatus = (node, message, state = '') => {
    if (!node) return;
    node.textContent = message;
    node.dataset.state = state;
  };
  const leaflet = () => window.L && typeof window.L.map === 'function' ? window.L : null;
  const defaultCenter = [32.4279, 53.6880];
  const tileUrl = 'https://tile.openstreetmap.org/{z}/{x}/{y}.png';
  const addTiles = map => {
    const L = leaflet();
    if (!L) return;
    L.tileLayer(tileUrl, {
      maxZoom: 19,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors'
    }).addTo(map);
  };
  const coordinatesFor = node => ({
    lat: finiteCoordinate(node.dataset.latitude, -90, 90),
    lng: finiteCoordinate(node.dataset.longitude, -180, 180)
  });

  function initDirectory(root) {
    const cards = $$('.tp-gym-card[data-gym-card]', root);
    const grid = $('[data-gym-grid]', root);
    const queryInput = $('[data-gym-query]', root);
    const locateButton = $('[data-gym-locate]', root);
    const clearLocationButton = $('[data-gym-clear-location]', root);
    const clearAllButton = $('[data-gym-clear-all]', root);
    const radiusSelect = $('[data-gym-radius]', root);
    const statusNode = $('[data-gym-location-status]', root);
    const countNode = $('[data-gym-count]', root);
    const noResultsNode = $('[data-gym-no-results]', root);
    const excludedNode = $('[data-gym-geo-excluded]', root);
    const mapNode = $('[data-gym-map]', root);
    const mapEmptyNode = $('[data-gym-map-empty]', root);
    const originalOrder = new Map(cards.map((card, index) => [card, index]));

    let userPosition = null;
    let map = null;
    let markerLayer = null;
    let userMarker = null;
    let userRadius = null;

    const textForCard = card => normalizeText([
      card.dataset.name,
      card.dataset.address,
      card.dataset.phone
    ].join(' '));

    function updateMap(visibleCards) {
      if (!mapNode) return;
      const L = leaflet();
      const points = visibleCards.map(card => ({card, ...coordinatesFor(card)}))
        .filter(point => point.lat !== null && point.lng !== null);

      // Clearing geolocation must also remove the old blue user marker and radius.
      if (!userPosition) {
        if (userMarker) { userMarker.remove(); userMarker = null; }
        if (userRadius) { userRadius.remove(); userRadius = null; }
      }

      if (!L) {
        mapNode.hidden = true;
        if (mapEmptyNode) {
          mapEmptyNode.hidden = false;
          mapEmptyNode.textContent = 'نقشه بارگذاری نشد. فهرست و جستجوی متنی همچنان قابل استفاده است.';
        }
        return;
      }
      if (!points.length && !userPosition) {
        if (markerLayer) markerLayer.clearLayers();
        mapNode.hidden = true;
        if (mapEmptyNode) {
          mapEmptyNode.hidden = false;
          mapEmptyNode.textContent = visibleCards.length
            ? 'برای نتایج فعلی مختصات معتبر وجود ندارد.'
            : 'برای جستجوی فعلی باشگاهی برای نمایش روی نقشه پیدا نشد.';
        }
        return;
      }

      mapNode.hidden = false;
      if (mapEmptyNode) mapEmptyNode.hidden = true;
      if (!map) {
        const center = userPosition ? [userPosition.lat, userPosition.lng] : [points[0].lat, points[0].lng];
        map = L.map(mapNode, {scrollWheelZoom: false}).setView(center, userPosition ? 11 : 6);
        addTiles(map);
        markerLayer = L.featureGroup().addTo(map);
      }

      markerLayer.clearLayers();
      points.forEach(point => {
        const marker = L.marker([point.lat, point.lng]);
        const popup = document.createElement('div');
        popup.className = 'tp-gym-map-popup';
        const title = document.createElement('strong');
        title.textContent = point.card.dataset.name || 'باشگاه';
        const address = document.createElement('p');
        address.textContent = point.card.dataset.address || '';
        const link = document.createElement('a');
        link.href = point.card.dataset.detailUrl;
        link.textContent = 'مشاهده جزئیات';
        popup.append(title, address, link);
        marker.bindPopup(popup).addTo(markerLayer);
      });

      let bounds = markerLayer.getBounds();
      if (userPosition) {
        if (userMarker) userMarker.remove();
        if (userRadius) userRadius.remove();
        userMarker = L.circleMarker([userPosition.lat, userPosition.lng], {
          radius: 8, color: '#fff', weight: 2, fillColor: '#2f62d6', fillOpacity: 1
        }).bindPopup('موقعیت فعلی شما').addTo(map);
        userRadius = L.circle([userPosition.lat, userPosition.lng], {
          radius: Number(radiusSelect?.value || 10) * 1000,
          color: '#2f62d6', weight: 1, fillOpacity: 0.06
        }).addTo(map);
        if (bounds.isValid()) bounds.extend(userMarker.getLatLng());
        else bounds = L.latLngBounds([userMarker.getLatLng()]);
      }
      if (bounds.isValid()) map.fitBounds(bounds, {padding: [24, 24], maxZoom: 14});
      window.setTimeout(() => map && map.invalidateSize(), 80);
    }

    function applyFilters() {
      const query = normalizeText(queryInput?.value || '');
      const textMatches = cards.filter(card => !query || textForCard(card).includes(query));
      let visible = textMatches.slice();
      let excludedWithoutCoordinates = 0;
      const distances = new Map();

      if (userPosition) {
        const radius = Number(radiusSelect?.value || 10);
        visible = textMatches.filter(card => {
          const point = coordinatesFor(card);
          if (point.lat === null || point.lng === null) {
            excludedWithoutCoordinates += 1;
            return false;
          }
          const distance = distanceKm(userPosition.lat, userPosition.lng, point.lat, point.lng);
          distances.set(card, distance);
          return distance <= radius;
        }).sort((a, b) => distances.get(a) - distances.get(b));
      } else {
        visible.sort((a, b) => originalOrder.get(a) - originalOrder.get(b));
      }

      cards.forEach(card => {
        const show = visible.includes(card);
        card.hidden = !show;
        const distanceNode = $('[data-gym-distance]', card);
        if (distanceNode) {
          distanceNode.hidden = !show || !userPosition || !distances.has(card);
          distanceNode.textContent = userPosition && distances.has(card) ? formatKm(distances.get(card)) : '';
        }
      });
      if (grid) visible.forEach(card => grid.append(card));
      if (noResultsNode) noResultsNode.hidden = visible.length !== 0;
      if (countNode) {
        countNode.textContent = userPosition
          ? `${faDigits(visible.length)} باشگاه در شعاع انتخاب‌شده از ${faDigits(textMatches.length)} نتیجهٔ جستجو`
          : `${faDigits(visible.length)} باشگاه از ${faDigits(cards.length)} باشگاه فعال`;
      }
      if (excludedNode) {
        excludedNode.hidden = !userPosition || excludedWithoutCoordinates === 0;
        excludedNode.textContent = excludedWithoutCoordinates
          ? `${faDigits(excludedWithoutCoordinates)} باشگاه به دلیل نداشتن مختصات معتبر از جستجوی شعاعی کنار گذاشته شد.`
          : '';
      }
      updateMap(visible);
    }

    queryInput?.addEventListener('input', applyFilters);
    radiusSelect?.addEventListener('change', applyFilters);
    clearAllButton?.addEventListener('click', () => {
      if (queryInput) queryInput.value = '';
      userPosition = null;
      if (radiusSelect) { radiusSelect.value = '10'; radiusSelect.disabled = true; }
      if (clearLocationButton) clearLocationButton.hidden = true;
      setStatus(statusNode, 'جستجو و فیلتر موقعیت پاک شدند.');
      applyFilters();
    });
    clearLocationButton?.addEventListener('click', () => {
      userPosition = null;
      if (radiusSelect) radiusSelect.disabled = true;
      clearLocationButton.hidden = true;
      setStatus(statusNode, 'موقعیت دستگاه پاک شد؛ جستجوی متنی همچنان فعال است.');
      applyFilters();
    });
    locateButton?.addEventListener('click', () => {
      if (!navigator.geolocation) {
        setStatus(statusNode, 'مرورگر امکان دریافت موقعیت مکانی را ندارد.', 'error');
        return;
      }
      locateButton.disabled = true;
      setStatus(statusNode, 'در انتظار اجازهٔ موقعیت مکانی مرورگر...', 'pending');
      navigator.geolocation.getCurrentPosition(position => {
        locateButton.disabled = false;
        userPosition = {lat: position.coords.latitude, lng: position.coords.longitude};
        if (radiusSelect) radiusSelect.disabled = false;
        if (clearLocationButton) clearLocationButton.hidden = false;
        setStatus(statusNode, 'موقعیت فقط در همین صفحه برای محاسبهٔ فاصله استفاده می‌شود و به سرور تاتامی ارسال یا ذخیره نمی‌شود.', 'success');
        applyFilters();
      }, error => {
        locateButton.disabled = false;
        const message = error.code === 1
          ? 'دسترسی موقعیت مکانی داده نشد. می‌توانید از جستجوی متنی استفاده کنید.'
          : error.code === 2
            ? 'موقعیت مکانی در دسترس نیست. دوباره تلاش کنید.'
            : 'دریافت موقعیت بیش از حد طول کشید. دوباره تلاش کنید.';
        setStatus(statusNode, message, 'error');
      }, {enableHighAccuracy: true, timeout: 15000, maximumAge: 60000});
    });

    applyFilters();
  }

  function initDetail(root) {
    const mapNode = $('[data-gym-detail-map]', root);
    if (!mapNode) return;
    const lat = finiteCoordinate(root.dataset.latitude, -90, 90);
    const lng = finiteCoordinate(root.dataset.longitude, -180, 180);
    if (lat === null || lng === null) {
      const note = document.createElement('p');
      note.className = 'tp-gym-map-load-error';
      note.textContent = 'مختصات معتبر برای نمایش موقعیت این باشگاه ثبت نشده است.';
      mapNode.insertAdjacentElement('afterend', note);
      return;
    }
    const L = leaflet();
    if (!L) {
      const note = document.createElement('p');
      note.className = 'tp-gym-map-load-error';
      note.textContent = 'کتابخانهٔ نقشه بارگذاری نشد؛ لینک بازکردن موقعیت همچنان در دسترس است.';
      mapNode.insertAdjacentElement('afterend', note);
      return;
    }
    mapNode.hidden = false;
    const map = L.map(mapNode, {scrollWheelZoom: false}).setView([lat, lng], 15);
    addTiles(map);
    const popup = document.createElement('div');
    popup.textContent = root.querySelector('h1')?.textContent.trim() || 'موقعیت باشگاه';
    L.marker([lat, lng]).addTo(map).bindPopup(popup).openPopup();
    window.setTimeout(() => map.invalidateSize(), 100);
  }

  function initLocationPicker(root) {
    const mapNode = $('[data-gym-picker-map]', root);
    if (!mapNode) return;
    const form = root.closest('form');
    const status = $('[data-gym-picker-status]', root);
    const locateButton = $('[data-gym-picker-locate]', root);
    const latInput = form?.querySelector('input[name="latitude"]');
    const lngInput = form?.querySelector('input[name="longitude"]');
    if (!latInput || !lngInput || !form) {
      setStatus(status, 'فیلدهای مختصات در فرم سرور یافت نشدند؛ فرم به شکل ایمن متوقف شده است.', 'error');
      return;
    }

    const normalizeInput = input => {
      const value = normalizeCoordinateText(input.value);
      if (value !== input.value) input.value = value;
    };
    // Text inputs accept Persian/Arabic numerals. Values are normalized to ASCII
    // before the normal Django POST; server-side DecimalField validation remains authoritative.
    [latInput, lngInput].forEach(input => {
      input.type = 'text';
      input.inputMode = 'decimal';
      input.autocomplete = 'off';
      input.spellcheck = false;
      input.addEventListener('blur', () => normalizeInput(input));
    });

    form.addEventListener('submit', event => {
      normalizeInput(latInput);
      normalizeInput(lngInput);
      const latText = latInput.value.trim();
      const lngText = lngInput.value.trim();
      const lat = finiteCoordinate(latText, -90, 90);
      const lng = finiteCoordinate(lngText, -180, 180);
      if (!latText || !lngText || lat === null || lng === null) {
        event.preventDefault();
        setStatus(status, 'برای ثبت باشگاه هر دو مختصات معتبر لازم است؛ عرض بین ۹۰- تا ۹۰ و طول بین ۱۸۰- تا ۱۸۰.', 'error');
        (latText && lat !== null ? lngInput : latInput).focus();
      }
    });

    const L = leaflet();
    if (!L) {
      setStatus(status, 'نقشه بارگذاری نشد. مختصات را می‌توانید دستی وارد کنید؛ اعتبارسنجی فرم همچنان فعال است.', 'error');
      return;
    }

    const initialLat = finiteCoordinate(latInput.value, -90, 90);
    const initialLng = finiteCoordinate(lngInput.value, -180, 180);
    const validInitial = initialLat !== null && initialLng !== null;
    mapNode.hidden = false;
    const map = L.map(mapNode, {scrollWheelZoom: false}).setView(
      validInitial ? [initialLat, initialLng] : defaultCenter,
      validInitial ? 15 : 5
    );
    addTiles(map);
    let marker = null;

    const bindMarkerDrag = () => {
      if (!marker) return;
      marker.off('dragend');
      marker.on('dragend', () => {
        const point = marker.getLatLng();
        setCoordinates(point.lat, point.lng, map.getZoom());
      });
    };

    const setCoordinates = (lat, lng, zoom = 15) => {
      latInput.value = Number(lat).toFixed(6);
      lngInput.value = Number(lng).toFixed(6);
      if (!marker) marker = L.marker([lat, lng], {draggable: true}).addTo(map);
      else marker.setLatLng([lat, lng]);
      bindMarkerDrag();
      map.setView([lat, lng], zoom);
      setStatus(status, `مختصات انتخاب شد: ${latInput.value} ، ${lngInput.value}`, 'success');
    };

    if (validInitial) {
      marker = L.marker([initialLat, initialLng], {draggable: true}).addTo(map);
      bindMarkerDrag();
      setStatus(status, 'نشانگر را جابه‌جا کنید یا نقطهٔ دیگری روی نقشه انتخاب کنید.');
    }
    map.on('click', event => setCoordinates(event.latlng.lat, event.latlng.lng));

    const updateMarkerFromInputs = () => {
      normalizeInput(latInput);
      normalizeInput(lngInput);
      const lat = finiteCoordinate(latInput.value, -90, 90);
      const lng = finiteCoordinate(lngInput.value, -180, 180);
      if (lat !== null && lng !== null) {
        if (!marker) marker = L.marker([lat, lng], {draggable: true}).addTo(map);
        else marker.setLatLng([lat, lng]);
        bindMarkerDrag();
        map.panTo([lat, lng]);
        setStatus(status, 'مختصات دستی روی نقشه مشخص شد.', 'success');
      }
    };
    latInput.addEventListener('change', updateMarkerFromInputs);
    lngInput.addEventListener('change', updateMarkerFromInputs);

    locateButton?.addEventListener('click', () => {
      if (!navigator.geolocation) {
        setStatus(status, 'مرورگر امکان دریافت موقعیت را ندارد؛ مختصات را دستی وارد کنید.', 'error');
        return;
      }
      locateButton.disabled = true;
      setStatus(status, 'در انتظار اجازهٔ مرورگر...', 'pending');
      navigator.geolocation.getCurrentPosition(position => {
        locateButton.disabled = false;
        setCoordinates(position.coords.latitude, position.coords.longitude, 16);
      }, error => {
        locateButton.disabled = false;
        setStatus(status, error.code === 1 ? 'اجازهٔ موقعیت داده نشد؛ مختصات را دستی وارد کنید.' : 'موقعیت در دسترس نیست؛ مختصات را دستی وارد کنید.', 'error');
      }, {enableHighAccuracy: true, timeout: 15000, maximumAge: 60000});
    });
    window.setTimeout(() => map.invalidateSize(), 100);
  }

  document.addEventListener('DOMContentLoaded', () => {
    const directory = $('[data-gym-directory]');
    if (directory) initDirectory(directory);
    const detail = $('[data-gym-detail]');
    if (detail) initDetail(detail);
    const picker = $('[data-gym-location-picker]');
    if (picker) initLocationPicker(picker);
  });
})();
