/**
 * Cartify — Add-to-Cart toast notification
 *
 * Intercepts all "Add to Cart" form submissions, sends them via fetch(),
 * and shows an animated toast with the product thumbnail, name, View Cart
 * and Continue Shopping actions.  Updates the navbar cart badge live.
 *
 * Native form submission works without JavaScript. Never replay an uncertain POST.
 */
(function () {
  'use strict';

  /* ---- container (created once, reused) ---- */
  var wrap;
  function getWrap() {
    if (!wrap) {
      wrap = document.createElement('div');
      wrap.className = 'ec-toast-wrap';
      document.body.appendChild(wrap);
    }
    return wrap;
  }

  // Django stores the basket in one session. Serialize changes to avoid lost updates.
  let tail = Promise.resolve();
  let pending = 0;
  let refreshCart = false;
  let nextAction = null;
  function enqueue(task) {
    pending++;
    const result = tail.then(task).finally(() => {
      pending--;
      if (pending) return;
      const action = nextAction;
      nextAction = null;
      if (action) action();
      else if (refreshCart) location.reload();
      refreshCart = false;
    });
    tail = result.catch(() => {});
    return result;
  }
  window.cartifyEnqueue = enqueue;

  /* ---- show toast ---- */
  function showToast(data, buyUrl) {
    var w = getWrap();

    /* build image or placeholder */
    var imgHtml;
    if (data.image) {
      const image = new Image();
      image.className = 'ec-toast-img';
      image.alt = '';
      image.src = data.image;
      imgHtml = image.outerHTML;
    } else {
      imgHtml = '<div class="ec-toast-img-placeholder"><i class="fa-solid fa-box-open"></i></div>';
    }

    var toast = document.createElement('div');
    toast.className = 'ec-toast';
    toast.style.position = 'relative';
    toast.setAttribute('role', 'status');
    toast.innerHTML =
      '<div class="ec-toast-bar"></div>' +
      '<button class="ec-toast-close" aria-label="Close">&times;</button>' +
      '<div class="ec-toast-body">' +
        imgHtml +
        '<div class="ec-toast-info">' +
          '<div class="ec-toast-title">' +
            '<i class="fa-solid fa-circle-check"></i> Added to cart' +
          '</div>' +
          '<div class="ec-toast-name">' + escHtml(data.name) + '</div>' +
        '</div>' +
      '</div>' +
      '<div class="ec-toast-actions">' +
        '<a href="/cart/">View Cart</a>' +
        '<a data-buy>Buy Now</a>' +
        '<a href="#" data-dismiss="toast">Continue Shopping</a>' +
      '</div>';
    toast.querySelector('[data-buy]').href = buyUrl;

    /* close handlers */
    function dismiss() {
      toast.classList.add('ec-hide');
      setTimeout(function () { toast.remove(); }, 320);
    }
    toast.querySelector('.ec-toast-close').addEventListener('click', dismiss);
    toast.querySelector('[data-dismiss="toast"]').addEventListener('click', function (e) {
      e.preventDefault();
      dismiss();
    });

    /* auto-hide after 4s */
    var autoTimer = setTimeout(dismiss, 4000);
    /* pause timer on hover */
    toast.addEventListener('mouseenter', function () {
      clearTimeout(autoTimer);
      var bar = toast.querySelector('.ec-toast-bar');
      if (bar) bar.style.animationPlayState = 'paused';
    });
    toast.addEventListener('mouseleave', function () {
      if (!toast.matches(":focus-within")) autoTimer = setTimeout(dismiss, 2000);
      var bar = toast.querySelector('.ec-toast-bar');
      if (bar) bar.style.animationPlayState = 'running';
    });

    toast.addEventListener('focusin', () => clearTimeout(autoTimer));
    toast.addEventListener('focusout', e => {
      if (!toast.contains(e.relatedTarget)) autoTimer = setTimeout(dismiss, 4000);
    });
    /* limit to 3 visible toasts */
    while (w.children.length >= 3) {
      w.firstChild.remove();
    }
    w.appendChild(toast);
  }

  /* ---- update navbar badge ---- */
  function updateBadge(count) {
    var badge = document.getElementById('bbCartBadge');
    if (!badge) return;
    badge.textContent = count;
    badge.closest('a')?.setAttribute('aria-label', 'Cart (' + count + ')');
    badge.classList.remove('ec-badge-bump');
    /* force reflow to restart animation */
    void badge.offsetWidth;
    badge.classList.add('ec-badge-bump');
  }

  /* ---- html-escape helper ---- */
  function escHtml(s) {
    var d = document.createElement('div');
    d.textContent = s;
    return d.innerHTML;
  }

  function notify(message) {
    if (window.showToast) window.showToast(message, 'error');
    else window.alert(message);
  }

  // Do not leave the page while a cart change is still being saved.
  document.addEventListener('click', event => {
    const link = event.target.closest('a[href]');
    if (!pending || !link || event.defaultPrevented || event.ctrlKey || event.metaKey) return;
    if (link.origin !== location.origin || !/^\/(cart\/|orders\/checkout\/)/.test(link.pathname)) return;
    event.preventDefault();
    const url = link.href;
    nextAction = () => location.assign(url);
  });

  document.addEventListener('submit', event => {
    const form = event.target;
    if (event.defaultPrevented || !(form instanceof HTMLFormElement)) return;
    const button = event.submitter || form.querySelector('button[type="submit"]');
    const url = new URL(button?.getAttribute('formaction') || form.action, location.href);
    if (url.origin !== location.origin || !url.pathname.startsWith('/cart/')) return;
    const add = url.pathname.match(/^\/cart\/add\/(\d+)\/$/);
    if (!add) {
      if (pending && event.submitter) {
        event.preventDefault();
        nextAction = () => form.requestSubmit(button);
      }
      return;
    }
    event.preventDefault();
    if (form.dataset.busy === 'true') return;
    const body = new FormData(form);
    const original = button?.innerHTML;
    form.dataset.busy = 'true';
    if (button) {
      button.disabled = true;
      button.setAttribute('aria-busy', 'true');
      button.textContent = 'Adding…';
    }
    enqueue(async () => {
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 15000);
      try {
        const response = await fetch(url, {
          method: 'POST', body, signal: controller.signal, credentials: 'same-origin',
          headers: {'X-Requested-With': 'XMLHttpRequest'}
        });
        if (response.status === 403) return notify('Please refresh the page and try again.');
        if (response.status === 404) return notify('This product is no longer available.');
        const data = await response.json();
        if (!response.ok || !data.ok) {
          return notify(data.error || 'Could not confirm the update. Check your cart before retrying.');
        }
        updateBadge(data.cart_count);
        const buy = new URL('/cart/buy-now/' + add[1] + '/', location.origin);
        buy.searchParams.set('qty', data.quantity);
        if (body.get('flash_sale')) buy.searchParams.set('flash_sale', body.get('flash_sale'));
        showToast(data, buy.href);
        if (document.querySelector('[data-cart-page]')) refreshCart = true;
      } catch {
        notify('Could not confirm the update. Check your cart before retrying.');
      } finally {
        clearTimeout(timer);
        delete form.dataset.busy;
        if (button) {
          button.disabled = false;
          button.removeAttribute('aria-busy');
          button.innerHTML = original;
        }
      }
    });
  });
})();
