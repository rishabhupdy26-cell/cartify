// Only authorized shipments have a location API. Keep the schematic visible until tiles load.
(() => {
  'use strict';
  const panel = document.querySelector('[data-tracking-url]');
  if (!panel) return;
  const find = selector => panel.querySelector(selector);
  const surface = find('.map-surface');
  const art = find('.route-art');
  const credit = find('.map-credit');
  const controls = find('.map-controls');
  const zoomIn = find('#zoom-in');
  const zoomOut = find('#zoom-out');
  const refresh = find('#tracking-refresh');
  const state = find('#location-state');
  const message = find('#location-text');
  const waiting = message.textContent;
  const sync = find('#tracking-sync');
  const interval = 30000;
  const staleAfter = 5 * 60 * 1000;
  let fix = null;
  let destination = null;
  let zoom = null;
  let stale = false;
  let frameId = 0;
  let timer, expiry, busy = false;
  let drawn = '';

  function describe() {
    const title = fix ? (stale ? 'Last known courier position' : 'Courier location') : 'India overview';
    surface.setAttribute('aria-label', destination ? (fix ? title + ' and delivery destination' : 'Delivery destination') : title);
    state.textContent = fix ? title : (destination ? 'Delivery destination' : 'Delivery overview');
    if (!fix) {
      message.textContent = waiting;
      return;
    }
    const date = new Date(fix.timestamp).toLocaleString('en-IN', {
      dateStyle: 'medium', timeStyle: 'medium', timeZone: 'Asia/Kolkata'
    });
    message.textContent = 'Last reported ' + date + ' IST.' + (stale ? ' This position may be out of date.' : '');
    if (destination) message.textContent += ' The dotted line connects the locations and does not show driving directions.';
    find('.map-pin.fa-truck')?.classList.toggle('stale', stale);
  }

  function project(point) {
    return {
      x: (point.lng + 180) / 360,
      y: (1 - Math.asinh(Math.tan(point.lat * Math.PI / 180)) / Math.PI) / 2
    };
  }

  function pin(icon, position, size, left, top, title) {
    const marker = document.createElement('i');
    marker.className = 'map-pin fa-solid ' + icon;
    marker.setAttribute('aria-hidden', 'true');
    marker.title = title;
    marker.style.left = (left + position.x * size) + 'px';
    marker.style.top = (top + position.y * size) + 'px';
    surface.append(marker);
  }

  function showArt() {
    frameId++;
    drawn = '';
    controls.hidden = surface.hidden = credit.hidden = true;
    surface.replaceChildren();
    art.hidden = false;
  }

  function connect(a, b, size, left, top) {
    const ns = 'http://www.w3.org/2000/svg';
    const svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('class', 'map-line');
    svg.setAttribute('aria-hidden', 'true');
    for (const color of ['white', '#b81745']) {
      const line = document.createElementNS(ns, 'line');
      line.setAttribute('x1', left + a.x * size);
      line.setAttribute('x2', left + b.x * size);
      line.setAttribute('y1', top + a.y * size);
      line.setAttribute('y2', top + b.y * size);
      line.setAttribute('stroke', color);
      line.setAttribute('stroke-width', color === 'white' ? 7 : 4);
      line.setAttribute('stroke-dasharray', '8 6');
      svg.append(line);
    }
    surface.append(svg);
  }

  // The existing Esri street layer uses Web Mercator, with row before column.
  function draw() {
    if (!destination && !fix) return showArt();
    const width = surface.hidden ? art.clientWidth : surface.clientWidth;
    const height = surface.hidden ? art.clientHeight : surface.clientHeight;
    if (!width || !height) return;
    const courier = fix && project(fix);
    const home = destination && project(destination);
    let center = courier || home;
    let level = 12;
    if (courier && home) {
      center = {x: (courier.x + home.x) / 2, y: (courier.y + home.y) / 2};
      const scale = Math.max(Math.abs(courier.x - home.x) / Math.max(1, width - 144),
                             Math.abs(courier.y - home.y) / Math.max(1, height - 100));
      level = Math.max(3, Math.min(16, Math.floor(-Math.log2(256 * scale))));
    }
    if (zoom !== null) {
      level = zoom;
      center = courier || home || center;
    }
    const key = [level, center.x, center.y, width, height, courier?.x, courier?.y, home?.x, home?.y].join('/');
    if (key === drawn) return;
    drawn = key;
    const id = ++frameId;
    function fail() {
      if (id !== frameId) return;
      showArt();
      state.textContent = 'Location map unavailable';
      message.textContent = 'Showing a route illustration. Select Refresh to retry.';
    }
    if (fix && Math.abs(fix.lat) > 85.05112878) return fail();
    const tiles = 2 ** level;
    const x = center.x * tiles;
    const y = center.y * tiles;
    const left = Math.round(width / 2 - x * 256);
    const top = Math.round(height / 2 - y * 256);
    const images = [];
    for (let col = Math.floor(-left / 256); col * 256 + left < width; col++) {
      for (let row = Math.floor(-top / 256); row * 256 + top < height; row++) {
        if (row < 0 || row >= tiles) continue;
        const tile = new Image();
        tile.referrerPolicy = 'no-referrer';
        tile.alt = '';
        tile.style.left = (col * 256 + left) + 'px';
        tile.style.top = (row * 256 + top) + 'px';
        tile.src = 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/'
          + level + '/' + row + '/' + ((col + tiles) % tiles);
        images.push(tile);
      }
    }
    const timeout = setTimeout(fail, 12000);
    Promise.all(images.map(image => image.decode())).then(() => {
      if (id !== frameId) return;
      art.hidden = true;
      credit.hidden = surface.hidden = false;
      surface.replaceChildren(...images);
      if (home || courier) {
        const size = tiles * 256;
        const together = home && courier && Math.hypot(home.x - courier.x, home.y - courier.y) * size < 46;
        if (home && courier && !together) connect(home, courier, size, left, top);
        if (home && !together) pin('fa-house', home, size, left, top, 'Delivery destination');
        if (courier) pin('fa-truck' + (stale ? ' stale' : ''), courier, size, left, top, 'Courier');
        zoomIn.disabled = level >= 16;
        zoomOut.disabled = level <= 3;
        find('#zoom-fit').hidden = zoom === null;
        controls.dataset.level = level;
        controls.hidden = false;
      }
      describe();
    }).catch(fail).finally(() => clearTimeout(timeout));
  }

  function setFix(location, checkedAt, target = null) {
    clearTimeout(expiry);
    if (!!location !== !!fix || !!destination !== !!target) zoom = null;
    destination = target;
    fix = location;
    const age = fix ? Date.parse(checkedAt) - Date.parse(fix.timestamp) : 0;
    stale = age >= staleAfter;
    if (fix && !stale) {
      expiry = setTimeout(() => { stale = true; describe(); }, staleAfter - age);
    }
    describe();
    draw();
  }

  async function check() {
    if (busy || document.hidden) return;
    clearTimeout(timer);
    busy = true;
    refresh.disabled = true;
    refresh.setAttribute('aria-busy', 'true');
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);
    let retry = true;
    try {
      const response = await fetch(panel.dataset.trackingUrl, {
        cache: 'no-store', credentials: 'same-origin', signal: controller.signal
      });
      if (response.redirected || [401, 403, 404].includes(response.status)) {
        retry = false;
        setFix(null);
        sync.textContent = 'Tracking access has changed. Reload the page to check your session.';
        return;
      }
      if (!response.ok) throw Error();
      const data = await response.json();
      if (!data.status || !Number.isFinite(Date.parse(data.checked_at))) throw Error();
      if (data.status !== panel.dataset.orderStatus || data.tracking_revision !== panel.dataset.revision) {
        retry = false;
        location.reload();
        return;
      }
      const point = data.driver_location;
      if (point && (!['shipped','out_for_delivery'].includes(data.status) ||
          !Number.isFinite(point.lat) || !Number.isFinite(point.lng) ||
          Math.abs(point.lat) > 90 || Math.abs(point.lng) > 180 ||
          !Number.isFinite(Date.parse(point.timestamp)) || Date.parse(point.timestamp) > Date.parse(data.checked_at))) {
        throw Error();
      }
      const target = data.destination;
      if (target && (!Number.isFinite(target.lat) || !Number.isFinite(target.lng) ||
          Math.abs(target.lat) > 85 || Math.abs(target.lng) > 180)) throw Error();
      setFix(point || null, data.checked_at, target);
      sync.textContent = 'Checks for updates every 30 seconds.';
    } catch {
      if (fix) { stale = true; describe(); }
      draw();
      sync.textContent = 'Could not refresh tracking. Retrying in 30 seconds.';
    } finally {
      clearTimeout(timeout);
      busy = false;
      refresh.disabled = false;
      refresh.removeAttribute('aria-busy');
      if (retry && !document.hidden) timer = setTimeout(check, interval);
    }
  }

  refresh.hidden = false;
  zoomIn.addEventListener('click', () => { zoom = Math.min(16, Number(controls.dataset.level) + 1); draw(); });
  zoomOut.addEventListener('click', () => { zoom = Math.max(3, Number(controls.dataset.level) - 1); draw(); });
  find('#zoom-fit').addEventListener('click', () => { zoom = null; draw(); });
  new ResizeObserver(draw).observe(surface);
  refresh.addEventListener('click', check);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) clearTimeout(timer);
    else check();
  });
  check();
})();
