// Camera access stays on device. Search only after the shopper submits the code.
(() => {
  const button = document.getElementById('bb-scan-products-btn');
  const modal = document.getElementById('bb-scan-modal');
  if (!button || !modal) return;
  const video = modal.querySelector('video');
  const status = modal.querySelector('[role=status]');
  const query = modal.querySelector('#scan-query');
  let version = 0;
  let timer;
  function stop() {
    version++;
    clearTimeout(timer);
    video.srcObject?.getTracks().forEach(track => track.stop());
    video.srcObject = null;
    video.hidden = true;
  }
  modal.addEventListener('close', stop);
  window.addEventListener('pagehide', stop);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden && modal.open) modal.close();
  });
  button.addEventListener('click', async () => {
    modal.showModal();
    query.value = '';
    if (!window.BarcodeDetector || !navigator.mediaDevices?.getUserMedia) {
      status.textContent = 'Camera scanning is unavailable in this browser. Enter the code or name below.';
      query.focus();
      return;
    }
    const session = ++version;
    const failed = () => {
      if (version !== session) return;
      stop();
      status.textContent = 'Could not scan. Enter the code or product name below.';
    };
    status.textContent = 'Allow camera access to read a product barcode.';
    try {
      const detector = new BarcodeDetector();
      const stream = await navigator.mediaDevices.getUserMedia({video: {facingMode: 'environment'}});
      if (session !== version || !modal.open) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      video.srcObject = stream;
      video.hidden = false;
      await video.play();
      if (session !== version) return;
      status.textContent = 'Hold the barcode in view or enter it below.';
      async function detect() {
        const codes = await detector.detect(video);
        if (session !== version) return;
        const code = codes.find(c => /^[a-z0-9._-]{1,120}$/i.test(c.rawValue));
        if (!code) {
          timer = setTimeout(() => detect().catch(failed), 350);
          return;
        }
        stop();
        query.value = code.rawValue;
        status.textContent = 'Check the code, then select Search.';
        query.focus();
      }
      await detect();
    } catch { failed(); }
  });
  query.addEventListener('input', () => {
    stop();
    status.textContent = 'Search the Cartify catalogue.';
  });
})();
