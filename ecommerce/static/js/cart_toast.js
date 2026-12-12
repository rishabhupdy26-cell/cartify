/**
 * Cartify — Add-to-Cart toast notification
 *
 * Intercepts all "Add to Cart" form submissions, sends them via fetch(),
 * and shows an animated toast with the product thumbnail, name, View Cart
 * and Continue Shopping actions.  Updates the navbar cart badge live.
 *
 * Falls back to normal form submission if JS is disabled or the fetch fails.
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

  /* ---- debounce: ignore rapid duplicate clicks ---- */
  var lastFired = 0;
  var DEBOUNCE_MS = 800;

  /* ---- CSRF helper ---- */
  function getCSRF() {
    var el = document.querySelector('[name=csrfmiddlewaretoken]');
    if (el) return el.value;
    var m = document.cookie.match(/csrftoken=([^;]+)/);
    return m ? m[1] : '';
  }

  /* ---- show toast ---- */
  function showToast(data) {
    var w = getWrap();

    /* build image or placeholder */
    var imgHtml;
    if (data.image) {
      imgHtml = '<img class="ec-toast-img" src="' + data.image + '" alt="">';
    } else {
      imgHtml = '<div class="ec-toast-img-placeholder"><i class="fa-solid fa-box-open"></i></div>';
    }

    var toast = document.createElement('div');
    toast.className = 'ec-toast';
    toast.style.position = 'relative';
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
        '<a href="#" data-dismiss="toast">Continue Shopping</a>' +
      '</div>';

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
      autoTimer = setTimeout(dismiss, 2000);
      var bar = toast.querySelector('.ec-toast-bar');
      if (bar) bar.style.animationPlayState = 'running';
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

  /* ---- intercept all Add to Cart forms ---- */
  document.addEventListener('submit', function (e) {
    var form = e.target;
    if (!form || !form.action || form.action.indexOf('/cart/add/') === -1) return;

    /* debounce rapid clicks */
    var now = Date.now();
    if (now - lastFired < DEBOUNCE_MS) { e.preventDefault(); return; }
    lastFired = now;

    e.preventDefault();

    /* collect form data */
    var fd = new FormData(form);

    fetch(form.action, {
      method: 'POST',
      headers: {
        'X-Requested-With': 'XMLHttpRequest',
        'X-CSRFToken': fd.get('csrfmiddlewaretoken') || getCSRF()
      },
      body: fd
    })
    .then(function (r) { return r.json(); })
    .then(function (data) {
      if (data.ok) {
        showToast(data);
        updateBadge(data.cart_count);
      } else if (data && data.error) {
        /* server-side validation (stock / sale limits) — show the reason */
        if (window.showToast) window.showToast(data.error, 'error');
        else alert(data.error);
      } else {
        /* unexpected response — fallback to normal submit */
        form.submit();
      }
    })
    .catch(function () {
      /* network error — fallback to normal submit */
      form.submit();
    });
  });
})();
