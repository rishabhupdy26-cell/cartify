/* ============================================================
   PROMOTIONS JS
   Product Comparison bar, Flash Sale/Offer countdowns, Spin Wheel,
   Daily Coupons. Uses Fetch API + CSRF token from cookie.
   ============================================================ */

function bbGetCookie(name) {
  let value = null;
  if (document.cookie && document.cookie !== '') {
    document.cookie.split(';').forEach(cookie => {
      cookie = cookie.trim();
      if (cookie.substring(0, name.length + 1) === name + '=') {
        value = decodeURIComponent(cookie.substring(name.length + 1));
      }
    });
  }
  return value;
}
const BB_CSRF = bbGetCookie('csrftoken');

function displayRupees(value) {
  // Keep the server's decimal string intact when a coupon refreshes totals.
  const [whole, fraction] = String(value).split('.');
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, ',');
  return '₹' + grouped + (fraction ? '.' + fraction : '');
}

function bbToast(msg, type) {
  if (window.showToast) { window.showToast(msg, type || 'success'); return; }
  console.log(msg);
}

// Session selection is authoritative, including after a reload or a failed request.
(function comparison() {
  const bar = document.getElementById('bbCompareBar');
  if (!bar) return;
  const count = document.getElementById('bbCompareCount');
  const items = document.getElementById('bbCompareItems');
  const navCount = document.querySelector('.compare-total');
  const initial = JSON.parse(document.getElementById('compare-selection').textContent);
  let ids = new Set(Array.isArray(initial) ? initial.map(String) : []);

  function render() {
    count.textContent = ids.size;
    if (navCount) navCount.textContent = ids.size ? '(' + ids.size + ')' : '';
    bar.classList.toggle('show', Boolean(ids.size));
    items.replaceChildren();
    const shown = new Set();
    document.querySelectorAll('[data-compare-toggle]').forEach(button => {
      const id = button.dataset.compareToggle;
      const active = ids.has(id);
      if (!button.classList.contains('bb-compare-remove-btn')) {
        button.classList.toggle('active', active);
        button.setAttribute('aria-pressed', String(active));
        const label = button.querySelector('span');
        if (label) {
          button.dataset.label ||= label.textContent;
          label.textContent = active ? 'Selected' : button.dataset.label;
        }
      }
      if (!active || shown.has(id)) return;
      shown.add(id);
      const chip = document.createElement('button');
      chip.className = 'bb-compare-chip';
      chip.dataset.removeId = id;
      chip.textContent = button.dataset.compareName + ' ×';
      chip.setAttribute('aria-label', 'Remove ' + button.dataset.compareName + ' from comparison');
      items.append(chip);
    });
  }
  render();
  document.addEventListener('click', event => {
    const button = event.target.closest('[data-compare-toggle],[data-remove-id],#bbClearCompareBtn');
    if (!button) return;
    event.preventDefault();
    if (button.disabled) return;
    button.disabled = true;
    const update = async () => {
      const id = button.dataset.removeId || button.dataset.compareToggle;
      const clear = button.id === 'bbClearCompareBtn';
      const removing = ids.has(id) || button.dataset.removeId || button.classList.contains('bb-compare-remove-btn');
      const route = clear ? 'clear/' : (removing ? 'remove/' : 'add/') + encodeURIComponent(id) + '/';
      try {
        const response = await fetch('/promo/compare/' + route, {
          method: 'POST', headers: {'X-CSRFToken': BB_CSRF}, signal: AbortSignal.timeout(12000)
        });
        const data = await response.json();
        if (!response.ok || !data.success) return bbToast(data.error || 'Comparison could not be updated.', 'error');
        ids = new Set((data.ids || []).map(String));
        if (document.querySelector('.bb-compare-table')) return location.reload();
        render();
        bbToast(removing ? 'Removed from comparison.' : 'Added to Compare. Open Compare to see your selection.', 'info');
      } catch {
        bbToast('Check your comparison before trying again.', 'error');
      } finally {
        button.disabled = false;
      }
    };
    if (window.cartifyEnqueue) window.cartifyEnqueue(update);
    else update();
  });
})();

/* ============================================================
   FLASH SALE / OFFER COUNTDOWN TIMERS
   Elements need: data-countdown="<ISO end datetime>"
   ============================================================ */
(function initCountdowns() {
  function pad(n) { return String(n).padStart(2, '0'); }

  if (!document.querySelector('[data-countdown]')) return;
  function tick() {
    document.querySelectorAll('[data-countdown]').forEach(el => {
      const end = new Date(el.getAttribute('data-countdown')).getTime();
      const now = Date.now();
      let diff = Math.max(0, end - now);

      const days = Math.floor(diff / 86400000);
      diff -= days * 86400000;
      const hours = Math.floor(diff / 3600000);
      diff -= hours * 3600000;
      const mins = Math.floor(diff / 60000);
      diff -= mins * 60000;
      const secs = Math.floor(diff / 1000);

      const dEl = el.querySelector('[data-cd-days]');
      const hEl = el.querySelector('[data-cd-hours]');
      const mEl = el.querySelector('[data-cd-mins]');
      const sEl = el.querySelector('[data-cd-secs]');
      if (dEl) dEl.textContent = pad(days);
      if (hEl) hEl.textContent = pad(hours);
      if (mEl) mEl.textContent = pad(mins);
      if (sEl) sEl.textContent = pad(secs);

      if (end - now <= 0) {
        el.classList.add('bb-expired');
        const expiredLabel = el.querySelector('[data-cd-expired-label]');
        if (expiredLabel) expiredLabel.style.display = 'inline';
      }
    });
  }
  tick();
  setInterval(tick, 1000);
})();

/* ============================================================
   SPIN THE WHEEL
   ============================================================ */
function bbFireConfetti() {
  const colors = ['#ff2d55', '#007aff', '#00c853', '#ff9500', '#8b5cf6', '#ec4899'];
  for (let i = 0; i < 80; i++) {
    const piece = document.createElement('div');
    piece.className = 'bb-confetti-piece';
    piece.style.left = Math.random() * 100 + 'vw';
    piece.style.background = colors[Math.floor(Math.random() * colors.length)];
    piece.style.width = piece.style.height = (6 + Math.random() * 8) + 'px';
    piece.style.borderRadius = Math.random() > 0.5 ? '50%' : '2px';
    piece.style.animationDuration = (2.5 + Math.random() * 2) + 's';
    piece.style.animationDelay = (Math.random() * 0.4) + 's';
    document.body.appendChild(piece);
    setTimeout(() => piece.remove(), 5000);
  }
}

/* ============================================================
   DAILY LUCKY COUPON CLAIM
   ============================================================ */
document.addEventListener('click', function (e) {
  const claimBtn = e.target.closest('#bbClaimCouponBtn');
  if (!claimBtn) return;
  e.preventDefault();
  claimBtn.disabled = true;

  fetch('/promo/daily-coupon/claim/', {
    method: 'POST', headers: { 'X-CSRFToken': BB_CSRF }
  }).then(r => r.json().then(data => ({ ok: r.ok, data }))).then(({ ok, data }) => {
    if (!ok) {
      bbToast(data.error || 'Could not claim coupon', 'error');
      claimBtn.disabled = false;
      return;
    }
    bbToast(`🎁 Coupon claimed: ${data.code} (${data.discount_percent}% OFF)`, 'success');
    bbFireConfetti();
    setTimeout(() => location.reload(), 1200);
  }).catch(() => { bbToast('Network error', 'error'); claimBtn.disabled = false; });
});

(function initCheckoutCoupon() {
  const section = document.getElementById('checkoutCoupons');
  const input = document.getElementById('checkoutCouponCode');
  if (!section || !input) return;

  const message = document.getElementById('checkoutCouponMessage');
  const removeForm = document.getElementById('checkoutRemoveCoupon');
  const discountRow = document.getElementById('checkoutDiscountRow');
  const submit = document.getElementById('place-order');

  function showMessage(text, failed) {
    message.className = 'alert mt-2 mb-0 ' + (failed ? 'alert-danger' : 'alert-success');
    message.textContent = text;
  }

  function updateSummary(data) {
    const totals = {
      checkoutSubtotal: data.subtotal,
      checkoutDelivery: data.delivery_charge,
      checkoutTaxes: data.tax_amount,
      checkoutTotal: data.total_after_discount,
      checkoutButtonTotal: data.total_after_discount,
    };
    for (const [id, amount] of Object.entries(totals)) {
      document.getElementById(id).textContent = displayRupees(amount);
    }
    document.getElementById('checkoutQuote').value = data.quote;
    document.getElementById('checkoutDiscount').textContent = '-' + displayRupees(data.discount);
    document.getElementById('checkoutAppliedCode').textContent = data.code;
    input.value = data.code;
    discountRow.hidden = !data.has_coupon;
    removeForm.hidden = !data.has_coupon;
  }

  section.addEventListener('submit', async function (event) {
    event.preventDefault();
    const form = event.target;
    const buttons = section.querySelectorAll('button');
    if (submit.disabled) return;
    submit.disabled = true;
    buttons.forEach(button => { button.disabled = true; });
    try {
      const response = await fetch(form.action, {
        method: 'POST', body: new FormData(form),
        headers: { 'X-Requested-With': 'XMLHttpRequest' },
      });
      if (response.redirected) {
        window.location.assign(response.url);
        return;
      }
      const data = await response.json();
      if (response.ok) updateSummary(data);
      showMessage(response.ok ? data.message : data.error, !response.ok);
    } catch {
      showMessage('Could not update the coupon. Please try again.', true);
    } finally {
      submit.disabled = false;
      buttons.forEach(button => { button.disabled = false; });
    }
  });
})();

/* ============================================================
   CART PAGE - COUPON APPLY/REMOVE
   ============================================================ */
(function initCartCoupon() {
  const applyBtn = document.getElementById('bbApplyCouponBtn');
  const input = document.getElementById('bbCouponInput');
  const msgEl = document.getElementById('bbCouponMessage');
  const appliedSection = document.getElementById('bbAppliedCoupon');
  const appliedCode = document.getElementById('bbAppliedCouponCode');
  const removeBtn = document.getElementById('bbRemoveCouponBtn');
  const discountRow = document.getElementById('bbDiscountRow');
  const discountEl = document.getElementById('bbCartDiscount');
  const totalEl = document.getElementById('bbCartTotal');
  const subtotalEl = document.getElementById('bbCartSubtotal');

  if (!applyBtn || !input) return;

  function showMsg(msg, type) {
    msgEl.style.display = 'block';
    msgEl.className = 'alert alert-' + (type || 'success') + ' py-1 px-2 mb-0';
    msgEl.style.fontSize = '.82rem';
    msgEl.textContent = msg;
  }

  function updateUI(data) {
    input.style.display = data.has_coupon ? 'none' : '';
    input.value = data.code;
    applyBtn.style.display = data.has_coupon ? 'none' : '';
    appliedSection.style.display = data.has_coupon ? 'block' : 'none';
    appliedCode.textContent = data.code;
    discountRow.style.display = data.has_coupon ? 'flex' : 'none';
    discountEl.textContent = '-' + displayRupees(data.discount);
    totalEl.textContent = displayRupees(data.total_after_discount);
    subtotalEl.textContent = displayRupees(data.subtotal);
  }

  let couponChanged = false;
  fetch('/promo/coupons/applied/')
    .then(response => response.ok ? response.json() : null)
    .then(data => {
      if (!data || couponChanged) return;
      if (data.has_coupon) updateUI(data);
      if (data.error) showMsg(data.error, 'danger');
    }).catch(() => {});

  async function changeCoupon(url, button, form) {
    couponChanged = true;
    button.disabled = true;
    try {
      const response = await fetch(url, {
        method: 'POST', headers: { 'X-CSRFToken': BB_CSRF }, body: form,
      });
      if (response.redirected) {
        window.location.assign(response.url);
        return;
      }
      const data = await response.json();
      if (response.ok) updateUI(data);
      showMsg(response.ok ? data.message : data.error, response.ok ? 'success' : 'danger');
    } catch {
      showMsg('Could not update the coupon. Please try again.', 'danger');
    } finally {
      button.disabled = false;
    }
  }

  applyBtn.addEventListener('click', function () {
    const code = input.value.trim();
    if (!code) {
      showMsg('Please enter a coupon code.', 'warning');
      return;
    }
    const form = new FormData();
    form.append('code', code);
    changeCoupon('/promo/coupons/apply-code/', applyBtn, form);
  });

  removeBtn.addEventListener('click', function () {
    changeCoupon('/promo/coupons/remove-code/', removeBtn);
  });

  // Enter key support
  input.addEventListener('keydown', function (e) {
    if (e.key === 'Enter') {
      e.preventDefault();
      applyBtn.click();
    }
  });
})();

/* ============================================================
   COPY COUPON CODE TO CLIPBOARD
   ============================================================ */
document.addEventListener('click', function (e) {
  const copyBtn = e.target.closest('[data-copy-coupon]');
  if (!copyBtn) return;
  const code = copyBtn.getAttribute('data-copy-coupon');
  navigator.clipboard.writeText(code).then(() => {
    bbToast(`Copied "${code}" to clipboard!`, 'success');
  }).catch(() => {
    bbToast('Could not copy', 'error');
  });
});

/* ============================================================
   COUNTDOWN TIMERS FOR EXPIRY
   ============================================================ */
(function initExpiryCountdowns() {
  function pad(n) { return String(n).padStart(2, '0'); }
  function tick() {
    document.querySelectorAll('[data-expiry-countdown]').forEach(el => {
      const expiry = new Date(el.getAttribute('data-expiry-countdown')).getTime();
      const now = Date.now();
      let diff = Math.max(0, expiry - now);

      const days = Math.floor(diff / 86400000);
      diff -= days * 86400000;
      const hours = Math.floor(diff / 3600000);
      diff -= hours * 3600000;
      const mins = Math.floor(diff / 60000);
      diff -= mins * 60000;
      const secs = Math.floor(diff / 1000);

      const dEl = el.querySelector('[data-cd-days]');
      const hEl = el.querySelector('[data-cd-hours]');
      const mEl = el.querySelector('[data-cd-mins]');
      const sEl = el.querySelector('[data-cd-secs]');

      if (dEl) dEl.textContent = pad(days);
      if (hEl) hEl.textContent = pad(hours);
      if (mEl) mEl.textContent = pad(mins);
      if (sEl) sEl.textContent = pad(secs);

      if (diff <= 0) {
        el.innerHTML = '<span class="badge badge-danger">Expired</span>';
      }
    });
  }
  tick();
  setInterval(tick, 1000);
})();
