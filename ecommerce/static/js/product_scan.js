(() => {
  const $ = (sel, root = document) => root.querySelector(sel);

  // If you haven't placed the UI markup yet, exit quietly.
  const btn = $('#bb-scan-products-btn');
  const modal = $('#bb-scan-modal');
  const closeBtn = $('#bb-scan-modal-close');
  const video = $('#bb-scan-video');
  const canvas = $('#bb-scan-canvas');
  const status = $('#bb-scan-status');

  if (!btn || !modal || !video || !canvas || !status) return;

  let stream = null;
  let scanning = false;

  const setStatus = (txt, kind = 'info') => {
    status.textContent = txt;
    status.dataset.kind = kind;
  };

  const stopStream = async () => {
    try {
      if (stream) {
        stream.getTracks().forEach(t => t.stop());
      }
    } catch (_) {}
    stream = null;
    scanning = false;
  };

  const startStream = async () => {
    if (scanning) return;
    scanning = true;

    setStatus('Requesting camera permissions…', 'info');

    try {
      stream = await navigator.mediaDevices.getUserMedia({
        video: { facingMode: 'environment' },
        audio: false
      });
      video.srcObject = stream;
      await video.play();
      setStatus('Camera ready. Point at a product barcode.', 'success');
    } catch (e) {
      scanning = false;
      setStatus('Camera access denied or unavailable.', 'error');
    }
  };

  const takeSnapshot = () => {
    const ctx = canvas.getContext('2d');
    const w = video.videoWidth || 640;
    const h = video.videoHeight || 480;
    canvas.width = w;
    canvas.height = h;
    ctx.drawImage(video, 0, 0, w, h);

    setStatus('Frame captured. Processing...', 'info');
  };

  const showModal = () => {
    modal.style.display = 'flex';
    modal.classList.add('show');
    document.body.style.overflow = 'hidden';
    startStream();
  };

  const hideModal = () => {
    modal.style.display = 'none';
    modal.classList.remove('show');
    document.body.style.overflow = '';
    stopStream();
  };

  btn.addEventListener('click', (e) => {
    e.preventDefault();
    showModal();
  });

  closeBtn && closeBtn.addEventListener('click', hideModal);
  modal.addEventListener('click', (e) => {
    if (e.target === modal) hideModal();
  });

  // Optional capture button (if you add it to markup later)
  const snapBtn = $('#bb-scan-snapshot-btn');
  snapBtn && snapBtn.addEventListener('click', (e) => {
    e.preventDefault();
    takeSnapshot();
  });

})();

