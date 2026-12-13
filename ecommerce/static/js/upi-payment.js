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
