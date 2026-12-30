(() => {
  'use strict';

  const widget = document.querySelector('.ca-widget');
  if (!widget) return;

  const find = (selector) => widget.querySelector(selector);
  const panel = find('.ca-panel');
  const launch = find('.ca-launch');
  document.getElementById('chat-slot')?.append(launch);
  const form = find('.ca-form');
  const textarea = find('textarea');
  const upload = find('.ca-image');
  const messages = find('.ca-messages');
  const scroller = find('.ca-scroll');
  const notice = find('.ca-notice');
  const typing = find('.ca-typing');
  const welcome = find('.ca-welcome');
  const history = find('.ca-history');
  const historyButton = find('[data-control="history"]');
  const csrf = find('input[name="csrfmiddlewaretoken"]').value;
  const urls = widget.dataset;
  const apiRoot = urls.chats.replace(/chats\/$/, '');
  const state = {chat: null, chats: [], beforeChat: null, beforeMessage: null, entries: [], busy: false, preview: ''};
  const priceFormat = new Intl.NumberFormat('en-IN', {style: 'currency', currency: 'INR'});
  const timeFormat = new Intl.DateTimeFormat(undefined, {hour: 'numeric', minute: '2-digit'});
  const scrollEnd = () => { scroller.scrollTop = scroller.scrollHeight; };

  function element(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function button(text, callback, className = 'ca-mini') {
    const node = element('button', className, text);
    node.type = 'button';
    node.addEventListener('click', callback);
    return node;
  }

  function iconButton(label, icon, callback) {
    const node = button('', callback, 'ca-icon');
    node.title = label;
    node.setAttribute('aria-label', label);
    const symbol = element('i', `fa-solid ${icon}`);
    symbol.setAttribute('aria-hidden', 'true');
    node.append(symbol);
    return node;
  }

  function localPath(value) {
    if (typeof value !== 'string' || !value.startsWith('/')) return '';
    const url = new URL(value, window.location.origin);
    return url.origin === window.location.origin ? `${url.pathname}${url.search}${url.hash}` : '';
  }

  function link(text, value, className = 'ca-link') {
    const path = localPath(value);
    const node = element(path ? 'a' : 'span', className, text);
    if (path) node.href = path;
    return node;
  }

  function inform(text = '') {
    notice.textContent = text;
    notice.hidden = !text;
  }

  async function request(path, method = 'GET', payload) {
    const address = localPath(path);
    if (!address) throw new Error('Invalid Cartify link.');
    const headers = {'X-CSRFToken': csrf};
    if (payload && !(payload instanceof FormData)) headers['Content-Type'] = 'application/json';
    const body = payload instanceof FormData ? payload : payload ? JSON.stringify(payload) : undefined;
    const response = await fetch(address, {method, headers, body, credentials: 'same-origin', redirect: 'error'});
    if (!response.ok) {
      const data = await response.json().catch(() => ({}));
      throw new Error(data.error || 'The request could not be completed. Refresh the page and try again.');
    }
    return response;
  }

  async function data(path, method, payload) {
    return (await request(path, method, payload)).json();
  }

  function chatPath(suffix = '') { return `${urls.chats}${state.chat}/${suffix}`; }
  function messagePath(id, suffix) { return `${apiRoot}messages/${id}/${suffix}/`; }
  function currentEntries() { return state.entries.filter((entry) => entry.role === 'assistant'); }

  function cardView(product, messageId) {
    const article = element('article', 'ca-card');
    const image = localPath(product.image);
    if (image) {
      const photo = element('img');
      photo.src = image;
      photo.alt = product.name;
      photo.loading = 'lazy';
      article.append(photo);
    } else {
      article.append(element('div', 'ca-card-image', 'No product image'));
    }
    const heading = element('h4');
    heading.append(link(product.name, product.url, ''));
    article.append(heading);
    if (product.brand) article.append(element('p', '', product.brand));
    const price = element('p', 'ca-price');
    price.append(element('strong', '', priceFormat.format(Number(product.price))));
    if (Number(product.original_price) > Number(product.price)) {
      price.append(element('s', '', priceFormat.format(Number(product.original_price))),
        element('span', '', `${product.discount_percent}% off`));
    }
    article.append(price, element('p', '', product.stock > 0 ? `In stock · ${product.stock} available` : 'Out of stock'),
      element('p', '', product.rating === null ? 'Customer rating unavailable' : `★ ${product.rating}`));
    if (product.highlights?.length) article.append(element('p', '', product.highlights.join(' · ')));
    if (product.ends_at) article.append(element('p', '', `Ends ${dateLabel(product.ends_at)} · ${timeFormat.format(new Date(product.ends_at))}`));
    const actions = element('div', 'ca-card-actions');
    const cartButton = button('Add to cart', () => offerAction(messageId, product.id, 'cart', cartButton));
    cartButton.disabled = product.stock < 1;
    const wishButton = button('Add to wishlist', () => offerAction(messageId, product.id, 'wishlist', wishButton));
    const compareButton = button('Compare', async () => {
      compareButton.disabled = true;
      try {
        await data(product.compare_url, 'POST');
        compareButton.textContent = 'In comparison';
        if (!actions.querySelector('.ca-open-compare')) {
          actions.append(link('Open comparison', urls.compare, 'ca-link ca-open-compare'));
        }
      } catch (error) { inform(error.message); }
      finally { compareButton.disabled = false; }
    });
    actions.append(link('View product', product.url, 'ca-mini'), cartButton, wishButton, compareButton);
    article.append(actions);
    return article;
  }

  function dateLabel(value) {
    const date = new Date(/^\d{4}-\d{2}-\d{2}$/.test(value) ? `${value}T00:00:00` : value);
    return Number.isNaN(date.valueOf()) ? String(value) : date.toLocaleDateString(undefined, {day: 'numeric', month: 'short', year: 'numeric'});
  }

  function detailView(detail) {
    const block = element('div', 'ca-detail');
    if (detail.account_summary) block.append(element('p', '', detail.account_summary));
    if (detail.kind === 'link') block.append(link(detail.label, detail.url));
    if (detail.kind === 'payment') {
      block.append(element('p', '', `UPI · ${detail.status}`), link(detail.label, detail.url));
      if (detail.receipt) block.append(link('View payment receipt', detail.receipt));
    }
    if (detail.kind === 'items') {
      if (detail.items.length) {
        const list = element('ul');
        detail.items.forEach((name) => list.append(element('li', '', name)));
        block.append(list);
      }
      block.append(link(detail.label, detail.url));
    }
    if (detail.kind === 'order') {
      block.append(element('p', '', `${detail.number} · ${detail.status}`));
      if (detail.estimate) block.append(element('p', '', `Estimated delivery ${dateLabel(detail.estimate)}`));
      block.append(link('Open order tracking', detail.url));
    }
    if (detail.kind === 'orders') {
      const list = element('ul');
      detail.orders.forEach((order) => {
        const item = element('li');
        item.append(link(order.number, order.url), document.createTextNode(` · ${dateLabel(order.date)} · ${priceFormat.format(Number(order.amount))} · ${order.status}`));
        list.append(item);
      });
      if (list.children.length) block.append(list);
      block.append(link('Open all orders', detail.url));
    }
    if (detail.kind === 'coupons') {
      const list = element('ul');
      detail.coupons.forEach((coupon) => {
        const savings = coupon.kind === 'percent' ? `${Number(coupon.discount)}%` : priceFormat.format(Number(coupon.discount));
        const minimum = Number(coupon.minimum) ? ` · Minimum ${priceFormat.format(Number(coupon.minimum))}` : '';
        list.append(element('li', '', `${coupon.code} · ${savings} off${minimum} · Expires ${dateLabel(coupon.expires_at)}`));
      });
      if (list.children.length) block.append(list);
      block.append(link('Open my coupons', detail.url));
    }
    if (detail.kind === 'price_history') {
      block.append(element('p', '', `${detail.product} · Recorded regular prices`));
      if (detail.points.length) {
        const list = element('ul');
        detail.points.slice(-6).forEach((point) => list.append(element('li', '', `${dateLabel(point.date)} · ${priceFormat.format(Number(point.price))}`)));
        block.append(list);
      } else block.append(element('p', '', 'No price observations recorded.'));
      block.append(link('View product and price history', detail.url));
    }
    if (detail.kind === 'comparison') {
      const table = element('table');
      const header = table.createTHead().insertRow();
      ['Product', 'Price', 'Stock', 'Specifications'].forEach((heading) => {
        const head = element('th', '', heading);
        head.scope = 'col';
        header.append(head);
      });
      const body = table.createTBody();
      detail.products.forEach((product) => {
        const row = body.insertRow();
        [product.name, priceFormat.format(Number(product.price)), String(product.stock),
          product.features.join(' · ') || 'See product details'].forEach((value) => { row.insertCell().textContent = value; });
      });
      block.append(table, link('Open comparison list', detail.url));
    }
    if (detail.kind === 'quantity') {
      block.append(link('Open cart and edit quantity', urls.cart));
    }
    if (detail.kind === 'market_prices') {
      const list = element('ul');
      detail.offers.forEach((offer) => {
        const listed = priceFormat.format(Number(offer.selling_price));
        const total = offer.total_including_shipping === null ? 'shipping unknown' :
          priceFormat.format(Number(offer.total_including_shipping)) + ' delivered';
        list.append(element('li', '', offer.store + ' · ' + listed + ' listed · ' + total));
      });
      if (list.children.length) block.append(list);
      if (detail.offers.length === 0) block.append(element('p', '', 'No fresh, in-stock offers are available.'));
      if (detail.best_store) block.append(element('p', '', 'Best delivered deal · ' + detail.best_store));
      if (detail.savings !== null) block.append(element('p', '', 'Potential savings · ' + priceFormat.format(Number(detail.savings))));
      block.append(link('Open AI Price Comparison', detail.url));
    }
    return block;
  }

  function actionView(action) {
    const block = element('div', 'ca-action');
    const target = action.kind === 'wishlist' ? 'wishlist' : 'cart';
    const descriptionByAction = {
      remove: `Remove ${action.product} from your cart?`,
      update: `Set the quantity of ${action.product} to ${action.quantity}?`,
    };
    const confirmationByAction = {remove: 'Confirm removal', update: 'Confirm quantity'};
    const completedByAction = {remove: 'Removed from cart.', update: 'Cart quantity updated.'};
    const completed = completedByAction[action.kind] || `Added to ${target}.`;
    if (action.confirmed) {
      block.append(element('p', '', completed));
      return block;
    }
    const description = element('p', '', descriptionByAction[action.kind] ||
      `Add ${action.quantity > 1 ? `${action.quantity} × ` : ''}${action.product} to your ${target}?`);
    const confirm = button(confirmationByAction[action.kind] || `Confirm ${target}`, async () => {
      confirm.disabled = true;
      try {
        const result = await data(`${apiRoot}actions/${action.id}/confirm/`, 'POST', {confirm: true});
        const badge = document.getElementById('bbCartBadge');
        if (badge) badge.textContent = result.cart_count;
        document.querySelectorAll('.bb-nav a .bb-badge').forEach((label) => {
          if (label.closest('a').pathname === urls.wishlist) label.textContent = result.wishlist_count;
        });
        action.confirmed = true;
        block.replaceChildren(element('p', '', completed), link(`Open ${target}`, result.url));
      } catch (error) { inform(error.message); }
      finally { confirm.disabled = false; }
    });
    block.append(description, confirm, button('Cancel', () => { action.dismissed = true; block.remove(); }));
    return block;
  }

  async function offerAction(messageId, productId, kind, trigger) {
    trigger.disabled = true;
    inform();
    try {
      const {action} = await data(messagePath(messageId, 'actions'), 'POST', {kind, product: productId});
      const parent = messages.querySelector(`[data-message="${messageId}"] .ca-pending-actions`);
      const item = state.entries.find((entry) => entry.id === messageId);
      if (parent && item) {
        item.actions.push(action);
        const block = actionView(action);
        parent.append(block);
        block.querySelector('button')?.focus();
      }
    } catch (error) { inform(error.message); }
    finally { trigger.disabled = false; }
  }

  function messageView(entry, latestId) {
    const article = element('article', `ca-message ca-${entry.role === 'user' ? 'user' : 'assistant'}`);
    article.dataset.message = entry.id;
    const bubble = element('div', 'ca-bubble', entry.text || (entry.photo ? 'Product photo attached' : ''));
    if (entry.role === 'assistant' && entry.mode === 'gemini' && entry.html) {
      bubble.classList.add('ca-markdown');
      bubble.innerHTML = entry.html;
    }
    if (entry.text && entry.photo) bubble.append(element('div', '', 'Product photo attached'));
    article.append(bubble);
    const meta = element('div', 'ca-message-meta');
    const stamp = element('time', '', timeFormat.format(new Date(entry.created_at)));
    stamp.dateTime = entry.created_at;
    stamp.title = new Date(entry.created_at).toLocaleString();
    meta.append(stamp);
    if (entry.role === 'assistant') {
      if (entry.mode === 'fallback') meta.append(element('span', 'ca-fallback', 'Gemini unavailable · Cartify database help'));
      const actions = element('div', 'ca-message-actions');
      actions.append(iconButton('Copy response', 'fa-copy', async () => {
        try { await navigator.clipboard.writeText(entry.text); inform('Response copied.'); }
        catch { inform('Clipboard unavailable. Select the response text to copy it.'); }
      }));
      if ('speechSynthesis' in window) actions.append(iconButton('Read reply aloud', 'fa-volume-high', () => {
        window.speechSynthesis.cancel();
        const reply = new SpeechSynthesisUtterance(entry.text);
        reply.lang = /[\u0900-\u097f]/.test(entry.text) ? 'hi-IN' : speechLanguage();
        window.speechSynthesis.speak(reply);
      }));
      for (const [liked, label, icon] of [[true, 'Helpful', 'fa-thumbs-up'], [false, 'Unhelpful', 'fa-thumbs-down']]) {
        const control = iconButton(label, icon, async () => {
          try {
            entry.feedback = (await data(messagePath(entry.id, 'feedback'), 'POST', {liked})).liked;
            actions.querySelectorAll('[data-feedback]').forEach((item) => {
              item.setAttribute('aria-pressed', String(item.dataset.feedback === String(liked)));
            });
          } catch (error) { inform(error.message); }
        });
        control.dataset.feedback = String(liked);
        control.setAttribute('aria-pressed', String(entry.feedback === liked));
        actions.append(control);
      }
      if (entry.regenerable && entry.id === latestId) {
        actions.append(iconButton('Regenerate response', 'fa-rotate-right', () => send(entry.id)));
      }
      meta.append(actions);
    }
    article.append(meta);
    if (entry.panel?.kind) article.append(detailView(entry.panel));
    if (entry.cards?.length) {
      const cards = element('div', 'ca-cards');
      entry.cards.forEach((product) => cards.append(cardView(product, entry.id)));
      article.append(cards);
    }
    const pending = element('div', 'ca-pending-actions');
    entry.actions?.filter((action) => !action.dismissed).forEach((action) => pending.append(actionView(action)));
    article.append(pending);
    return article;
  }

  function render() {
    welcome.hidden = state.entries.length > 0;
    const latest = state.entries.at(-1)?.role === 'assistant' ? currentEntries().at(-1)?.id : null;
    messages.replaceChildren(...state.entries.map((entry) => messageView(entry, latest)));
    find('.ca-earlier').hidden = !state.beforeMessage;
  }

  async function readEvents(response, onEvent) {
    function consume(lines) { for (const line of lines) if (line.trim()) onEvent(JSON.parse(line)); }
    if (!response.body?.getReader) { consume((await response.text()).split('\n')); return; }
    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let pending = '';
    try {
      for (;;) {
        const {done, value} = await reader.read();
        pending += decoder.decode(value, {stream: !done});
        const lines = pending.split('\n');
        pending = lines.pop();
        consume(lines);
        if (done) { consume([pending]); break; }
      }
    } finally { await reader.cancel().catch(() => {}); }
  }

  function clearPhoto() {
    if (state.preview) URL.revokeObjectURL(state.preview);
    state.preview = '';
    upload.value = '';
    find('.ca-photo').hidden = true;
    find('.ca-photo img').removeAttribute('src');
  }

  async function send(replacement = null) {
    if (state.busy) return;
    const text = textarea.value.trim();
    const photo = upload.files[0];
    if (!replacement && !photo && !text) return textarea.focus();
    state.busy = true;
    inform();
    find('.ca-send').disabled = true;
    typing.hidden = false;
    scrollEnd();
    let complete = false;
    let draft;
    try {
      if (!state.chat) state.chat = (await data(urls.chats, 'POST', {})).chat.id;
      let payload = {text, product: urls.product};
      if (replacement) payload = {message: replacement, product: urls.product};
      else if (photo) {
        payload = new FormData();
        payload.append('text', text);
        payload.append('product', urls.product);
        payload.append('image', photo);
      }
      const response = await request(chatPath(replacement ? 'regenerate/' : 'messages/'), 'POST', payload);
      await readEvents(response, (packet) => {
        if (packet.event === 'error') throw new Error(packet.error);
        if (packet.event === 'start' && !replacement) {
          textarea.value = '';
          clearPhoto();
          state.entries.push(packet.user);
          render();
        }
        if (packet.event === 'delta') {
          typing.hidden = true;
          if (!draft) {
            draft = element('div', 'ca-message ca-assistant');
            draft.setAttribute('aria-hidden', 'true');
            draft.append(element('div', 'ca-bubble'));
            messages.append(draft);
          }
          draft.firstChild.textContent += packet.text;
        }
        if (packet.event === 'done') {
          if (replacement) state.entries = state.entries.map((entry) => entry.id === replacement ? packet.message : entry);
          else state.entries.push(packet.message);
          render();
          complete = true;
        }
        scrollEnd();
      });
      if (!complete) throw new Error('The connection ended before the answer arrived. You can send your question again.');
    } catch (error) {
      draft?.remove();
      if (!replacement && !textarea.value) textarea.value = text;
      inform(error.message);
    } finally {
      state.busy = false;
      typing.hidden = true;
      find('.ca-send').disabled = false;
    }
  }

  async function loadChat(id, before = null) {
    if (state.busy) return inform('Wait for the current reply before switching chats.');
    const previousHeight = scroller.scrollHeight;
    const previousTop = scroller.scrollTop;
    const result = await data(`${urls.chats}${id}/${before ? `?before=${before}` : ''}`);
    state.chat = id;
    state.entries = before ? [...result.messages, ...state.entries] : result.messages;
    state.beforeMessage = result.before;
    render();
    if (before) scroller.scrollTop = previousTop + scroller.scrollHeight - previousHeight;
    else { toggleHistory(false); scrollEnd(); }
  }

  function renderHistory() {
    const list = find('.ca-history-list');
    list.replaceChildren();
    if (!state.chats.length) list.append(element('li', '', 'No conversations yet.'));
    for (const chat of state.chats) {
      const row = element('li');
      const open = button(chat.title, () => loadChat(chat.id).catch((error) => inform(error.message)));
      open.setAttribute('aria-current', String(chat.id === state.chat));
      const remove = iconButton('Delete conversation', 'fa-trash', async () => {
        if (state.busy || !window.confirm(`Delete this conversation?\n${chat.title}`)) return;
        try {
          await data(`${urls.chats}${chat.id}/`, 'DELETE');
          state.chats = state.chats.filter((item) => item.id !== chat.id);
          if (state.chat === chat.id) newChat(false);
          renderHistory();
        } catch (error) { inform(error.message); }
      });
      row.append(open, remove);
      list.append(row);
    }
    find('.ca-more-chats').hidden = !state.beforeChat;
  }

  async function listChats(more = false) {
    const query = more && state.beforeChat ? `?before=${encodeURIComponent(state.beforeChat)}` : '';
    const result = await data(urls.chats + query);
    state.beforeChat = result.before;
    state.chats = more ? [...state.chats, ...result.chats] : result.chats;
    renderHistory();
    return state.chats;
  }

  function toggleHistory(open) {
    history.hidden = !open;
    historyButton.setAttribute('aria-expanded', String(open));
    if (open) listChats().catch((error) => inform(error.message));
  }

  function newChat(closeHistory = true) {
    if (state.busy) return inform('Wait for the current reply before starting a new chat.');
    state.chat = null;
    state.entries = [];
    state.beforeMessage = null;
    textarea.value = '';
    clearPhoto();
    inform();
    if (closeHistory) toggleHistory(false);
    render();
    textarea.focus();
  }

  function showPanel() {
    panel.hidden = false;
    panel.classList.remove('ca-closing');
    launch.setAttribute('aria-expanded', 'true');
    textarea.focus({preventScroll: true});
    if (!state.chat && !state.initialized) {
      state.initialized = true;
      listChats().then((chats) => {
        if (chats.length && !state.chat && !state.busy && !textarea.value) return loadChat(chats[0].id);
        return undefined;
      }).catch((error) => inform(error.message));
    }
  }

  function hidePanel() {
    launch.setAttribute('aria-expanded', 'false');
    panel.classList.add('ca-closing');
    window.setTimeout(() => {
      if (panel.classList.contains('ca-closing')) panel.hidden = true;
    }, 175);
    launch.focus({preventScroll: true});
  }

  function speechLanguage() {
    const language = document.documentElement.lang.split('-')[0] || 'en';
    return ['en', 'hi', 'ta', 'te', 'kn', 'ml', 'bn', 'mr', 'gu', 'pa', 'or', 'ur'].includes(language)
      ? `${language}-IN` : document.documentElement.lang || navigator.language;
  }

  const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
  const voice = find('[data-control="voice"]');
  if (Speech) {
    voice.hidden = false;
    voice.addEventListener('click', () => {
      if (voice.getAttribute('aria-pressed') === 'true') return;
      const recognition = new Speech();
      recognition.lang = speechLanguage();
      recognition.onstart = () => voice.setAttribute('aria-pressed', 'true');
      recognition.onend = () => voice.setAttribute('aria-pressed', 'false');
      recognition.onerror = () => inform('Voice input is unavailable. Check your microphone permissions or type your question.');
      recognition.onresult = (event) => {
        textarea.value = `${textarea.value} ${event.results[0][0].transcript}`.trim().slice(0, 1200);
        textarea.focus();
      };
      try { recognition.start(); } catch { inform('Voice input could not start.'); }
    });
  }

  launch.addEventListener('click', () => launch.getAttribute('aria-expanded') === 'true' ? hidePanel() : showPanel());
  find('[data-control="close"]').addEventListener('click', hidePanel);
  find('[data-control="new"]').addEventListener('click', () => newChat());
  historyButton.addEventListener('click', () => toggleHistory(history.hidden));
  find('.ca-more-chats').addEventListener('click', () => listChats(true).catch((error) => inform(error.message)));
  find('.ca-earlier').addEventListener('click', () => loadChat(state.chat, state.beforeMessage).catch((error) => inform(error.message)));
  find('[data-control="fullscreen"]').addEventListener('click', (event) => {
    const expanded = panel.classList.toggle('ca-full');
    const control = event.currentTarget;
    control.setAttribute('aria-pressed', String(expanded));
    control.setAttribute('aria-label', expanded ? 'Exit full screen' : 'Full screen');
    control.querySelector('i').className = `fa-solid ${expanded ? 'fa-compress' : 'fa-expand'}`;
    scrollEnd();
  });
  find('[data-control="photo"]').addEventListener('click', () => upload.click());
  find('[data-control="remove-photo"]').addEventListener('click', clearPhoto);
  upload.addEventListener('change', () => {
    if (state.preview) URL.revokeObjectURL(state.preview);
    const file = upload.files[0];
    if (!file || file.size > 4 * 1024 * 1024 || !['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
      clearPhoto();
      if (file) inform('Choose a JPEG, PNG, or WebP photo up to 4 MB.');
      return;
    }
    state.preview = URL.createObjectURL(file);
    find('.ca-photo img').src = state.preview;
    find('.ca-photo span').textContent = file.name;
    find('.ca-photo').hidden = false;
  });
  widget.querySelectorAll('[data-suggest]').forEach((item) => item.addEventListener('click', () => {
    if (state.busy) return;
    textarea.value = item.dataset.suggest;
    send();
  }));
  form.addEventListener('submit', (event) => { event.preventDefault(); send(); });
  textarea.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) { event.preventDefault(); send(); }
  });
  panel.addEventListener('keydown', (event) => { if (event.key === 'Escape') hidePanel(); });
})();
