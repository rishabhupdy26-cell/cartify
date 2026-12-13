(() => {
  'use strict';

  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

  // === PAGE LOADER ===
  const loader = $('#bb-page-loader');
  const hideLoader = () => {
    if (!loader) return;
    loader.style.opacity = '0';
    loader.style.visibility = 'hidden';
    window.setTimeout(() => {
      if (loader && loader.parentNode) loader.parentNode.removeChild(loader);
    }, 500);
  };
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', hideLoader);
  } else {
    hideLoader();
  }
  window.addEventListener('load', hideLoader);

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
          <button class="bb-toast-close" onclick="this.parentElement.parentElement.remove()"><i class="fa-solid fa-xmark"></i></button>
        </div>
        <div class="bb-toast-body">${msgText}</div>
      `;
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
        <button class="bb-toast-close" onclick="this.parentElement.parentElement.remove()"><i class="fa-solid fa-xmark"></i></button>
      </div>
      <div class="bb-toast-body">${message}</div>
    `;
    host.appendChild(toast);
    window.setTimeout(() => {
      toast.style.transition = 'opacity .35s ease, transform .35s ease';
      toast.style.opacity = '0';
      toast.style.transform = 'translateY(-10px)';
      window.setTimeout(() => toast.remove(), 380);
    }, duration);
  };

  // === QUICK VIEW MODAL ===
  const modal = $('.bb-modal');
  if (modal) {
    const closeBtn = modal.querySelector('.bb-modal-close');
    const hide = () => { modal.style.display = 'none'; document.body.style.overflow = ''; };
    if (closeBtn) closeBtn.addEventListener('click', hide);
    modal.addEventListener('click', (e) => { if (e.target === modal) hide(); });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && modal.style.display !== 'none') hide();
    });
  }

  // === CART BOUNCE ON ADD ===
  document.addEventListener('click', (e) => {
    const btn = e.target.closest('form[action^="/cart/add/"] button[type="submit"]');
    if (!btn) return;
    const cartIcons = document.querySelectorAll('a[href="/cart/"] i.fa-bag-shopping');
    cartIcons.forEach(icon => {
      const parent = icon.closest('a');
      if (parent) {
        parent.classList.remove('bb-cart-bounce');
        void parent.offsetWidth;
        parent.classList.add('bb-cart-bounce');
        window.setTimeout(() => parent.classList.remove('bb-cart-bounce'), 500);
      }
    });
  });

  // === ADD TO CART FEEDBACK (visual only - doesn't block form submission) ===
  document.addEventListener('click', function(e) {
    const addBtn = e.target.closest('form[action^="/cart/add/"] button[type="submit"]');
    if (!addBtn || !addBtn.form) return;
    if (!addBtn.form.querySelector('[name="csrfmiddlewaretoken"]')) return;
    const originalText = addBtn.innerHTML;
    addBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i>';
    // Do NOT disable the button - that would prevent form submission
    // The form will navigate/redirect naturally, so the spinner is just instant feedback
    window.setTimeout(() => {
      addBtn.innerHTML = originalText;
    }, 3000);
  });

  // === WISHLIST TOGGLE UI ===
  document.addEventListener('click', function(e) {
    const toggleBtn = e.target.closest('[data-wishlist-toggle]');
    if (!toggleBtn) return;
    toggleBtn.classList.toggle('active');
  });

  // === PRODUCT QUICK VIEW DATA-ATTRIB ===
  document.addEventListener('click', function(e) {
    const qvBtn = e.target.closest('[data-quick-view]');
    if (!qvBtn) return;
    const productId = qvBtn.getAttribute('data-quick-view');
    const name = qvBtn.getAttribute('data-name') || 'Product';
    const price = qvBtn.getAttribute('data-price') || '';
    const img = qvBtn.getAttribute('data-img') || '';
    
    const qvModal = document.querySelector('#bb-scan-modal');
    if (!qvModal) return;
    
    const titleEl = qvModal.querySelector('.bb-modal-title');
    const bodyEl = qvModal.querySelector('.bb-modal-body');
    if (titleEl) titleEl.innerHTML = `<i class="fa-solid fa-eye"></i> Quick View - ${name}`;
    if (bodyEl) {
      bodyEl.innerHTML = `
        <div class="glass-card" style="padding:24px;text-align:center;">
          ${img ? `<img src="${img}" alt="${name}" style="width:100%;max-height:300px;object-fit:contain;border-radius:12px;margin-bottom:16px;">` : ''}
          <h3 style="font-weight:700;margin-bottom:8px;">${name}</h3>
          <p style="font-size:1.5rem;font-weight:700;color:var(--accent);margin-bottom:16px;">₹${price}</p>
          <a href="/product/${qvBtn.getAttribute('data-slug')}/" class="btn btn-primary">View Details</a>
        </div>
      `;
    }
    
    qvModal.style.display = 'flex';
    document.body.style.overflow = 'hidden';
  });

  // === SKELETON LOADING ===
  $$('[data-skeleton]').forEach(container => {
    const count = parseInt(container.getAttribute('data-skeleton')) || 4;
    for (let i = 0; i < count; i++) {
      const skeleton = document.createElement('div');
      skeleton.className = 'skeleton-card';
      skeleton.innerHTML = `
        <div class="skeleton-img bb-skeleton"></div>
        <div class="skeleton-body">
          <div class="skeleton-line bb-skeleton"></div>
          <div class="skeleton-line bb-skeleton" style="width:75%;"></div>
          <div class="skeleton-line bb-skeleton" style="width:40%;"></div>
        </div>
      `;
      container.appendChild(skeleton);
    }
    window.setTimeout(() => {
      container.querySelectorAll('.skeleton-card').forEach(s => s.remove());
    }, 800);
  });

  console.log('✨ Cartify - Premium UI Active');
})();
