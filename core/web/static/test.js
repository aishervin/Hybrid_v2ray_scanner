/* Simple live-monitor controller for the test page. */
(function () {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const monitor = $('monitor');
  const stageRows = {};
  document.querySelectorAll('.stage-line').forEach((el) => {
    stageRows[el.dataset.s] = { el, cnt: el.querySelector('.cnt'), bar: el.querySelector('.mini-bar i') };
  });
  let lastId = 0;

  function line(text, cls) {
    const el = document.createElement('div');
    el.className = 'line ' + (cls || '');
    const t = new Date().toLocaleTimeString([], { hour12: false });
    el.innerHTML = '<span class="t">' + t + '</span>' + String(text).replace(/[&<>]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;' })[c]);
    monitor.appendChild(el);
    monitor.scrollTop = monitor.scrollHeight;
    while (monitor.childNodes.length > 400) monitor.removeChild(monitor.firstChild);
  }

  function setStatus(s) {
    const p = $('statusPill');
    p.className = 'pill pill-' + (s || 'idle');
    p.textContent = s || 'idle';
  }

  function applyStats(st) {
    if (!st) return;
    $('cTotal').textContent = st.total || 0;
    $('cUnique').textContent = st.unique || 0;
    $('cTcp').textContent = st.tcp_alive || 0;
    $('cFast').textContent = st.low_latency || 0;
    $('cDone').textContent = st.verified || 0;
  }

  function handle(ev) {
    if (!ev || !ev.id || ev.id <= lastId) return;
    lastId = ev.id;
    switch (ev.type) {
      case 'log': line(ev.message, ev.level === 'ok' ? 'm-ok' : ev.level === 'warn' ? 'm-warn' : ev.level === 'error' ? 'm-err' : ''); break;
      case 'state': setStatus(ev.status); applyStats(ev.stats); break;
      case 'parsed': line('Parsed ' + ev.total + ' nodes → ' + ev.unique + ' unique', 'm-ok'); break;
      case 'stage': {
        const row = stageRows[ev.stage];
        if (!row) break;
        Object.values(stageRows).forEach((r) => { r.el.classList.remove('active', 'done'); });
        if (ev.phase === 'start') { row.el.classList.add('active'); row.cnt.textContent = 'running'; row.bar.style.width = '0%'; }
        if (ev.phase === 'done') { row.el.classList.remove('active'); row.el.classList.add('done'); row.bar.style.width = '100%'; }
        break;
      }
      case 'progress': {
        const row = stageRows[ev.stage];
        if (row) { row.bar.style.width = Math.max(0, Math.min(100, ev.percent || 0)) + '%'; row.cnt.textContent = ev.done + '/' + ev.total; }
        break;
      }
      case 'done': {
        setStatus(ev.status); applyStats(ev.stats);
        if (ev.output_path) $('outPath').textContent = 'result: ' + ev.output_path;
        const elapsed = (ev.elapsed_seconds != null) ? ' in ' + ev.elapsed_seconds + 's' : '';
        line((ev.error ? 'FAILED: ' + ev.error
                       : 'Done — ' + (ev.stats.verified || 0) + ' verified nodes' + elapsed),
             ev.error ? 'm-err' : 'm-ok');
        // Report nodes that claimed verification without real payload exchange.
        const dead = (ev.nodes || []).filter((n) => n.status === 'braindead');
        if (dead.length) line(dead.length + ' braindead configs (handshake OK, no real payload) — excluded from export', 'm-warn');
        break;
      }
      default: break;
    }
  }

  async function init() {
    try {
      const state = await (await fetch('/api/state')).json();
      setStatus(state.status); applyStats(state.stats);
      $('inputInfo').textContent = (state.subscriptions || []).length
        ? state.subscriptions.length + ' input(s) from splitter'
        : (sessionStorage.getItem('subguard_input') ? 'splitter output ready' : 'no input yet');
      if (state.output_path) $('outPath').textContent = 'result: ' + state.output_path;
      if (state.error) line(state.error, 'm-err');
      const real = (state.nodes || []).filter((n) => n.status === 'verified');
      const dead = (state.nodes || []).filter((n) => n.status === 'braindead');
      if (real.length || dead.length) {
        line('Verified with real payload: ' + real.length + ' · braindead (excluded): ' + dead.length,
             dead.length ? 'm-warn' : 'm-ok');
      }
    } catch (e) { line('State load failed: ' + e.message, 'm-err'); }
    const es = new EventSource('/api/events');
    es.onmessage = (e) => { try { handle(JSON.parse(e.data)); } catch (_) {} };
  }

  $('rerunBtn').addEventListener('click', async () => {
    const payload = sessionStorage.getItem('subguard_input') || '';
    if (!payload) { line('No stored splitter output — run the splitter first', 'm-warn'); return; }
    monitor.innerHTML = '';
    Object.values(stageRows).forEach((r) => { r.el.className = 'stage-line'; r.bar.style.width = '0%'; r.cnt.textContent = '—'; });
    try {
      const res = await fetch('/api/scan', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ subscriptions: [payload], options: {} })
      });
      const data = await res.json();
      if (!data.ok) line(data.error || 'Could not start scan', 'm-err');
      else line('Re-running test on ' + data.count + ' input(s)', 'm-ok');
    } catch (e) { line(e.message, 'm-err'); }
  });
  $('downloadBtn').addEventListener('click', () => { window.location.href = '/api/export'; });
  init();
})();
