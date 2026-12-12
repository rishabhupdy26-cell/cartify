/**
 * Cartify Premium Homepage — Carousel & Interactions
 */
(function() {
  'use strict';

  document.addEventListener('DOMContentLoaded', function() {

    /* ── Hero Carousel ── */
    var track = document.getElementById('ecHeroTrack');
    var dots  = document.querySelectorAll('.ec-hero-dot');
    var prev  = document.getElementById('ecHeroPrev');
    var next  = document.getElementById('ecHeroNext');
    if (!track) return;

    var slides = track.children;
    var total  = slides.length;
    var current = 0;
    var autoTimer;
    var autoCycle = 0;

    function goTo(idx) {
      if (idx < 0) idx = total - 1;
      if (idx >= total) idx = 0;
      if (idx !== current) {
        track.style.transform = 'translateX(-' + (idx * 100) + '%)';
      }
      current = idx;
      dots.forEach(function(d, i) {
        d.classList.toggle('active', i === current);
      });
    }

    function startAuto() {
      stopAuto();
      if (total < 2) return;

      var cycle = autoCycle;
      var transition = track.getAnimations().find(function(animation) {
        return animation.transitionProperty === 'transform';
      });

      function countDown() {
        if (cycle !== autoCycle) return;
        autoTimer = setTimeout(function() {
          goTo(current + 1);
          startAuto();
        }, 15000);
      }

      if (transition) transition.finished.then(countDown, countDown);
      else countDown();
    }
    function stopAuto() {
      clearTimeout(autoTimer);
      autoCycle += 1;
    }

    if (prev) prev.addEventListener('click', function() { goTo(current - 1); startAuto(); });
    if (next) next.addEventListener('click', function() { goTo(current + 1); startAuto(); });
    dots.forEach(function(dot, i) {
      dot.addEventListener('click', function() { goTo(i); startAuto(); });
    });

    // Touch swipe
    var startX = 0;
    var hero = track.parentElement;
    if (hero) {
      hero.addEventListener('touchstart', function(e) { startX = e.touches[0].clientX; stopAuto(); }, {passive:true});
      hero.addEventListener('touchend', function(e) {
        var diff = startX - e.changedTouches[0].clientX;
        if (Math.abs(diff) > 50) { goTo(diff > 0 ? current + 1 : current - 1); }
        startAuto();
      }, {passive:true});
      hero.addEventListener('touchcancel', startAuto, {passive:true});
    }

    goTo(0);
    startAuto();

    /* ── Flash Sale Countdown ── */
    document.querySelectorAll('[data-countdown]').forEach(function(el) {
      var endTime = new Date(el.getAttribute('data-countdown')).getTime();
      function update() {
        var now = Date.now();
        var diff = endTime - now;
        if (diff <= 0) {
          el.innerHTML = '<span class="ec-countdown-unit">0</span>';
          return;
        }
        var h = Math.floor(diff / 3600000);
        var m = Math.floor((diff % 3600000) / 60000);
        var s = Math.floor((diff % 60000) / 1000);
        el.innerHTML =
          '<span class="ec-countdown-unit">' + String(h).padStart(2,'0') + '</span>' +
          '<span class="ec-countdown-sep">:</span>' +
          '<span class="ec-countdown-unit">' + String(m).padStart(2,'0') + '</span>' +
          '<span class="ec-countdown-sep">:</span>' +
          '<span class="ec-countdown-unit">' + String(s).padStart(2,'0') + '</span>';
      }
      update();
      setInterval(update, 1000);
    });

  });
})();
