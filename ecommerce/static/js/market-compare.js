(() => {
  const dataElement = document.getElementById('market-chart-data');
  if (!dataElement) return;
  const data = JSON.parse(dataElement.textContent);
  const money = new Intl.NumberFormat('en-IN', {style: 'currency', currency: 'INR'});
  const colours = ['#c42b62', '#11739a', '#4c8d41', '#a55b12', '#7250c2', '#006e57'];
  const charts = [];

  function chartOptions() {
    const style = getComputedStyle(document.documentElement);
    const color = style.getPropertyValue('--text').trim();
    const border = style.getPropertyValue('--border').trim();
    return {
      responsive: true, maintainAspectRatio: false,
      scales: {x: {grid: {color: border}, ticks: {color, maxTicksLimit: 12}},
        y: {beginAtZero: false, grid: {color: border}, ticks: {color, callback: (value) => money.format(value)}}},
      plugins: {legend: {labels: {color}}, tooltip: {callbacks: {
        label: (point) => point.dataset.label + ' · ' + money.format(point.parsed.y),
      }}},
    };
  }

  function mount(id, type, labels, datasets) {
    const canvas = document.getElementById(id);
    if (!canvas) return;
    if (!window.Chart || !labels.length) {
      canvas.parentElement.style.height = 'auto';
      canvas.parentElement.textContent = labels.length
        ? 'Chart unavailable. See the recorded figures on this page.'
        : 'No comparable prices are available yet.';
      return;
    }
    charts.push(new window.Chart(canvas, {type, data: {labels, datasets}, options: chartOptions()}));
  }

  mount('market-bars', 'bar', data.offers.map((offer) => offer.label), [
    {label: 'Listed price', backgroundColor: colours[0], data: data.offers.map((offer) => Number(offer.price))},
    {label: 'Delivered total', backgroundColor: colours[1], data: data.offers.map((offer) => offer.total === null ? null : Number(offer.total))},
  ]);

  const days = [...new Set(data.series.flatMap((row) => Object.keys(row.prices)))].sort();
  mount('market-history-chart', 'line', days, data.series.map((row, index) => ({
    label: row.label, borderColor: colours[index % colours.length], spanGaps: true,
    data: days.map((day) => row.prices[day] === undefined ? null : Number(row.prices[day])),
  })));

  const forecastDays = [...new Set(data.forecasts.flatMap((row) => [
    row.latest[0], ...Object.values(row.steps).map((step) => step.date),
  ]))].sort();
  const forecasts = data.forecasts.flatMap((row, index) => {
    const byDate = Object.fromEntries(Object.values(row.steps).map((step) => [step.date, step]));
    const colour = colours[index % colours.length];
    return [
      {label: row.label + ' · estimate', borderColor: colour, borderDash: [6, 4], spanGaps: true,
        data: forecastDays.map((day) => day === row.latest[0] ? Number(row.latest[1]) : byDate[day]?.price ?? null)},
      {label: row.label + ' · lower estimate', pointRadius: 1, hidden: false, borderColor: colour + '65',
        data: forecastDays.map((day) => byDate[day]?.low ?? null)},
      {label: row.label + ' · upper estimate', pointRadius: 1, borderColor: colour + '65',
        data: forecastDays.map((day) => byDate[day]?.high ?? null)},
    ];
  });
  mount('market-forecast-chart', 'line', forecastDays, forecasts);
  new MutationObserver(() => charts.forEach((chart) => { chart.options = chartOptions(); chart.update('none'); }))
    .observe(document.documentElement, {attributes: true, attributeFilter: ['data-theme']});

  const table = document.getElementById('market-offer-table');
  table?.querySelectorAll('[data-sort]').forEach((button) => button.addEventListener('click', () => {
    const head = button.closest('th');
    const direction = head.getAttribute('aria-sort') === 'ascending' ? 'descending' : 'ascending';
    table.querySelectorAll('th[aria-sort]').forEach((other) => other.removeAttribute('aria-sort'));
    head.setAttribute('aria-sort', direction);
    const value = (row) => row.cells[Number(button.dataset.sort)].dataset.price;
    const body = table.tBodies[0];
    const rows = [...body.rows].sort((first, second) => {
      const a = value(first);
      const b = value(second);
      if (a === undefined || b === undefined) return Number(a === undefined) - Number(b === undefined);
      return (Number(a) - Number(b)) * (direction === 'ascending' ? 1 : -1);
    });
    body.append(...rows);
  }));

  const from = document.getElementById('market-from');
  const to = document.getElementById('market-to');
  if (from && to) {
    const difference = document.getElementById('market-saving');
    const update = () => {
      const delta = Math.round(Number(from.value) * 100) - Math.round(Number(to.value) * 100);
      difference.textContent = delta > 0 ? money.format(delta / 100) + ' saved' : delta < 0 ?
        money.format(-delta / 100) + ' more expensive' : 'Same delivered total';
    };
    from.selectedIndex = [...from.options].reduce((highest, option, index, list) =>
      Number(option.value) > Number(list[highest].value) ? index : highest, 0);
    [from, to].forEach((select) => select.addEventListener('change', update));
    update();
  }

  const form = document.getElementById('market-ai-form');
  form?.addEventListener('submit', async (event) => {
    event.preventDefault();
    const result = document.getElementById('market-ai-answer');
    const button = form.querySelector('button');
    button.disabled = true;
    form.setAttribute('aria-busy', 'true');
    button.textContent = 'Analyzing…';
    result.textContent = 'Google Gemini is reviewing the available offers…';
    try {
      const response = await fetch(form.action, {method: 'POST', body: new FormData(form), credentials: 'same-origin'});
      const payload = await response.json();
      result.textContent = payload.answer || payload.error || 'Analysis is temporarily unavailable.';
    } catch (error) {
      result.textContent = 'Could not load the analysis. Please try again.';
    } finally {
      button.disabled = false;
      form.removeAttribute('aria-busy');
      button.textContent = 'Ask Gemini';
    }
  });
})();
