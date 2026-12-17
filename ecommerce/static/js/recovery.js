(() => {
  const root = document.querySelector('.recovery');
  if (!root) return;
  const find = selector => root.querySelector(selector);
  const expiry = find('[data-expiry]');
  const resend = find('[data-resend]');
  const code = find('#reset-code');
  const started = Date.now();
  const remaining = seconds => Math.max(0, Math.ceil(Number(seconds) - (Date.now() - started) / 1000));

  function tick() {
    if (!resend) return;
    if (!resend.dataset.sending) {
      const wait = remaining(resend.dataset.resend);
      resend.disabled = wait > 0;
      resend.textContent = wait ? 'Resend in ' + wait + 's' : 'Resend code';
    }
    if (!expiry) return;
    const left = remaining(expiry.dataset.expiry);
    expiry.textContent = Math.floor(left / 60) + ':' + String(left % 60).padStart(2, '0');
    if (!left) {
      code.disabled = true;
      code.form.querySelector('button[type=submit]').disabled = true;
      find('#code-hint').textContent = 'This code has expired. Request a new code below.';
    }
  }
  if (resend) {
    tick();
    setInterval(tick, 1000);
  }
  code?.addEventListener('paste', event => {
    const digits = event.clipboardData.getData('text').replace(/[\s-]/g, '');
    if (/^\d{6}$/.test(digits)) {
      event.preventDefault();
      code.value = digits;
    }
  });

  root.querySelectorAll('.rc-toggle').forEach(button => {
    button.hidden = false;
    button.addEventListener('click', () => {
      const input = document.getElementById(button.getAttribute('aria-controls'));
      const show = input.type === 'password';
      input.type = show ? 'text' : 'password';
      button.setAttribute('aria-pressed', String(show));
      button.textContent = show ? 'Hide' : 'Show';
    });
  });

  const first = find('#id_new_password1');
  const confirmation = find('#id_new_password2');
  if (first && confirmation) {
    const meter = find('.rc-meter');
    const strength = find('[data-strength]');
    const help = strength.textContent;
    const match = find('[data-match]');
    function feedback() {
      const value = first.value;
      const length = Array.from(value).length;
      const score = length < 8 || /^\d+$/.test(value) || new Set(value).size < 5 ? 1 :
        length >= 14 && new Set(value).size >= 8 ? 3 : 2;
      meter.hidden = !length;
      meter.firstElementChild.style.width = (100 * score / 3) + '%';
      meter.firstElementChild.style.background = ['', 'var(--rose)', '#e0961a', 'var(--good)'][score];
      strength.textContent = !length ? help : [
        '', 'Weak · Try a longer mix of words, letters or symbols.',
        'Fair · A longer passphrase is harder to guess.',
        'Good length · Use a password unique to Cartify.',
      ][score];
      const same = confirmation.value === value;
      match.textContent = !confirmation.value ? '' : same ? 'Passwords match.' : 'Passwords do not match yet.';
      match.style.color = same ? 'var(--good)' : 'var(--rose)';
    }
    first.addEventListener('input', feedback);
    confirmation.addEventListener('input', feedback);
  }

  root.addEventListener('submit', event => {
    const button = event.target.querySelector('[data-busy]');
    if (!button || event.defaultPrevented) return;
    button.dataset.sending = button.textContent;
    button.disabled = true;
    button.textContent = button.dataset.busy;
  });
  window.addEventListener('pageshow', () => {
    root.querySelectorAll('[data-sending]').forEach(button => {
      button.textContent = button.dataset.sending;
      delete button.dataset.sending;
      button.disabled = false;
    });
    tick();
  });
})();
