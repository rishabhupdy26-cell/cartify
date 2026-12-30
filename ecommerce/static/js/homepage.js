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
    const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
    const control = document.getElementById('hero-motion');
    let paused = motion.matches;
    function motionLabel() {
      if (!control) return;
      control.setAttribute('aria-label', paused ? 'Play slides' : 'Pause slides');
      control.firstChild.className = paused ? 'fa-solid fa-play' : 'fa-solid fa-pause';
    }
    control?.addEventListener('click', () => {
      paused = !paused;
      motionLabel();
      startAuto();
    });
    motion.addEventListener('change', () => {
      paused = motion.matches;
      motionLabel();
      startAuto();
    });
    track.addEventListener('focusin', stopAuto);
    track.addEventListener('focusout', () => queueMicrotask(startAuto));
    document.addEventListener('visibilitychange', startAuto);
    motionLabel();
    var autoTimer;
    var autoCycle = 0;

    function goTo(idx) {
      if (idx < 0) idx = total - 1;
      if (idx >= total) idx = 0;
      if (idx !== current) {
        track.style.transform = 'translateX(-' + (idx * 100) + '%)';
      }
      current = idx;
      Array.from(slides).forEach((slide, i) => { slide.inert = i !== current; });
      dots.forEach(function(d, i) {
        d.setAttribute('aria-current', String(i === current));
        d.classList.toggle('active', i === current);
      });
    }

    function startAuto() {
      stopAuto();
      if (total < 2 || paused || document.hidden || track.contains(document.activeElement)) return;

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

  });
})();
