/* ==========================================================================
   Order Tracking — Live Map Logic
   Extracted from templates/order_tracking/track_order.html into
   static/js so JS lives in its own file per project conventions.

   Responsibilities:
   - Initialize a Leaflet map EXACTLY ONCE, centered on the delivery
     address (defaulting to Mumbai 19.0760 / 72.8777 if none is available).
   - Load the basemap from the provider configured in DEFAULT_TILE_PROVIDER
     below (Esri World Street Map — free, no API key, attribution required).
     If the provider cannot serve tiles, the tile layer is removed after a
     handful of failures (no endless retries of blocked URLs) and a clean
     fallback message is shown inside the map area; markers and the
     tracking line keep rendering on top of a neutral background.
   - Show the customer destination marker IMMEDIATELY after the map loads
     (even before the first API response), so the map never looks empty.
   - Draw the tracking line (dashed polyline) between the delivery partner
     and the customer and move the partner marker on every update.
   - Poll the tracking API every 5 seconds (Fetch API) and update markers,
     tracking line, ETA, distance remaining, speed, driver card, timeline.
   - Defensive checks + console logging so failures are visible in DevTools
     instead of silently leaving a blank map.
   ========================================================================== */
(function () {
  'use strict';

  console.log('[order-tracking] script loaded');

  // Default coordinates (Mumbai) used whenever the API hasn't returned
  // real delivery coordinates yet, or something is missing/invalid.
  var DEFAULT_LAT = 19.0760;
  var DEFAULT_LNG = 72.8777;
  var POLL_INTERVAL_MS = 5000; // refresh every 5 seconds, per requirement

  /* ---------------------------------------------------------------------
   * Basemap tile provider
   *
   * Esri World Street Map (ArcGIS Online, server.arcgisonline.com)
   *   - Free to use, NO API key required.
   *   - Attribution to Esri + its data sources is REQUIRED; it is rendered
   *     by Leaflet's attribution control (bottom-right of the map).
   *   - Subject to Esri's Terms of Use: normal interactive viewing only —
   *     no bulk/offline downloading or scraping of tiles.
   *   - Street-level coverage of India is published up to zoom 17; deeper
   *     zooms return "Map data not yet available" placeholders, so
   *     maxNativeZoom is capped at 17 and Leaflet upscales to maxZoom 19.
   *   - The URL uses {z}/{y}/{x} (ArcGIS row/column order), not {z}/{x}/{y}.
   *
   * The provider can be swapped WITHOUT editing this file by passing a
   * `tileProvider` object of the same shape in window.ORDER_TRACKING_CONFIG
   * (e.g. a keyed CARTO / Stadia URL), following the OSMF recommendation
   * not to hard-code tile URLs into the application.
   * ------------------------------------------------------------------- */
  var DEFAULT_TILE_PROVIDER = {
    name: 'Esri World Street Map',
    url: 'https://server.arcgisonline.com/ArcGIS/rest/services/World_Street_Map/MapServer/tile/{z}/{y}/{x}',
    attribution: 'Tiles &copy; <a href="https://www.esri.com/">Esri</a> &mdash; Sources: Esri, HERE, Garmin, USGS, Intermap, INCREMENT P, NRCan, Esri Japan, METI, Esri China (Hong Kong), Esri Korea, Esri (Thailand), NGCC, &copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors, and the GIS User Community',
    maxZoom: 19,
    maxNativeZoom: 17
  };

  // Number of failed tile requests (with ZERO successful ones) after which
  // we stop asking the provider for tiles and show the fallback message.
  // Note: a tile layer is also removed immediately if the one-time HTTP
  // probe (see probeTileProvider) reports a non-2xx status such as 403.
  var TILE_ERROR_THRESHOLD = 6;

  // 1x1 transparent PNG used in place of any tile that fails to load, so the
  // browser never renders a "broken image" icon or a provider error tile.
  var BLANK_TILE = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=';

  var config = window.ORDER_TRACKING_CONFIG || {};
  var orderId = config.orderId;
  var apiUrl = config.apiUrl || ('/orders/track/api/' + orderId + '/');
  var tileProvider = (config.tileProvider && config.tileProvider.url) ? config.tileProvider : DEFAULT_TILE_PROVIDER;

  if (!config.orderId) {
    console.warn('[order-tracking] ORDER_TRACKING_CONFIG missing/incomplete. Using apiUrl:', apiUrl);
  }

  var map = null;
  var baseLayer = null;        // basemap tile layer (null once removed on failure)
  var tilesLoaded = 0;         // successful tile loads in this page session
  var tileErrors = 0;          // failed tile loads in this page session
  var driverMarker = null;     // delivery partner marker
  var deliveryMarker = null;   // customer destination marker
  var routeLine = null;        // tracking line between partner and customer
  var hasFittedInitialBounds = false;

  /* ---------------------------------------------------------------------
   * Map + marker setup
   * ------------------------------------------------------------------- */

  function initMap(lat, lng) {
    // Guard: initialise the Leaflet map exactly once. Leaflet throws
    // "Map container is already initialized" on a second L.map() call for
    // the same element, and a duplicate tile layer would double the number
    // of tile requests sent to the provider.
    if (map) {
      console.warn('[order-tracking] initMap() called again — map already initialized, skipping.');
      return;
    }

    var mapEl = document.getElementById('tracking-map');
    if (!mapEl) {
      console.error('[order-tracking] #tracking-map element not found in DOM.');
      return;
    }

    if (typeof L === 'undefined') {
      console.error('[order-tracking] Leaflet (L) is not defined — the Leaflet <script> tag failed to load. Check network/CDN access.');
      showMapFallback();
      return;
    }

    // Fall back to default coordinates if anything invalid was passed in.
    if (typeof lat !== 'number' || isNaN(lat)) lat = DEFAULT_LAT;
    if (typeof lng !== 'number' || isNaN(lng)) lng = DEFAULT_LNG;

    // Force height on container (some browsers need explicit px before init)
    mapEl.style.height = mapEl.style.height || '550px';
    mapEl.style.minHeight = mapEl.style.minHeight || '550px';
    mapEl.style.width = '100%';

    try {
      map = L.map('tracking-map', {
        center: [lat, lng],
        zoom: 13,
        zoomControl: true // requirement: zoom controls
      });
    } catch (e) {
      console.error('[order-tracking] L.map() failed to initialize:', e);
      return;
    }

    // Basemap tiles — see the DEFAULT_TILE_PROVIDER notes at the top of
    // this file for provider, licensing and fallback behaviour.
    addBaseLayer();

    // Show a marker immediately so the map is never empty, even before
    // the first tracking API response comes back.
    deliveryMarker = L.marker([lat, lng], { icon: createDeliveryIcon() }).addTo(map);
    deliveryMarker.bindPopup('<strong>Delivery Location</strong><br>' + lat.toFixed(4) + ', ' + lng.toFixed(4));

    // Force Leaflet to recalculate size after layout settles (fixes gray-tile bug
    // caused by the map being initialized while its container was hidden/animating).
    setTimeout(function () {
      if (map) map.invalidateSize();
    }, 200);
    setTimeout(function () {
      if (map) map.invalidateSize();
    }, 800);

    console.log('[order-tracking] Map initialized at', lat, lng);
  }

  /* ---------------------------------------------------------------------
   * Basemap layer + clean fallback
   * ------------------------------------------------------------------- */

  function addBaseLayer() {
    if (!map || baseLayer) return; // never add the tile layer twice

    baseLayer = L.tileLayer(tileProvider.url, {
      attribution: tileProvider.attribution || '',
      maxZoom: tileProvider.maxZoom || 19,
      maxNativeZoom: tileProvider.maxNativeZoom || tileProvider.maxZoom || 19,
      subdomains: tileProvider.subdomains || 'abc',
      errorTileUrl: BLANK_TILE
    });

    baseLayer.on('tileload', function (evt) {
      // After a failure Leaflet swaps in errorTileUrl and fires a second
      // 'tileload' for that placeholder — don't count it as a real tile.
      if (evt && evt.tile && evt.tile.getAttribute('src') === BLANK_TILE) return;
      tilesLoaded++;
      if (tilesLoaded === 1) {
        console.log('[order-tracking] Basemap tiles loading OK from ' + tileProvider.name);
        hideMapFallback();
      }
    });

    baseLayer.on('tileerror', function (evt) {
      tileErrors++;
      console.warn('[order-tracking] Tile failed to load: ' + (evt && evt.tile ? evt.tile.src : '(unknown)'));
      if (tilesLoaded === 0 && tileErrors >= TILE_ERROR_THRESHOLD) {
        disableBaseLayer(tileErrors + ' tile requests failed, 0 loaded');
      }
    });

    // Fires once every visible tile has either loaded or failed. Catches
    // small viewports where fewer than TILE_ERROR_THRESHOLD tiles exist.
    baseLayer.on('load', function () {
      if (tilesLoaded === 0 && tileErrors > 0) {
        disableBaseLayer(tileErrors + ' tile requests failed, 0 loaded');
      }
    });

    baseLayer.addTo(map);
    probeTileProvider();
  }

  // <img> tiles cannot see HTTP status codes: a provider that answers 403
  // with an "access blocked" image (the original OpenStreetMap failure mode)
  // "loads" successfully as far as Leaflet is concerned. So, ONCE per page
  // load, fetch a single tile for the current view and check the status.
  // Providers without CORS headers make the fetch opaque/fail — that is
  // treated as inconclusive and the tileerror counters above take over.
  function probeTileProvider() {
    if (!map || !baseLayer || typeof fetch !== 'function') return;
    var z = Math.min(Math.round(map.getZoom()), tileProvider.maxNativeZoom || tileProvider.maxZoom || 19);
    var p = map.project(map.getCenter(), z).divideBy(256).floor();
    var subdomains = tileProvider.subdomains || 'abc';
    var url;
    try {
      url = L.Util.template(tileProvider.url, { x: p.x, y: p.y, z: z, s: subdomains[0], r: '' });
    } catch (e) {
      return; // unexpected template placeholder — skip the probe
    }
    fetch(url, { mode: 'cors', cache: 'force-cache', credentials: 'omit' })
      .then(function (res) {
        if (res.ok) return;
        disableBaseLayer('provider returned HTTP ' + res.status);
      })
      .catch(function () {
        console.info('[order-tracking] Tile probe inconclusive (no CORS or network error); relying on tile error counters.');
      });
  }

  // Provider is unusable: remove the layer so Leaflet stops requesting tiles
  // entirely — no retry loop against a blocked/unavailable provider — and show
  // a clean message in the map area instead of a grid of error tiles.
  // Markers and the tracking line remain visible on the neutral background.
  function disableBaseLayer(reason) {
    if (!map || !baseLayer) return;
    console.error('[order-tracking] ' + tileProvider.name + ' is not serving tiles (' + reason + ') — basemap removed, fallback shown.');
    map.removeLayer(baseLayer);
    baseLayer = null;
    showMapFallback();
  }

  // Reveals the #mapFallback card rendered by the template. The default
  // message text comes from the template so it is translated via Django
  // i18n; callers may pass overrides when a more specific message is needed.
  function showMapFallback(title, text) {
    var el = document.getElementById('mapFallback');
    if (!el) return;
    var titleEl = document.getElementById('mapFallbackTitle');
    var textEl = document.getElementById('mapFallbackText');
    if (title && titleEl) titleEl.textContent = title;
    if (text && textEl) textEl.textContent = text;
    el.hidden = false;
  }

  function hideMapFallback() {
    var el = document.getElementById('mapFallback');
    if (el) el.hidden = true;
  }

  function createDeliveryIcon() {
    return L.divIcon({
      html: '<div style="background:#ff2d55;color:#fff;width:36px;height:36px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:1rem;border:3px solid #fff;box-shadow:0 2px 8px rgba(0,0,0,.3);"><i class="fa-solid fa-location-dot"></i></div>',
      className: '',
      iconSize: [36, 36],
      iconAnchor: [18, 18]
    });
  }

  function createDriverIcon() {
    return L.divIcon({
      html: '<div style="background:#00c853;color:#fff;width:36px;height:36px;border-radius:50%;display:flex;align-items:center;justify-content:center;font-size:1rem;border:3px solid #fff;box-shadow:0 2px 8px rgba(0,0,0,.3);"><i class="fa-solid fa-truck"></i></div>',
      className: '',
      iconSize: [36, 36],
      iconAnchor: [18, 18]
    });
  }

  /* ---------------------------------------------------------------------
   * Tracking line — dashed polyline between the delivery partner and the
   * customer. Drawn locally with Leaflet; no external routing service.
   * ------------------------------------------------------------------- */

  function drawRoute(driverLatLng, deliveryLatLng) {
    if (!map) return;
    if (routeLine) {
      // Update the existing polyline in place instead of removing/re-adding
      // a layer on every poll.
      routeLine.setLatLngs([driverLatLng, deliveryLatLng]);
      return;
    }
    routeLine = L.polyline([driverLatLng, deliveryLatLng], {
      color: '#ff2d55',
      weight: 4,
      opacity: 0.7,
      dashArray: '10, 8'
    }).addTo(map);
  }

  /* ---------------------------------------------------------------------
   * Map data updates (called on every poll)
   * ------------------------------------------------------------------- */

  function updateMap(data) {
    if (!map) return;

    var deliveryLoc = data.delivery_location;
    var driverLoc = data.driver_location;

    // Resolve delivery coordinates, defaulting to Mumbai if missing.
    var dLat = (deliveryLoc && typeof deliveryLoc.lat === 'number') ? deliveryLoc.lat : DEFAULT_LAT;
    var dLng = (deliveryLoc && typeof deliveryLoc.lng === 'number') ? deliveryLoc.lng : DEFAULT_LNG;

    // Add/update delivery (customer) marker
    if (!deliveryMarker) {
      deliveryMarker = L.marker([dLat, dLng], { icon: createDeliveryIcon() }).addTo(map);
      deliveryMarker.bindPopup('<strong>Delivery Location</strong><br>' + dLat.toFixed(4) + ', ' + dLng.toFixed(4));
    } else {
      deliveryMarker.setLatLng([dLat, dLng]);
    }

    // Add/update driver marker + route
    if (driverLoc && typeof driverLoc.lat === 'number' && typeof driverLoc.lng === 'number') {
      var driverLatLng = [driverLoc.lat, driverLoc.lng];
      var deliveryLatLng = [dLat, dLng];

      if (!driverMarker) {
        driverMarker = L.marker(driverLatLng, { icon: createDriverIcon() }).addTo(map);
      } else {
        // Live marker movement: just move the existing marker, no re-add.
        driverMarker.setLatLng(driverLatLng);
      }
      var driverPopupHtml = '<strong>Delivery Driver</strong><br>Speed: ' + (driverLoc.speed || 0) + ' km/h';
      if (driverMarker.getPopup()) driverMarker.setPopupContent(driverPopupHtml);
      else driverMarker.bindPopup(driverPopupHtml);

      // Draw/refresh the tracking line between partner and customer
      drawRoute(driverLatLng, deliveryLatLng);

      // Fit bounds only once initially so the map doesn't jump/zoom every
      // 5 seconds while the user might be exploring the map manually.
      if (!hasFittedInitialBounds) {
        var bounds = L.latLngBounds([driverLatLng, deliveryLatLng]);
        map.fitBounds(bounds, { padding: [60, 60], maxZoom: 15 });
        hasFittedInitialBounds = true;
      }
    } else if (!hasFittedInitialBounds) {
      // No driver location yet — just center on the delivery address.
      map.setView([dLat, dLng], 13);
      hasFittedInitialBounds = true;
    }
  }

  /* ---------------------------------------------------------------------
   * Sidebar / info panel updates
   * ------------------------------------------------------------------- */

  function updateUI(data) {
    // Progress bar
    var progress = data.progress || 0;
    var pEl = document.getElementById('progressPercent');
    var pfEl = document.getElementById('progressFill');
    if (pEl) pEl.textContent = progress + '%';
    if (pfEl) pfEl.style.width = progress + '%';

    // Status-aware ETA / Distance / Speed display
    var isDelivered = data.status === 'delivered';
    var isEarly = data.status === 'placed' || data.status === 'confirmed';

    // ETA
    var etaEl = document.getElementById('etaDisplay');
    if (etaEl) {
      if (isDelivered) {
        etaEl.textContent = 'Delivered';
      } else if (isEarly) {
        etaEl.textContent = 'Preparing';
      } else if (data.estimated_delivery_time) {
        var eta = new Date(data.estimated_delivery_time);
        var now = new Date();
        var diffMs = eta - now;
        if (diffMs > 0) {
          var mins = Math.floor(diffMs / 60000);
          var hrs = Math.floor(mins / 60);
          var remainMins = mins % 60;
          etaEl.textContent = hrs > 0 ? hrs + 'h ' + remainMins + 'm' : remainMins + ' min';
        } else {
          etaEl.textContent = 'Arriving soon';
        }
      } else {
        etaEl.textContent = '--';
      }
    }

    // Distance remaining
    var distEl = document.getElementById('distanceDisplay');
    if (distEl) {
      if (isDelivered) {
        distEl.textContent = '0 km';
      } else if (isEarly) {
        distEl.textContent = '--';
      } else {
        distEl.textContent = (data.distance_remaining || 0) + ' km';
      }
    }

    // Current speed
    var speedEl = document.getElementById('speedDisplay');
    if (speedEl) {
      if (isDelivered) {
        speedEl.textContent = '0 km/h';
      } else if (isEarly) {
        speedEl.textContent = '--';
      } else if (data.driver_location && data.driver_location.speed) {
        speedEl.textContent = data.driver_location.speed + ' km/h';
      } else {
        speedEl.textContent = '--';
      }
    }

    // Driver info card
    var driverInfo = document.getElementById('driverInfo');
    var noDriverInfo = document.getElementById('noDriverInfo');
    var agent = data.driver || data.agent;
    if (agent) {
      if (driverInfo) driverInfo.style.display = 'block';
      if (noDriverInfo) noDriverInfo.style.display = 'none';
      var dnEl = document.getElementById('driverName');
      var dvEl = document.getElementById('driverVehicle');
      var dpEl = document.getElementById('driverPhone');
      var dvnEl = document.getElementById('driverVehicleNo');
      if (dnEl) dnEl.textContent = agent.name || '--';
      if (dvEl) dvEl.textContent = (agent.vehicle_type || '') + (agent.vehicle_number ? ' \u2022 ' + agent.vehicle_number : '');
      if (dpEl) dpEl.textContent = agent.phone || '--';
      if (dvnEl) dvnEl.textContent = agent.vehicle_number || '--';
      // Rating
      var drEl = document.getElementById('driverRating');
      if (drEl && agent.rating) {
        var r = agent.rating, stars = '';
        for (var si = 1; si <= 5; si++) stars += si <= Math.round(r) ? '\u2605' : '\u2606';
        drEl.innerHTML = '<span style="color:#ff9500;">' + stars + '</span> ' + r.toFixed(1);
      }
      // Avatar photo
      var daEl = document.getElementById('driverAvatar');
      if (daEl && agent.photo) {
        daEl.innerHTML = '<img src="' + agent.photo + '" style="width:100%;height:100%;object-fit:cover;border-radius:50%;" alt="">';
      }
      // Call button href
      var cbEl = document.getElementById('driverCallBtn');
      if (cbEl && agent.phone) cbEl.href = 'tel:' + agent.phone;
    } else {
      if (driverInfo) driverInfo.style.display = 'none';
      if (noDriverInfo) noDriverInfo.style.display = 'block';
    }

    // Status timeline (Order Timeline requirement)
    var statusOrder = ['placed', 'confirmed', 'packed', 'shipped', 'out_for_delivery', 'delivered'];
    var currentIdx = statusOrder.indexOf(data.status);
    var items = document.querySelectorAll('#statusTimeline li');
    items.forEach(function (li, idx) {
      li.className = '';
      if (idx < currentIdx) li.classList.add('completed');
      else if (idx === currentIdx) li.classList.add('active');

      var icon = li.querySelector('.status-icon i');
      if (icon && data.status_icons) {
        var statusKey = li.getAttribute('data-status') || statusOrder[idx];
        icon.className = 'fa-solid ' + (data.status_icons[statusKey] || 'fa-circle');
      }

      var p = li.querySelector('.status-text p');
      if (p) {
        if (idx < currentIdx) p.textContent = 'Completed';
        else if (idx === currentIdx) p.textContent = 'Current status';
        else p.textContent = '';
      }
    });

    // Current status badge (if present in the template)
    var statusBadge = document.getElementById('currentStatusBadge');
    if (statusBadge) statusBadge.textContent = data.status_display || '--';
  }

  /* ---------------------------------------------------------------------
   * Live-badge pulse (visual feedback that polling is active)
   * ------------------------------------------------------------------- */

  function pulseLiveBadge() {
    var badge = document.getElementById('liveBadge');
    if (!badge) return;
    badge.classList.add('pulsing');
    setTimeout(function () { badge.classList.remove('pulsing'); }, 600);
  }

  /* ---------------------------------------------------------------------
   * Polling
   * ------------------------------------------------------------------- */

  var pollTimer = null;
  var orderDelivered = false;

  function fetchTrackingData() {
    if (orderDelivered) return; // stop polling once delivered
    fetch(apiUrl, { credentials: 'same-origin' })
      .then(function (r) {
        if (!r.ok) throw new Error('Tracking API returned HTTP ' + r.status);
        return r.json();
      })
      .then(function (data) {
        updateMap(data);
        updateUI(data);
        pulseLiveBadge();
        // Stop polling when delivered
        if (data.status === 'delivered') {
          orderDelivered = true;
          if (pollTimer) clearInterval(pollTimer);
          var badge = document.getElementById('liveBadge');
          if (badge) badge.innerHTML = '<i class="fa-solid fa-check" style="color:#00e676;"></i> DELIVERED';
          console.log('[order-tracking] Order delivered — polling stopped.');
        }
      })
      .catch(function (err) {
        console.error('[order-tracking] Polling fetch error:', err);
      });
  }

  function init() {
    console.log('[order-tracking] init() called, apiUrl =', apiUrl);

    fetch(apiUrl, { credentials: 'same-origin' })
      .then(function (r) {
        if (!r.ok) throw new Error('Tracking API returned HTTP ' + r.status);
        return r.json();
      })
      .then(function (data) {
        var lat = DEFAULT_LAT;
        var lng = DEFAULT_LNG;
        if (data.delivery_location && typeof data.delivery_location.lat === 'number') {
          lat = data.delivery_location.lat;
          lng = data.delivery_location.lng;
        } else {
          console.warn('[order-tracking] No delivery_location in API response, using default Mumbai coordinates.');
        }
        initMap(lat, lng);
        updateMap(data);
        updateUI(data);
        // Don't start polling if already delivered
        if (data.status === 'delivered') {
          orderDelivered = true;
          var badge = document.getElementById('liveBadge');
          if (badge) badge.innerHTML = '<i class="fa-solid fa-check" style="color:#00e676;"></i> DELIVERED';
        }
      })
      .catch(function (err) {
        console.error('[order-tracking] Initial fetch failed — falling back to default map so it is never blank:', err);
        initMap(DEFAULT_LAT, DEFAULT_LNG);
      });

    // Auto-refresh every 5 seconds (stops automatically when delivered)
    pollTimer = setInterval(fetchTrackingData, POLL_INTERVAL_MS);
  }

  // Fullscreen map toggle button
  function initFullscreenToggle() {
    var btn = document.getElementById('mapFullscreenBtn');
    var wrapper = document.getElementById('mapWrapper');
    if (!btn || !wrapper) return;
    btn.addEventListener('click', function () {
      wrapper.classList.toggle('map-fullscreen');
      setTimeout(function () {
        if (map) map.invalidateSize();
      }, 250);
    });
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () {
      init();
      initFullscreenToggle();
    });
  } else {
    init();
    initFullscreenToggle();
  }
})();
