(() => {
  const $ = selector => document.querySelector(selector);
  const photos = $('#photos');
  const wizard = $('#request-wizard');
  if (photos) {
    photos.addEventListener('change', () => {
      const preview = $('#preview');
      preview.replaceChildren();
      let issue = photos.files.length > 4 ? 'Choose at most four photos.' : '';
      for (const file of Array.from(photos.files).slice(0,4)) {
        if (file.size > 5242880 || !['image/png','image/jpeg','image/webp'].includes(file.type)) {
          issue = 'Use JPEG, PNG or WebP files no larger than 5 MB.';
          break;
        }
        const image = new Image();
        image.className = 'ac-photo';
        image.alt = 'Evidence preview';
        image.onload = image.onerror = () => URL.revokeObjectURL(image.src);
        image.src = URL.createObjectURL(file);
        preview.append(image);
      }
      photos.setCustomValidity(issue);
      if (issue) photos.reportValidity();
    });
  }
  document.querySelectorAll('.ac-thumb img').forEach(img => {
    const show = () => img.parentElement.classList.add('ready');
    if (img.complete) show();
    img.addEventListener('load',show);
    img.addEventListener('error',show);
  });
  const watch = $('[data-watch]');
  if (watch) {
    let edited = false;
    document.addEventListener('input', () => { edited = true; });
    const refresh = async () => {
      if (document.hidden || edited || document.querySelector('.ca-panel:not([hidden])')) return;
      try {
        const response = await fetch(watch.dataset.watch, {cache:'no-store', redirect:'error'});
        if (!response.ok) return;
        const data = await response.json();
        if (!edited && data.revision > Number(watch.dataset.revision)) location.reload();
      } catch { /* Keep the current details visible offline. */ }
    };
    setInterval(refresh, 45000);
    document.addEventListener('visibilitychange', refresh);
  }
  if (!wizard) return;
  const steps = Array.from(wizard.querySelectorAll('[data-step]'));
  const tabs = Array.from(wizard.querySelectorAll('.ac-progress li'));
  const back = $('#back'), next = $('#next'), confirm = $('#confirm');
  const qty = $('#id_quantity'), reason = $('#id_reason'), comments = $('#id_comments');
  const prices = JSON.parse($('#prices').textContent);
  const replacements = JSON.parse($('#replace-reasons').textContent);
  const replace = $('input[value="replace"][name="resolution"]');
  const refund = $('input[value="return"][name="resolution"]');
  const description = $('#replacement-note')?.textContent;
  const firstError = steps.findIndex(step => step.querySelector('.errorlist'));
  let current = Math.max(0,firstError);
  const selected = el => el.selectedOptions[0]?.textContent || '';
  function update() {
    const n = qty.valueAsNumber;
    const available = replacements.includes(reason.value);
    photos.required = available;
    comments.required = reason.value === 'other';
    $('#optional').hidden = comments.required;
    let message = '';
    if (replace) {
      if (n > Number(wizard.dataset.stock)) message = 'There is insufficient stock for this quantity.';
      else if (reason.value && !available) message = 'This reason is eligible for a refund only.';
      replace.disabled = Boolean(message);
      $('#replacement-note').textContent = message || description;
      if (replace.disabled && refund) refund.checked = true;
      qty.setCustomValidity(!refund && n > Number(wizard.dataset.stock) ?
        'Only ' + wizard.dataset.stock + ' available for replacement.' : '');
    }
    const exchanging = replace?.checked && !replace.disabled;
    const price = prices[n] || '—';
    document.querySelectorAll('[data-price]').forEach(el => el.textContent = price);
    if ($('#estimate')) $('#estimate').hidden = Boolean(exchanging);
    $('#quote-title').textContent = exchanging ? 'Additional cost' : 'Estimated refund';
    confirm.textContent = exchanging ? 'Confirm Replacement Request' : 'Confirm Return Request';
    const review = {
      qty:qty.value, why:selected(reason), notes:comments.value.trim() || 'None', photos:photos.files.length,
      resolution:exchanging ? 'Free replacement' : 'Return and refund',
      address:selected($('#id_address_id')), date:selected($('#id_pickup')),
      amount:exchanging ? '₹0.00' : '₹' + price
    };
    for (const [key,value] of Object.entries(review)) {
      wizard.querySelector('[data-review="' + key + '"]').textContent = value;
    }
  }
  function show(index,focus=true) {
    current=index;
    steps.forEach((step,i) => {
      step.hidden = i !== index;
      tabs[i].classList.toggle('done',i < index);
      if (i===index) tabs[i].setAttribute('aria-current','step');
      else tabs[i].removeAttribute('aria-current');
    });
    back.hidden = index === 0;
    next.hidden = index === steps.length-1;
    confirm.hidden = !next.hidden;
    update();
    if (focus) {
      steps[index].querySelector('h2').focus({preventScroll:true});
      wizard.scrollIntoView({block:'start'});
    }
  }
  function valid(i) {
    const field = steps[i].querySelector(':invalid');
    if (!field) return true;
    show(i);
    field.reportValidity();
    return false;
  }
  function proceed() {
    update();
    if (valid(current) && current < steps.length-1) show(current+1);
  }
  back.addEventListener('click',()=>show(Math.max(0,current-1)));
  next.addEventListener('click',proceed);
  wizard.addEventListener('input',update);
  wizard.addEventListener('change',update);
  wizard.addEventListener('submit',event=>{
    if (current < steps.length-1) {
      event.preventDefault();
      proceed();
      return;
    }
    update();
    for(let i=0;i<steps.length;i++) {
      if (!valid(i)) {event.preventDefault();return;}
    }
    confirm.disabled=true;
    confirm.textContent='Submitting…';
  });
  window.addEventListener('pageshow',()=>{confirm.disabled=false;update();});
  wizard.noValidate=true;
  show(current,false);
})();
