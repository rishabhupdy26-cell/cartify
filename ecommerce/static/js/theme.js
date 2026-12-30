(() => {
  'use strict';

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  // === NAVBAR SHRINK ON SCROLL ===
  const nav = $('.bb-nav');
  if (nav) {
    const onScroll = () => {
      nav.classList.toggle('bb-nav--shrink', window.scrollY > 10);
    };
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
  }

  const shopToggle = $('#bbShopToggle');
  const shopLinks = $('#bbShopLinks');
  const languageToggle = $('#bbLangToggle');
  const languageDropdown = $('#bbLangDropdown');
  if (nav && shopToggle && shopLinks && languageToggle && languageDropdown) {
    function setShopMenu(open) {
      shopLinks.classList.toggle('is-open', open);
      shopToggle.setAttribute('aria-expanded', String(open));
    }
    function setLanguages(open) {
      languageDropdown.classList.toggle('show', open);
      languageToggle.classList.toggle('active', open);
      languageToggle.setAttribute('aria-expanded', String(open));
    }
    shopToggle.addEventListener('click', () => setShopMenu(!shopLinks.classList.contains('is-open')));
    languageToggle.addEventListener('click', () => setLanguages(!languageDropdown.classList.contains('show')));
    window.matchMedia('(max-width: 900px)').addEventListener('change', () => setShopMenu(false));
    document.addEventListener('click', (event) => {
      if (!shopLinks.contains(event.target) && !shopToggle.contains(event.target)) setShopMenu(false);
      if (!languageDropdown.contains(event.target) && !languageToggle.contains(event.target)) setLanguages(false);
    });
    document.addEventListener('focusin', e => {
      if (!shopLinks.contains(e.target) && e.target !== shopToggle) setShopMenu(false);
      if (!languageDropdown.contains(e.target) && e.target !== languageToggle) setLanguages(false);
    });
    nav.addEventListener('keydown', (event) => {
      if (event.key !== 'Escape') return;
      if (languageDropdown.classList.contains('show')) {
        setLanguages(false);
        languageToggle.focus();
      } else if (shopLinks.classList.contains('is-open')) {
        setShopMenu(false);
        shopToggle.focus();
      }
    });
  }

  // === DARK MODE TOGGLE ===
  const toggle = $('#bb-theme-toggle');
  const root = document.documentElement;
  const applyTheme = (t) => {
    toggle?.setAttribute('aria-pressed', String(t === 'dark'));
    if (t === 'dark') {
      root.setAttribute('data-theme', 'dark');
      if (toggle) toggle.innerHTML = '<i class="fa-solid fa-sun"></i>';
    } else {
      root.removeAttribute('data-theme');
      if (toggle) toggle.innerHTML = '<i class="fa-solid fa-moon"></i>';
    }
    try { localStorage.setItem('bb-theme', t); } catch (_) {}
  };
  try {
    const stored = localStorage.getItem('bb-theme');
    if (stored) applyTheme(stored);
    else {
      const prefersDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
      if (prefersDark) applyTheme('dark');
    }
  } catch (_) {}

  if (toggle) {
    toggle.addEventListener('click', () => {
      const isDark = root.getAttribute('data-theme') === 'dark';
      applyTheme(isDark ? 'light' : 'dark');
    });
  }

  // === SCROLL REVEAL ===
  const revealEls = $$('.bb-reveal');
  if ('IntersectionObserver' in window) {
    const obs = new IntersectionObserver((entries) => {
      entries.forEach(e => {
        if (e.isIntersecting) {
          e.target.classList.add('bb-revealed');
          obs.unobserve(e.target);
        }
      });
    }, { threshold: 0.12 });
    revealEls.forEach(el => obs.observe(el));
  } else {
    revealEls.forEach(el => el.classList.add('bb-revealed'));
  }

  // === TOAST NOTIFICATIONS ===
  const messages = $$('.messages .msg');
  const toastHost = $('#bb-toasts') || (() => {
    const host = document.createElement('div');
    host.id = 'bb-toasts';
    document.body.appendChild(host);
    return host;
  })();

  const toastClassByTag = (tag) => {
    const t = (tag || '').toLowerCase();
    if (t.includes('success')) return 'bb-toast-success';
    if (t.includes('error') || t.includes('danger')) return 'bb-toast-error';
    if (t.includes('warning')) return 'bb-toast-warning';
    return 'bb-toast-info';
  };

  const toastIconByTag = (tag) => {
    const t = (tag || '').toLowerCase();
    if (t.includes('success')) return 'fa-circle-check';
    if (t.includes('error') || t.includes('danger')) return 'fa-triangle-exclamation';
    if (t.includes('warning')) return 'fa-circle-exclamation';
    return 'fa-circle-info';
  };

  const toastTitleByTag = (tag) => {
    const t = (tag || '').toLowerCase();
    if (t.includes('success')) return 'Success';
    if (t.includes('error') || t.includes('danger')) return 'Error';
    if (t.includes('warning')) return 'Warning';
    return 'Info';
  };

  if (messages.length) {
    messages.forEach(node => {
      const msgText = (node.textContent || '').trim();
      if (!msgText) return;
      const cls = node.className || '';
      const tag = cls.includes('msg-success') ? 'success' :
                  cls.includes('msg-error') ? 'error' :
                  cls.includes('msg-warning') ? 'warning' : 'info';

      const toast = document.createElement('div');
      toast.className = `bb-toast ${toastClassByTag(tag)}`;
      toast.innerHTML = `
        <div class="bb-toast-title">
          <i class="fa-solid ${toastIconByTag(tag)}"></i>
          <span>${toastTitleByTag(tag)}</span>
          <button class="bb-toast-close" aria-label="Dismiss" onclick="this.parentElement.parentElement.remove()"><i class="fa-solid fa-xmark"></i></button>
        </div>
        <div class="bb-toast-body"></div>
      `;
      toast.querySelector('.bb-toast-body').textContent = msgText;
      toastHost.appendChild(toast);

      window.setTimeout(() => {
        toast.style.transition = 'opacity .35s ease, transform .35s ease';
        toast.style.opacity = '0';
        toast.style.transform = 'translateY(-10px)';
        window.setTimeout(() => toast.remove(), 380);
      }, 4000);
    });

    const wrapper = $('.messages');
    if (wrapper) wrapper.style.display = 'none';
  }

  // === SHOW TOAST HELPER ===
  window.showToast = function(message, type = 'info', duration = 4000) {
    const host = toastHost;
    const toast = document.createElement('div');
    toast.className = `bb-toast bb-toast-${type}`;
    toast.innerHTML = `
      <div class="bb-toast-title">
        <i class="fa-solid ${toastIconByTag(type)}"></i>
        <span>${toastTitleByTag(type)}</span>
        <button class="bb-toast-close" aria-label="Dismiss" onclick="this.parentElement.parentElement.remove()"><i class="fa-solid fa-xmark"></i></button>
      </div>
      <div class="bb-toast-body"></div>
    `;
    toast.querySelector('.bb-toast-body').textContent = message;
    host.appendChild(toast);
    window.setTimeout(() => {
      toast.style.transition = 'opacity .35s ease, transform .35s ease';
      toast.style.opacity = '0';
      toast.style.transform = 'translateY(-10px)';
      window.setTimeout(() => toast.remove(), 380);
    }, duration);
  };

  for (const dialog of $$('dialog.shop-dialog')) {
    dialog.addEventListener('click', event => {
      if (event.target !== dialog) return;
      const box = dialog.getBoundingClientRect();
      if (event.clientX < box.left || event.clientX > box.right ||
          event.clientY < box.top || event.clientY > box.bottom) dialog.close();
    });
  }
  const mainImage = $('#mainProductImage');
  if (mainImage) {
    const viewer = $('#photo-viewer');
    mainImage.closest('button').addEventListener('click', () => {
      $('img', viewer).src = mainImage.src;
      viewer.showModal();
    });
    for (const thumb of $$('[data-gallery]')) {
      thumb.addEventListener('click', () => {
        mainImage.src = $('img', thumb).src;
        $$('[data-gallery]').forEach(item => item.setAttribute('aria-pressed', String(item === thumb)));
      });
    }
  }

  // === PRODUCT QUICK VIEW DATA-ATTRIB ===
  document.addEventListener('click', function(e) {
    const qvBtn = e.target.closest('[data-quick-view]');
    if (!qvBtn) return;
    const productId = qvBtn.getAttribute('data-quick-view');
    const name = qvBtn.getAttribute('data-name') || 'Product';
    const price = qvBtn.getAttribute('data-price') || '';
    const img = qvBtn.getAttribute('data-img') || '';
    
    const qvModal = document.querySelector('#quick-view');
    if (!qvModal) return;
    
    const bodyEl = qvModal.querySelector('.bb-modal-body');
    if (bodyEl) {
      const panel = document.createElement('div');
      panel.className = 'quick-product';
      if (img) {
        const photo = new Image();
        photo.src = img;
        photo.alt = name;
        panel.append(photo);
      }
      const heading = document.createElement('h3');
      heading.textContent = name;
      const amount = document.createElement('strong');
      amount.textContent = '₹' + price;
      const details = document.createElement('a');
      details.href = '/product/' + encodeURIComponent(qvBtn.dataset.slug) + '/';
      details.textContent = 'View Details';
      panel.append(heading, amount);
      const addForm = qvBtn.closest('.product-card')?.querySelector('form[action^="/cart/add/"]');
      if (addForm && productId) {
        const buy = addForm.cloneNode(true);
        buy.action = '/cart/buy-now/' + encodeURIComponent(productId) + '/';
        const button = buy.querySelector('button');
        button.textContent = 'Buy Now';
        button.disabled = false;
        button.removeAttribute('aria-busy');
        panel.append(buy);
      }
      panel.append(details);
      bodyEl.replaceChildren(panel);
    }

    qvModal.showModal();
  });
})();
