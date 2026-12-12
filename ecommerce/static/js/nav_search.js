(() => {
  const input = document.getElementById('navSearchInput');
  if (!input) return;

  const motion = window.matchMedia('(prefers-reduced-motion: reduce)');
  const originalPlaceholder = input.placeholder;
  const segmenter = window.Intl?.Segmenter ? new Intl.Segmenter() : null;
  const characters = (text) => segmenter ? Array.from(segmenter.segment(text), (part) => part.segment) : Array.from(text);
  const prefix = characters(input.dataset.searchPrefix + ' ');
  let prompts;
  let nextPrompts;
  let timer;
  let index = 0;
  let length = 0;
  let deleting = false;

  function canAnimate() {
    return !motion.matches && !document.hidden && document.activeElement !== input && !input.value;
  }

  async function loadPrompts() {
    try {
      const response = await fetch(input.dataset.searchPrompts);
      if (!response.ok) return [];
      const {suggestions} = await response.json();
      return suggestions
        .filter((name) => typeof name === 'string' && name.trim())
        .map((name) => [...prefix, ...characters(name.trim()).slice(0, 40), '.', '.', '.']);
    } catch {
      return [];
    }
  }

  function refreshPrompts() {
    loadPrompts().then((items) => {
      if (items.length) nextPrompts = items;
    });
  }

  function tick() {
    if (!canAnimate()) {
      input.placeholder = originalPlaceholder;
      return;
    }
    const prompt = prompts[index];
    length += deleting ? -1 : 1;
    input.placeholder = prompt.slice(0, length).join('');

    let delay = deleting ? 30 : 52;
    if (!deleting && length === prompt.length) {
      deleting = true;
      delay = 1500;
    } else if (deleting && length === 0) {
      deleting = false;
      index = (index + 1) % prompts.length;
      if (index === 0) {
        prompts = nextPrompts || prompts;
        nextPrompts = undefined;
        refreshPrompts();
      }
      delay = 180;
    }
    timer = window.setTimeout(tick, delay);
  }

  function update() {
    window.clearTimeout(timer);
    input.placeholder = originalPlaceholder;
    if (!canAnimate()) return;

    if (prompts === undefined) {
      prompts = [];
      loadPrompts().then((items) => {
        prompts = items;
        update();
      });
      return;
    }
    if (!prompts.length) return;

    input.placeholder = '';
    length = 0;
    deleting = false;
    timer = window.setTimeout(tick, 180);
  }

  ['focus', 'blur', 'input'].forEach((event) => input.addEventListener(event, update));
  motion.addEventListener('change', update);
  document.addEventListener('visibilitychange', update);
  window.addEventListener('pageshow', update);
  update();
})();
