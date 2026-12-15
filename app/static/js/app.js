(function () {
  const css = getComputedStyle(document.body);
  const primary = css.getPropertyValue('--primary').trim() || '#2563eb';
  const nf = new Intl.NumberFormat('ru-RU');
  const fmt = (v, kind) => kind === 'money' ? nf.format(Math.round(v)).replace(/\u00a0/g, ' ') + " so'm"
    : kind === 'percent' ? v.toFixed(1) + '%' : nf.format(v).replace(/\u00a0/g, ' ');
  const short = v => Math.abs(v) >= 1e9 ? (v / 1e9).toFixed(1) + ' mlrd' : Math.abs(v) >= 1e6 ? (v / 1e6).toFixed(1) + ' mln'
    : Math.abs(v) >= 1e3 ? (v / 1e3).toFixed(0) + ' ming' : String(v);

  document.querySelectorAll('canvas[data-chart]').forEach(el => {
    if (!window.Chart) return;
    const cfg = JSON.parse(el.dataset.chart);
    const kind = cfg.fmt || 'money';
    let datasets;
    if (cfg.type === 'trend') {
      datasets = [
        {type: 'bar', label: 'Daromad', data: cfg.income, backgroundColor: primary, borderRadius: 6, order: 2},
        {type: 'bar', label: 'Xarajat', data: cfg.expense, backgroundColor: '#cbd5e1', borderRadius: 6, order: 3},
        {type: 'line', label: 'Sof foyda', data: cfg.profit, borderColor: '#0f172a', backgroundColor: '#0f172a', tension: .3, pointRadius: 3, order: 1},
      ];
    } else {
      datasets = [{label: cfg.title || '', data: cfg.values, backgroundColor: primary, borderRadius: 6}];
    }
    new Chart(el, {
      type: 'bar',
      data: {labels: cfg.labels, datasets},
      options: {
        responsive: true, maintainAspectRatio: false, indexAxis: cfg.horizontal ? 'y' : 'x',
        plugins: {legend: {display: cfg.type === 'trend', position: 'bottom'},
          tooltip: {callbacks: {label: c => (c.dataset.label ? c.dataset.label + ': ' : '') + fmt(c.parsed[cfg.horizontal ? 'x' : 'y'], kind)}}},
        scales: {[cfg.horizontal ? 'x' : 'y']: {ticks: {callback: v => short(v)}, grid: {color: '#eef2f7'}},
                 [cfg.horizontal ? 'y' : 'x']: {grid: {display: false}}}
      }
    });
  });

  document.querySelectorAll('[data-search]').forEach(input => {
    const table = document.querySelector(input.dataset.search);
    input.addEventListener('input', () => {
      const q = input.value.toLowerCase();
      table.querySelectorAll('tbody tr').forEach(tr => { tr.style.display = tr.textContent.toLowerCase().includes(q) ? '' : 'none'; });
    });
  });

  document.querySelectorAll('.pw-toggle').forEach(btn => btn.addEventListener('click', () => {
    const input = btn.parentElement.querySelector('input');
    input.type = input.type === 'password' ? 'text' : 'password';
    btn.querySelector('i').className = input.type === 'password' ? 'bi bi-eye' : 'bi bi-eye-slash';
  }));

  document.querySelectorAll('form[data-confirm]').forEach(f => f.addEventListener('submit', e => {
    if (!confirm(f.dataset.confirm)) e.preventDefault();
  }));

  document.querySelectorAll('input[type=month][data-autosubmit]').forEach(i => i.addEventListener('change', () => i.form.submit()));

  const sidebar = document.querySelector('.sidebar');
  const setMenu = open => {
    if (!sidebar) return;
    sidebar.classList.toggle('open', open);
    document.body.classList.toggle('menu-open', open);
  };
  const menu = document.querySelector('.menu-btn');
  if (menu) menu.addEventListener('click', () => setMenu(!sidebar.classList.contains('open')));
  document.querySelectorAll('.menu-close, .sidebar-backdrop').forEach(el => el.addEventListener('click', () => setMenu(false)));
  document.addEventListener('keydown', e => { if (e.key === 'Escape') setMenu(false); });

  const sectorSelect = document.querySelector('select[data-theme-switch]');
  if (sectorSelect) sectorSelect.addEventListener('change', () => {
    const opt = sectorSelect.selectedOptions[0];
    document.body.className = document.body.className.replace(/theme-\w+/, 'theme-' + opt.dataset.theme);
    document.querySelectorAll('[data-sector-icon]').forEach(i => i.className = 'bi bi-' + opt.dataset.icon + (i.dataset.extra || ''));
    const t = document.querySelector('[data-sector-title]'); if (t) t.textContent = opt.textContent;
  });

  // autofill hints: show the catalog price when a reference is chosen
  const hints = document.getElementById('autofill-hints');
  if (hints) {
    const data = JSON.parse(hints.textContent);
    Object.entries(data).forEach(([target, h]) => {
      const sel = document.querySelector(`[name="${h.ref}"]`);
      const inp = document.querySelector(`[name="${target}"]`);
      if (!sel || !inp) return;
      sel.addEventListener('change', () => {
        const v = h.values[sel.value];
        if (v !== undefined && v !== null) inp.placeholder = String(v);
      });
      if (sel.value && h.values[sel.value] != null) inp.placeholder = String(h.values[sel.value]);
    });
  }

  // live total for qty * price forms
  const qty = document.querySelector('[name=qty]'), price = document.querySelector('[name=price]'), out = document.getElementById('live-total');
  if (qty && price && out) {
    const upd = () => {
      const q = parseFloat((qty.value || '0').replace(',', '.')) || 0;
      const p = parseFloat((price.value || price.placeholder || '0').replace(/\s/g, '')) || 0;
      out.textContent = fmt(q * p, 'money');
    };
    [qty, price].forEach(e => e.addEventListener('input', upd));
    document.querySelectorAll('select').forEach(s => s.addEventListener('change', () => setTimeout(upd, 0)));
    upd();
  }
})();
