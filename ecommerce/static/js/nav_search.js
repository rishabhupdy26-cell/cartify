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
      delay = 4000;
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

// A single catalogue search works on every storefront page.
(() => {
  const input = document.querySelector('#navSearchInput');
  const list = document.querySelector('#suggestionsBox');
  const status = document.querySelector('#search-status');
  if (!input || !list) return;
  let timer, request;
  let selected = -1;
  function close() {
    clearTimeout(timer);
    request?.abort();
    list.hidden = true;
    list.replaceChildren();
    selected = -1;
    input.removeAttribute('aria-activedescendant');
    input.setAttribute('aria-expanded', 'false');
    status.textContent = '';
  }
  function choose(index) {
    const options = [...list.children];
    selected = (index + options.length) % options.length;
    options.forEach((item, i) => item.setAttribute('aria-selected', String(i === selected)));
    input.setAttribute('aria-activedescendant', options[selected].id);
    options[selected].scrollIntoView({block: 'nearest'});
  }
  input.addEventListener('input', () => {
    close();
    const q = input.value.trim();
    if (q.length < 2) return;
    timer = setTimeout(async () => {
      request = new AbortController();
      const signal = request.signal;
      status.textContent = 'Looking for products…';
      try {
        const url = new URL('/products/', location.origin);
        url.search = new URLSearchParams({suggest: '1', q});
        const response = await fetch(url, {signal, headers: {'X-Requested-With': 'XMLHttpRequest'}});
        if (!response.ok) throw Error();
        const {results} = await response.json();
        if (signal.aborted) return;
        results.forEach(({slug, name}, i) => {
          const link = document.createElement('a');
          link.href = list.dataset.resultBase + encodeURIComponent(slug) + '/';
          link.textContent = name;
          link.id = 'suggestion-' + i;
          link.tabIndex = -1;
          link.setAttribute('role', 'option');
          link.setAttribute('aria-selected', 'false');
          list.append(link);
        });
        list.hidden = !results.length;
        input.setAttribute('aria-expanded', String(!list.hidden));
        status.textContent = results.length ? results.length + ' suggestions. Use up and down arrows.' : 'No suggestions. Press Enter to search.';
      } catch {
        if (!signal.aborted) status.textContent = 'Suggestions unavailable. Press Enter to search.';
      }
    }, 220);
  });
  input.addEventListener('keydown', event => {
    if (event.isComposing) return;
    if (event.key === 'Escape') {
      if (!list.hidden) event.preventDefault();
      close();
    }
    if (list.hidden) return;
    if (['ArrowDown', 'ArrowUp'].includes(event.key)) {
      event.preventDefault();
      choose(event.key === 'ArrowDown' ? selected + 1 : selected < 0 ? -1 : selected - 1);
    } else if (event.key === 'Enter' && selected >= 0) {
      event.preventDefault();
      list.children[selected].click();
    }
  });
  list.addEventListener('mousedown', event => event.preventDefault());
  input.form.addEventListener('focusout', e => {
    if (!input.form.contains(e.relatedTarget)) close();
  });
  document.addEventListener('click', e => { if (!input.form.contains(e.target)) close(); });
  window.addEventListener('pagehide', close);
})();
