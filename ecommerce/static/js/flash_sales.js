(() => {
  const root = document.getElementById('fsPage');
  if (!root) return;

  const grid = root.querySelector('#fsGrid');
  const cards = Array.from(root.querySelectorAll('[data-sale-id]'));
  const categories = Array.from(root.querySelectorAll('[data-fs-category]'));
  const sort = root.querySelector('#fsSort');
  const brand = root.querySelector('#fsBrand');
  const available = root.querySelector('#fsAvailable');
  const status = root.querySelector('#fsStatus');
  const refresh = root.querySelector('#fsRefresh');
  const preview = root.querySelector('#fsPreview');
  const query = new URLSearchParams(location.search);
  let category = categories.some(button => button.dataset.fsCategory === query.get('category'))
    ? query.get('category') : 'all';

  const sorts = {
    new: card => -Date.parse(card.dataset.fsCreated),
    'price-asc': card => Number(card.dataset.fsPrice),
    'price-desc': card => -Number(card.dataset.fsPrice),
    discount: card => -Number(card.dataset.fsDiscount),
    ending: card => Date.parse(card.dataset.fsEnd),
  };

  function displayDeals(reorder = false) {
    categories.forEach(button => {
      button.setAttribute('aria-pressed', String(button.dataset.fsCategory === category));
    });
    if (!grid) return;
    let visible = 0;
    cards.forEach(card => {
      card.hidden = card.dataset.fsEnded === 'true'
        || (category !== 'all' && !card.dataset.fsGroups.split(' ').includes(category))
        || (brand?.value && card.dataset.fsBrand !== brand.value)
        || (available.checked && Number(card.dataset.fsStock) < 1);
      if (!card.hidden) visible += 1;
    });
    if (reorder) {
      const key = sorts[sort.value];
      const ordered = cards.slice().sort((first, second) => key(first) - key(second));
      if (ordered.some((card, index) => grid.children[index] !== card)) grid.append(...ordered);
    }
    root.querySelector('#fsResults').textContent = visible + (visible === 1 ? ' deal' : ' deals');
    root.querySelector('#fsFilteredEmpty').hidden = visible > 0;
  }

  const filters = root.querySelector('#fsFilters');
  if (filters) {
    filters.hidden = false;
    if (Object.hasOwn(sorts, query.get('sort'))) sort.value = query.get('sort');
    if (brand && Array.from(brand.options).some(option => option.value === query.get('brand'))) {
      brand.value = query.get('brand');
    }
    available.checked = query.get('stock') === '1';
  }

  function saveFilters() {
    const url = new URL(location.href);
    const filters = {category: category === 'all' ? '' : category, sort: sort?.value, brand: brand?.value, stock: available?.checked ? '1' : ''};
    Object.entries(filters).forEach(([key, value]) => {
      if (value) url.searchParams.set(key, value);
      else url.searchParams.delete(key);
    });
    history.replaceState(null, '', url);
  }
  function updateFilters() {
    displayDeals(true);
    saveFilters();
  }
  categories.forEach(button => button.addEventListener('click', () => {
    category = button.dataset.fsCategory;
    updateFilters();
  }));
  [sort, brand, available].filter(Boolean).forEach(control => control.addEventListener('change', updateFilters));
  root.querySelector('[data-fs-reset]')?.addEventListener('click', () => {
    category = 'all';
    sort.value = 'ending';
    if (brand) brand.value = '';
    available.checked = false;
    updateFilters();
    categories[0].focus();
  });
  displayDeals(true);

  if (typeof preview.showModal === 'function') {
    root.querySelectorAll('[data-fs-preview]').forEach(button => {
      button.hidden = false;
      button.addEventListener('click', () => {
        const card = button.closest('.fs-card');
        const link = card.querySelector('.fs-product-link');
        const cardImage = card.querySelector('.fs-media img');
        const image = preview.querySelector('img');
        image.hidden = !cardImage;
        if (cardImage) image.src = cardImage.currentSrc || cardImage.src;
        preview.querySelector('#fsPreviewName').textContent = link.textContent;
        preview.querySelector('#fsPreviewPrice').textContent = card.querySelector('[data-fs-sale-price]').textContent;
        preview.querySelector('#fsPreviewLink').href = link.href;
        preview.showModal();
      });
    });
  }

  function setAvailability(card, count, ended = false) {
    card.dataset.fsStock = count;
    card.dataset.fsEnded = String(ended);
    const busy = card.querySelector('.fs-add-form').dataset.busy === 'true';
    card.querySelectorAll('[data-fs-purchase]').forEach(button => {
      button.disabled = ended || count < 1 || (busy && button.closest('.fs-add-form') !== null);
    });
    const quantity = card.querySelector('[data-fs-limit]');
    quantity.disabled = ended || count < 1;
    if (count > 0) {
      quantity.max = Math.min(count, Number(quantity.dataset.fsLimit));
      if (Number(quantity.value) > Number(quantity.max)) quantity.value = quantity.max;
    }
    card.querySelector('[data-fs-stock-label]').textContent = ended ? 'Sale ended' : count < 1 ? 'Sold out' : count + ' left';
  }

  root.addEventListener('submit', async event => {
    const form = event.target;
    if (form.matches('form[action*="/cart/buy-now/"]')) {
      const quantity = form.closest('.fs-card')?.querySelector('[data-fs-limit]');
      if (quantity && !quantity.reportValidity()) event.preventDefault();
      if (quantity && form.elements.quantity) form.elements.quantity.value = quantity.value;
      return;
    }
    if (!form.matches('.fs-add-form')) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    const button = form.querySelector('button');
    if (button.disabled) return;
    const card = form.closest('.fs-card');
    const message = card.querySelector('.fs-card-message');
    const body = new FormData(form);
    form.dataset.busy = 'true';
    button.disabled = true;
    message.textContent = 'Adding to cart…';
    try {
      const send = () => fetch(form.action, {
        method: 'POST', body, headers: {'X-Requested-With': 'XMLHttpRequest'},
      });
      const response = await (window.cartifyEnqueue ? window.cartifyEnqueue(send) : send());
      const result = await response.json();
      if (!response.ok || !result.ok) {
        message.textContent = result.error || 'Could not add this deal.';
        syncDeals();
        return;
      }
      message.textContent = 'Added to cart at ₹' + result.price;
      const badge = document.getElementById('bbCartBadge');
      if (badge) badge.textContent = result.cart_count;
      if (window.showToast) window.showToast(message.textContent, 'success');
    } catch {
      message.textContent = 'Could not confirm the cart update. Check your cart before trying again.';
    } finally {
      form.dataset.busy = 'false';
      button.disabled = card.dataset.fsEnded === 'true' || Number(card.dataset.fsStock) < 1;
    }
  }, true);

  let clockBase = Date.parse(root.dataset.serverNow);
  let monotonicBase = performance.now();
  let syncing = false;
  const clocks = Array.from(root.querySelectorAll('[data-fs-countdown]')).map(element => ({
    element, deadline: Date.parse(element.dataset.fsCountdown), digits: element.querySelector('.fs-clock-digits'),
    expired: element.querySelector('.fs-clock-expired'), units: Array.from(element.querySelectorAll('[data-fs-unit]')),
  }));
  function tick() {
    const now = clockBase + performance.now() - monotonicBase;
    clocks.forEach(clock => {
      if (!Number.isFinite(clock.deadline) || clock.expired.hidden === false) return;
      const seconds = Math.max(0, Math.ceil((clock.deadline - now) / 1000));
      const units = [Math.floor(seconds / 86400), Math.floor(seconds / 3600) % 24, Math.floor(seconds / 60) % 60, seconds % 60];
      units.forEach((value, index) => {
        const text = String(value).padStart(2, '0');
        if (clock.units[index].textContent !== text) clock.units[index].textContent = text;
      });
      if (seconds === 0) {
        clock.digits.hidden = true;
        clock.expired.hidden = false;
        const card = clock.element.closest('.fs-card');
        if (card) {
          setAvailability(card, 0, true);
          displayDeals();
        }
        syncDeals();
      }
    });
  }

  const enable = root.querySelector('#fsEnableAlerts');
  const clear = root.querySelector('#fsClearAlerts');
  const alertStatus = root.querySelector('#fsAlertStatus');
  const notifyButtons = Array.from(root.querySelectorAll('[data-fs-notify]'));
  const storageKey = 'cartify.electronics-sale-alerts';
  let preferences = {all: false, reminders: []};
  try {
    const saved = JSON.parse(localStorage.getItem(storageKey));
    if (saved && Array.isArray(saved.reminders)) preferences = saved;
  } catch { /* preferences may be unavailable on this device */ }

  const notificationsSupported = window.isSecureContext && 'Notification' in window;
  const shownLive = new Set(cards.map(card => card.dataset.saleId));
  const announced = new Set();
  function showPreferences() {
    const granted = notificationsSupported && Notification.permission === 'granted';
    enable.hidden = !notificationsSupported;
    enable.textContent = preferences.all && granted ? 'Disable Sale Alerts' : 'Enable Sale Alerts';
    clear.hidden = !preferences.reminders.length;
    notifyButtons.forEach(button => {
      button.hidden = !notificationsSupported;
      const saved = preferences.reminders.includes(button.dataset.fsNotify);
      button.setAttribute('aria-pressed', String(saved));
      button.textContent = saved ? 'Remove reminder' : 'Notify Me';
    });
    if (!notificationsSupported) alertStatus.textContent = 'Browser alerts are unavailable on this device.';
    else if (Notification.permission === 'denied') alertStatus.textContent = 'Allow notifications in your browser settings to receive alerts.';
    else if (granted && (preferences.all || preferences.reminders.length)) alertStatus.textContent = 'Your alert preferences are saved on this device.';
  }
  async function savePreferences(next, requiresPermission = false) {
    if (requiresPermission && Notification.permission !== 'granted') {
      try {
        if (await Notification.requestPermission() !== 'granted') {
          alertStatus.textContent = 'Allow notifications in your browser settings to receive alerts.';
          return;
        }
      } catch {
        alertStatus.textContent = 'This browser could not request notification permission.';
        return;
      }
    }
    try {
      localStorage.setItem(storageKey, JSON.stringify(next));
    } catch {
      alertStatus.textContent = 'Your browser could not save this preference.';
      return;
    }
    preferences = next;
    alertStatus.textContent = 'Your alert preferences were updated.';
    showPreferences();
  }
  enable.addEventListener('click', () => {
    const all = !(preferences.all && Notification.permission === 'granted');
    savePreferences({...preferences, all}, all);
  });
  clear.addEventListener('click', () => savePreferences({...preferences, reminders: []}));
  notifyButtons.forEach(button => button.addEventListener('click', () => {
    const id = button.dataset.fsNotify;
    const alreadySaved = preferences.reminders.includes(id);
    const reminders = alreadySaved ? preferences.reminders.filter(value => value !== id) : [...preferences.reminders, id];
    savePreferences({...preferences, reminders}, !alreadySaved);
  }));
  showPreferences();

  function sendAlerts(live) {
    if (!notificationsSupported || Notification.permission !== 'granted') return;
    const triggered = [];
    live.forEach(sale => {
      const id = String(sale.id);
      if (sale.is_sold_out || announced.has(id)) return;
      if (!preferences.reminders.includes(id) && !(preferences.all && !shownLive.has(id))) return;
      announced.add(id);
      triggered.push(id);
      const text = sale.product_name + ' is now on flash sale.';
      try { new Notification('Cartify Flash Sales', {body: text, tag: 'cartify-sale-' + id}); }
      catch { alertStatus.textContent = text; }
    });
    if (preferences.reminders.some(id => triggered.includes(id))) {
      savePreferences({...preferences, reminders: preferences.reminders.filter(id => !triggered.includes(id))});
    }
  }

  function updateCards(live) {
    const saleMap = new Map(live.map(sale => [String(sale.id), sale]));
    cards.forEach(card => {
      const sale = saleMap.get(card.dataset.saleId);
      if (!sale) {
        setAvailability(card, 0, true);
        return;
      }
      card.dataset.fsPrice = sale.sale_price;
      card.dataset.fsDiscount = sale.discount_percent;
      card.querySelector('[data-fs-sale-price]').textContent = '₹' + sale.sale_price;
      card.querySelector('[data-fs-original]').textContent = '₹' + sale.original_price;
      card.querySelector('[data-fs-percent]').textContent = sale.discount_percent;
      card.querySelector('progress').value = sale.claimed_percent;
      setAvailability(card, sale.remaining_stock);
    });
    displayDeals(true);
  }

  const sortedIds = entries => entries.map(String).sort().join(',');
  const expectedLive = sortedIds(cards.map(card => card.dataset.saleId));
  const expectedUpcoming = sortedIds(notifyButtons.map(button => button.dataset.fsNotify));
  const expectedTimes = new Map([
    ...cards.map(card => [card.dataset.saleId, Date.parse(card.dataset.fsEnd)]),
    ...notifyButtons.map(button => [
      button.dataset.fsNotify,
      Date.parse(button.closest('article').querySelector('[data-fs-countdown]').dataset.fsCountdown),
    ]),
  ]);
  const heroClock = clocks.find(clock => clock.element.closest('.fs-hero'));
  const sameSecond = (first, second) => Math.floor(first / 1000) === Math.floor(second / 1000);

  async function syncDeals() {
    if (syncing) return;
    syncing = true;
    if (!status.textContent) status.textContent = 'Checking current deals…';
    try {
      const response = await fetch(root.dataset.statusUrl, {cache: 'no-store'});
      if (!response.ok) throw new Error('Status unavailable');
      const result = await response.json();
      const timestamp = Date.parse(result.now);
      if (Number.isFinite(timestamp)) {
        clockBase = timestamp;
        monotonicBase = performance.now();
      }
      const live = result.sales.filter(sale => sale.status === 'live');
      const upcoming = result.sales.filter(sale => sale.status === 'upcoming');
      sendAlerts(live);
      updateCards(live);
      const nextEnd = live.filter(sale => !sale.is_sold_out).map(sale => Date.parse(sale.end));
      const nextStart = upcoming.map(sale => Date.parse(sale.start));
      const heroDeadline = Math.min(...(nextEnd.length ? nextEnd : nextStart));
      const changed = sortedIds(live.map(sale => sale.id)) !== expectedLive
        || sortedIds(upcoming.map(sale => sale.id)) !== expectedUpcoming
        || !sameSecond(heroClock?.deadline ?? Infinity, heroDeadline)
        || [...live, ...upcoming].some(sale => !sameSecond(
          expectedTimes.get(String(sale.id)), Date.parse(sale.status === 'live' ? sale.end : sale.start),
        ))
        || clocks.some(clock => clock.expired.hidden === false);
      if (changed && !preview.open && !root.contains(document.activeElement)) {
        location.reload();
        return;
      }
      refresh.href = location.href;
      refresh.hidden = !changed;
      status.textContent = changed ? 'The sale schedule changed. Refresh to see the latest deals.' : '';
    } catch {
      status.textContent = 'Could not refresh sale availability. We’ll retry shortly.';
    } finally {
      syncing = false;
    }
  }

  tick();
  setInterval(tick, 1000);
  setInterval(syncDeals, 15000);
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) syncDeals();
  });
})();
