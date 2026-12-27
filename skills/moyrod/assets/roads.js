(() => {
  const root = document.getElementById('roads');
  const form = root?.querySelector('.road-controls');
  if (!form) return;
  const rows = [...root.querySelectorAll('[data-road]')];
  const stops = new Map(rows.filter(r => r.dataset.site).map(r => [r.dataset.road, r.dataset.site]));
  function update() {
    const f = Object.fromEntries(new FormData(form));
    const paths = new Set(), sites = new Set();
    let count = 0;
    for (const row of rows) {
      const d = row.dataset;
      // Шкала показывает накопленные к этому году сведения. Конец
      // интервала нужен, чтобы не рисовать ещё не завершившийся путь.
      const pass = +d.last <= +f.until &&
        (!f.branch || f.branch.split(' ').includes(d.person)) &&
        (!f.status || (d.status === 'record') === (f.status === 'record')) &&
        ['person', 'kind', 'cause', 'gen'].every(k => !f[k] || f[k] === d[k]);
      row.classList.toggle('road-faded', !pass);
      if (!pass) continue;
      count++;
      if (d.site) sites.add(d.site);
      if (d.ends) {
        paths.add(d.road);
        for (const id of d.ends.split(' ')) sites.add(stops.get(id));
      }
    }
    for (const a of root.querySelectorAll('[data-stop]')) a.classList.toggle('road-faded', !sites.has(a.dataset.stop));
    for (const a of root.querySelectorAll('[data-path]')) a.classList.toggle('road-faded', !paths.has(a.dataset.path));
    form.querySelector('output').textContent = 'По ' + f.until + ' г. · записей ' + count;
  }
  form.addEventListener('input', update);
  form.addEventListener('reset', () => requestAnimationFrame(update));
  update();
})();
