(() => {
  const expiry = document.querySelector('[data-upi-expiry]');
  const feedback = document.querySelector('[data-upi-feedback]');
  if (!expiry) return;
  const deadline = Date.parse(expiry.dateTime);
  const instructions = document.querySelector('[data-upi-instructions]');
  const restart = document.querySelector('[data-upi-restart]');
  let clock;
  function tick() {
    const remaining = Math.max(0, Math.ceil((deadline - Date.now()) / 1000));
    if (!remaining) {
      expiry.textContent = 'expired — submit your reference if already paid';
      instructions.hidden = true;
      if (restart) restart.textContent = 'Retry from cart';
      clearInterval(clock);
      return;
    }
    expiry.textContent = Math.floor(remaining / 60) + ':' + String(remaining % 60).padStart(2,'0');
  }
  clock = setInterval(tick, 1000);
  tick();
  document.querySelector('[data-upi-app]')?.addEventListener('click', () => {
    feedback.textContent = 'If your UPI app did not open, use the QR. Return here to submit the bank reference.';
  });
  document.querySelector('[data-upi-copy]')?.addEventListener('click', async (event) => {
    const vpa = event.currentTarget.dataset.upiCopy;
    try {
      await navigator.clipboard.writeText(vpa);
      feedback.textContent = 'UPI ID copied.';
    } catch (_) {
      feedback.textContent = 'Copy this UPI ID: ' + vpa;
    }
  });
})();

// Verification happens in the staff dashboard. Keep the receipt in sync without
// resubmitting the evidence form or interrupting an edit.
(() => {
  const notice = document.querySelector('[data-review-url]');
  if (!notice) return;
  const label = notice.querySelector('span');
  const form = document.querySelector('.upi-form');
  let changed = false;
  form?.addEventListener('input', () => { changed = true; });
  async function poll() {
    if (!document.hidden) {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), 8000);
      try {
        const response = await fetch(notice.dataset.reviewUrl, {
          cache: 'no-store', signal: controller.signal, redirect: 'error'
        });
        if (!response.ok) throw Error();
        const state = await response.json();
        if (state.reviewing === false) {
          label.textContent = 'Your payment status has changed.';
          if (!changed) location.replace(notice.querySelector('a').href);
          return;
        }
        label.textContent = 'Checking for payment updates automatically.';
      } catch {
        label.textContent = 'Could not check payment status. Retrying shortly.';
      } finally {
        clearTimeout(timeout);
      }
    }
    setTimeout(poll, 15000);
  }
  setTimeout(poll, 15000);
})();
