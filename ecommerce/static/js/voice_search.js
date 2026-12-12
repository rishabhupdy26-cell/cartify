/**
 * Cartify Voice Search
 * Uses the browser Web Speech API (SpeechRecognition).
 * Injects mic buttons, manages the listening overlay, parses smart
 * voice filters (price, brand, category), and executes the existing
 * Cartify search via URL navigation.
 *
 * Zero external API dependencies.
 */
(function () {
  'use strict';

  /* ------------------------------------------------------------------ */
  /* 1. Feature-detect Web Speech API                                   */
  /* ------------------------------------------------------------------ */
  const SpeechRecognition =
    window.SpeechRecognition || window.webkitSpeechRecognition;
  const supported = !!SpeechRecognition;

  /* ------------------------------------------------------------------ */
  /* 2. Configurable recognition language                                */
  /* ------------------------------------------------------------------ */
  const LANG = 'en-IN'; // English (India) – also handles Hinglish

  /* ------------------------------------------------------------------ */
  /* 3. Helpers                                                         */
  /* ------------------------------------------------------------------ */
  function showToast(msg) {
    var t = document.createElement('div');
    t.className = 'vs-error-toast';
    t.innerHTML = '<i class="fa-solid fa-microphone-slash"></i> ' + msg;
    document.body.appendChild(t);
    setTimeout(function () { if (t.parentNode) t.remove(); }, 4800);
  }

  function buildMicBtn(forMobile) {
    var btn = document.createElement('button');
    btn.type = 'button';
    btn.className = forMobile ? 'vs-mobile-mic' : 'vs-mic-btn';
    btn.setAttribute('aria-label', 'Search products by voice');
    btn.setAttribute('aria-pressed', 'false');
    btn.title = 'Search by voice';
    btn.innerHTML = '<i class="fa-solid fa-microphone vs-mic-icon"></i>';
    if (!supported) btn.classList.add('unsupported');
    return btn;
  }

  /* ------------------------------------------------------------------ */
  /* 4. Inject mic buttons into the DOM                                 */
  /* ------------------------------------------------------------------ */
  function injectButtons() {
    // a) Navbar search bar
    var navSearch = document.querySelector('.nav-search');
    if (navSearch && !navSearch.querySelector('.vs-mic-btn')) {
      navSearch.appendChild(buildMicBtn(false));
    }

    // b) Product-list search bar
    var plSearch = document.querySelector('.search-bar');
    if (plSearch && !plSearch.querySelector('.vs-mic-btn')) {
      plSearch.style.position = 'relative';
      plSearch.appendChild(buildMicBtn(false));
    }

    // c) Mobile standalone mic (beside other nav-right icons)
    var navRight = document.querySelector('.bb-nav-right');
    if (navRight && !navRight.querySelector('.vs-mobile-mic')) {
      var mobileBtn = buildMicBtn(true);
      // Insert before first child (search div) so it appears naturally
      var firstIcon = navRight.querySelector('a');
      if (firstIcon) navRight.insertBefore(mobileBtn, firstIcon);
      else navRight.appendChild(mobileBtn);
    }
  }

  /* ------------------------------------------------------------------ */
  /* 5. Smart Voice Filter Parser                                       */
  /*    Extracts price, brand, category hints from natural speech.       */
  /*    All values are validated server-side; this is UX convenience.    */
  /* ------------------------------------------------------------------ */
  function parseVoiceQuery(raw) {
    var text = raw.trim();
    var params = { q: '' };

    // Normalise common speech-to-text artefacts
    text = text.replace(/rupees|₹|rs\.?|inr/gi, '');

    // ---- price: "under / below / less than / within X" ----
    var underMatch = text.match(
      /(?:under|below|less\s*than|within|upto|up\s*to|max(?:imum)?(?:\s*price)?)\s+(\d[\d,]*)/i
    );
    if (underMatch) {
      params.price_max = underMatch[1].replace(/,/g, '');
      text = text.replace(underMatch[0], '');
    }

    // ---- price: "above / over / more than / starting X" ----
    var overMatch = text.match(
      /(?:above|over|more\s*than|starting|min(?:imum)?(?:\s*price)?|from)\s+(\d[\d,]*)/i
    );
    if (overMatch) {
      params.price_min = overMatch[1].replace(/,/g, '');
      text = text.replace(overMatch[0], '');
    }

    // ---- price: "between X and Y" ----
    var betweenMatch = text.match(
      /between\s+(\d[\d,]*)\s*(?:and|to|-)\s*(\d[\d,]*)/i
    );
    if (betweenMatch) {
      params.price_min = betweenMatch[1].replace(/,/g, '');
      params.price_max = betweenMatch[2].replace(/,/g, '');
      text = text.replace(betweenMatch[0], '');
    }

    // ---- brand: "Nike / Samsung / Apple ..." ----
    var brandMatch = text.match(
      /\b(nike|adidas|puma|samsung|apple|sony|hp|dell|lenovo|boat|realme|xiaomi|oneplus|asus|lg|philips|jbl|bose)\b/i
    );
    if (brandMatch) {
      params.brand = brandMatch[1];
      text = text.replace(brandMatch[0], '');
    }

    // ---- strip filler words ----
    text = text.replace(
      /\b(show|find|search|get|give|display|i\s*want|me|for|the|some|please|can\s*you|products?|items?)\b/gi,
      ''
    );
    // Clean up whitespace
    text = text.replace(/\s{2,}/g, ' ').trim();

    params.q = text;
    return params;
  }

  /* ------------------------------------------------------------------ */
  /* 6. Build the search URL from parsed params                         */
  /* ------------------------------------------------------------------ */
  function buildSearchURL(params) {
    var parts = [];
    if (params.q)         parts.push('q=' + encodeURIComponent(params.q));
    if (params.price_min) parts.push('price_min=' + encodeURIComponent(params.price_min));
    if (params.price_max) parts.push('price_max=' + encodeURIComponent(params.price_max));
    if (params.brand)     parts.push('brand=' + encodeURIComponent(params.brand));
    return '/products/' + (parts.length ? '?' + parts.join('&') : '');
  }

  /* ------------------------------------------------------------------ */
  /* 7. Overlay (listening UI)                                          */
  /* ------------------------------------------------------------------ */
  var overlay = null;
  var statusEl = null;
  var hintEl = null;
  var transcriptEl = null;
  var bigMic = null;

  function createOverlay() {
    if (overlay) return;
    overlay = document.createElement('div');
    overlay.className = 'vs-overlay';
    overlay.innerHTML =
      '<div class="vs-overlay-card">' +
        '<button class="vs-overlay-close" aria-label="Cancel voice search" id="vsCloseBtn">' +
          '<i class="fa-solid fa-xmark"></i>' +
        '</button>' +
        '<div class="vs-big-mic" id="vsBigMic"><i class="fa-solid fa-microphone"></i></div>' +
        '<div class="vs-wave" id="vsWave">' +
          '<div class="vs-wave-bar"></div><div class="vs-wave-bar"></div>' +
          '<div class="vs-wave-bar"></div><div class="vs-wave-bar"></div>' +
          '<div class="vs-wave-bar"></div>' +
        '</div>' +
        '<div class="vs-status-text" id="vsStatus">Listening&hellip;</div>' +
        '<p class="vs-hint" id="vsHint">Speak now &mdash; say something like &ldquo;Show phones under 20000&rdquo;</p>' +
        '<div id="vsTranscript"></div>' +
      '</div>';
    document.body.appendChild(overlay);
    statusEl     = document.getElementById('vsStatus');
    hintEl       = document.getElementById('vsHint');
    transcriptEl = document.getElementById('vsTranscript');
    bigMic       = document.getElementById('vsBigMic');

    document.getElementById('vsCloseBtn').addEventListener('click', stopListening);
    overlay.addEventListener('click', function (e) {
      if (e.target === overlay) stopListening();
    });
  }

  function showOverlay() {
    createOverlay();
    overlay.style.display = 'flex';
    bigMic.classList.remove('processing');
    statusEl.innerHTML = '<i class="fa-solid fa-circle" style="color:var(--error);font-size:.5rem;vertical-align:middle;margin-right:6px;animation:vs-big-pulse 1s infinite;"></i>Listening&hellip;';
    hintEl.textContent = 'Speak now — say something like "Show phones under 20000"';
    transcriptEl.innerHTML = '';
    document.getElementById('vsWave').style.display = 'flex';
    document.body.style.overflow = 'hidden';
  }

  function hideOverlay() {
    if (overlay) {
      overlay.style.display = 'none';
      document.body.style.overflow = '';
    }
  }

  function setOverlayProcessing(text) {
    if (!statusEl) return;
    bigMic.classList.add('processing');
    statusEl.innerHTML = '<i class="fa-solid fa-spinner fa-spin" style="margin-right:6px;"></i>Processing&hellip;';
    hintEl.textContent = '';
    document.getElementById('vsWave').style.display = 'none';
    if (text) {
      transcriptEl.innerHTML =
        '<div class="vs-transcript-chip"><i class="fa-solid fa-microphone"></i>You said: &ldquo;' +
        escapeHTML(text) + '&rdquo;</div>';
    }
  }

  function escapeHTML(s) {
    var d = document.createElement('div');
    d.appendChild(document.createTextNode(s));
    return d.innerHTML;
  }

  /* ------------------------------------------------------------------ */
  /* 8. Speech Recognition Engine                                       */
  /* ------------------------------------------------------------------ */
  var recognition = null;
  var listening = false;

  function startListening() {
    if (!supported) {
      showToast('Voice Search is not supported in this browser.');
      return;
    }
    if (listening) return;

    recognition = new SpeechRecognition();
    recognition.lang = LANG;
    recognition.interimResults = true;
    recognition.maxAlternatives = 1;
    recognition.continuous = false;

    listening = true;
    setAllMicState(true);
    showOverlay();

    recognition.onresult = function (e) {
      var interim = '';
      var final_ = '';
      for (var i = e.resultIndex; i < e.results.length; i++) {
        var t = e.results[i][0].transcript;
        if (e.results[i].isFinal) final_ += t;
        else interim += t;
      }
      // Show live interim in the overlay
      if (interim && transcriptEl) {
        transcriptEl.innerHTML =
          '<div class="vs-transcript-chip" style="opacity:.7"><i class="fa-solid fa-microphone"></i>' +
          escapeHTML(interim) + '</div>';
      }
      if (final_) {
        onFinalResult(final_);
      }
    };

    recognition.onerror = function (e) {
      listening = false;
      setAllMicState(false);
      hideOverlay();
      if (e.error === 'not-allowed' || e.error === 'service-not-allowed') {
        showToast('Microphone permission is required for Voice Search. Please allow microphone access in your browser.');
      } else if (e.error === 'no-speech') {
        showToast("I couldn\u2019t hear anything. Please try again.");
      } else if (e.error === 'aborted') {
        // user cancelled — no toast
      } else {
        showToast("Sorry, I couldn\u2019t understand that. Please try again.");
      }
    };

    recognition.onend = function () {
      if (listening) {
        // Recognition ended without a final result (silence timeout)
        listening = false;
        setAllMicState(false);
        hideOverlay();
      }
    };

    try {
      recognition.start();
    } catch (err) {
      listening = false;
      setAllMicState(false);
      hideOverlay();
      showToast('Could not start voice recognition. Please try again.');
    }
  }

  function stopListening() {
    listening = false;
    setAllMicState(false);
    if (recognition) {
      try { recognition.abort(); } catch (_) {}
      recognition = null;
    }
    hideOverlay();
  }

  function onFinalResult(text) {
    listening = false;
    setAllMicState(false);
    setOverlayProcessing(text);

    // Fill all visible search inputs
    var navInput = document.getElementById('navSearchInput');
    var plInput  = document.getElementById('productSearchInput');
    if (navInput) navInput.value = text;
    if (plInput)  plInput.value = text;

    // Parse smart filters + navigate after a brief visual pause
    var params = parseVoiceQuery(text);
    var url = buildSearchURL(params);

    setTimeout(function () {
      hideOverlay();
      window.location.href = url;
    }, 600);
  }

  /* ------------------------------------------------------------------ */
  /* 9. Sync all mic button visual states                               */
  /* ------------------------------------------------------------------ */
  function setAllMicState(active) {
    var btns = document.querySelectorAll('.vs-mic-btn, .vs-mobile-mic');
    for (var i = 0; i < btns.length; i++) {
      btns[i].setAttribute('aria-pressed', active ? 'true' : 'false');
    }
  }

  /* ------------------------------------------------------------------ */
  /* 10. Boot                                                           */
  /* ------------------------------------------------------------------ */
  function init() {
    injectButtons();

    // Wire every mic button (current + future)
    document.addEventListener('click', function (e) {
      var btn = e.target.closest('.vs-mic-btn, .vs-mobile-mic');
      if (!btn) return;
      e.preventDefault();
      if (listening) stopListening();
      else startListening();
    });
  }

  // Run on DOMContentLoaded (works even with defer)
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
