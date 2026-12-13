(() => {
  const root = document.querySelector('.analytics-shell');
  if (!root) return;
  const results = document.getElementById('analytics-results');
  const refresh = document.getElementById('analytics-refresh');
  const timestamp = document.getElementById('analytics-last-updated');
  const status = document.getElementById('analytics-refresh-status');
  const palette = ['#d34684', '#3e82ec', '#25a290', '#be8426', '#8b68d1', '#469649', '#ba5555'];
  let charts = [];
  let busy = false;

  function buildHeatmap(target, spec) {
    const table = document.createElement('table');
    table.className = 'analytics-heatmap';
    table.setAttribute('aria-label', spec.title);
    const heading = table.createTHead().insertRow();
    ['Day', ...spec.labels].forEach((label) => {
      const cell = document.createElement('th');
      cell.scope = 'col';
      cell.textContent = label;
      heading.append(cell);
    });
    const body = table.createTBody();
    const max = Math.max(1, ...spec.series.flatMap((row) => row.values.map(Number)));
    spec.series.forEach((row) => {
      const line = body.insertRow();
      const label = document.createElement('th');
      label.scope = 'row';
      label.textContent = row.label;
      line.append(label);
      row.values.forEach((value, hour) => {
        const cell = line.insertCell();
        cell.textContent = value;
        cell.title = row.label + ', ' + hour + ':00 · ' + value + ' orders';
        cell.style.setProperty('--heat', Math.round(Number(value) * 72 / max) + '%');
      });
    });
    target.replaceChildren(table);
  }

  function draw() {
    charts.forEach((chart) => chart?.destroy());
    charts = [];
    const raw = document.getElementById('analytics-chart-data');
    if (!raw) return;
    const specifications = JSON.parse(raw.textContent);
    const theme = getComputedStyle(document.documentElement);
    const text = theme.getPropertyValue('--text-primary').trim();
    const grid = theme.getPropertyValue('--border-light').trim();
    specifications.forEach((spec, index) => {
      const target = results.querySelector('.analytics-chart[data-chart-index="' + index + '"]');
      if (!target || !spec.labels.length || !spec.series.length) return;
      if (spec.kind === 'heatmap') {
        buildHeatmap(target, spec);
        return;
      }
      if (!window.Chart) return;
      const canvas = document.createElement('canvas');
      canvas.setAttribute('aria-label', spec.title);
      canvas.setAttribute('role', 'img');
      target.replaceChildren(canvas);
      const horizontal = spec.kind === 'horizontal' || spec.kind === 'funnel';
      const radial = spec.kind === 'doughnut' || spec.kind === 'pie';
      const line = ['line', 'area', 'forecast'].includes(spec.kind);
      const options = {
        responsive: true, maintainAspectRatio: false, animation: false, color: text,
        indexAxis: horizontal ? 'y' : 'x',
        interaction: {mode: line ? 'index' : 'nearest', intersect: !line},
        plugins: {legend: {display: radial || spec.series.length > 1, labels: {color:text}}},
        onClick: (_, elements) => {
          const href = spec.links[elements[0]?.index];
          if (href && href.startsWith('/admin/')) window.location.assign(href);
        },
      };
      if (!radial) {
        const axis = {ticks: {color:text,maxTicksLimit:12}, grid:{color:grid}, stacked:spec.kind === 'stacked'};
        options.scales = {x:{...axis}, y:{...axis,beginAtZero:true}};
      }
      const datasets = spec.series.map((series, i) => ({
        label: series.label, data: series.values.map((value) => value === null ? null : Number(value)),
        backgroundColor: radial || spec.kind === 'funnel' ? [...palette, ...palette] :
          palette[i % palette.length] + (line ? '38' : 'D0'),
        borderColor: palette[i % palette.length], borderWidth: line ? 2 : 0,
        fill: spec.kind === 'area' || spec.kind === 'forecast' && i === 3 ? (spec.kind === 'area' ? 'origin' : '-1') : false,
        borderDash: spec.kind === 'forecast' && i > 0 ? [6,4] : undefined,
        pointRadius: line && spec.labels.length < 30 ? 2 : 0, tension: .25,
      }));
      charts[index] = new window.Chart(canvas, {
        type: radial ? spec.kind : line ? 'line' : 'bar',
        data:{labels:spec.labels,datasets}, options,
      });
      const save = results.querySelector('.analytics-chart-save[data-chart-index="' + index + '"]');
      if (save) save.hidden = false;
    });
  }

  results.addEventListener('click', (event) => {
    const control = event.target.closest('.analytics-chart-save');
    const chart = charts[control?.dataset.chartIndex];
    if (!chart) return;
    const link = document.createElement('a');
    link.href = chart.toBase64Image();
    link.download = 'cartify-chart.png';
    link.click();
  });

  async function update(force) {
    if (!timestamp || busy || document.hidden || (!force && results.contains(document.activeElement))) return;
    busy = true;
    refresh.disabled = true;
    results.setAttribute('aria-busy','true');
    if (status) status.textContent = ' · Updating…';
    try {
      const url = new URL(root.dataset.endpoint, location.origin);
      if (force) url.searchParams.set('force','1');
      const response = await fetch(url,{credentials:'same-origin',headers:{Accept:'application/json'}});
      if (!response.ok) throw new Error('Report refresh failed');
      const data = await response.json();
      if (timestamp.dateTime !== data.updated) {
        results.innerHTML = data.html;
        timestamp.dateTime = data.updated;
        timestamp.textContent = new Intl.DateTimeFormat(undefined,{dateStyle:'medium',timeStyle:'medium'}).format(new Date(data.updated));
        draw();
      }
      if (status) status.textContent = '';
    } catch (_) {
      if (status) status.textContent = ' · Unable to refresh. The previous report is still displayed.';
    } finally {
      busy = false;
      refresh.disabled = false;
      results.removeAttribute('aria-busy');
    }
  }

  refresh?.addEventListener('click', () => update(true));
  if (timestamp) window.setInterval(() => update(false),Number(root.dataset.refresh) * 1000);
  draw();
  new MutationObserver(draw).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});
  window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change',draw);

  const form = document.getElementById('analytics-insight-form');
  form?.addEventListener('submit',async (event) => {
    event.preventDefault();
    const button = form.querySelector('button');
    const output = document.getElementById('analytics-ai-output');
    button.disabled = true;
    output.textContent = 'Gemini is reviewing the selected report…';
    try {
      const response = await fetch(form.action,{method:'POST',body:new FormData(form),credentials:'same-origin'});
      const data = await response.json();
      output.textContent = data.answer || data.error || 'AI analysis is unavailable.';
    } catch (_) {
      output.textContent = 'The request failed. Try again.';
    } finally {
      button.disabled = false;
    }
  });
})();
