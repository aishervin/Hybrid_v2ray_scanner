/* SubGuard dashboard controller — vanilla JS, no external assets. */
(function () {
  'use strict';

  const $ = (id) => document.getElementById(id);
  const nodes = new Map();
  let lastEventId = 0;
  let currentStatus = 'idle';

  const stageEls = {
    tcp: { card: document.querySelector('[data-stage="tcp"]'), bar: $('tcpBar'), count: $('tcpCount') },
    latency: { card: document.querySelector('[data-stage="latency"]'), bar: $('latBar'), count: $('latCount') },
    payload: { card: document.querySelector('[data-stage="payload"]'), bar: $('plBar'), count: $('plCount') },
  };

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, (c) => ({
      '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
    })[c]);
  }

  function toast(message) {
    const el = $('toast');
    el.textContent = message;
    el.hidden = false;
    clearTimeout(toast._t);
    toast._t = setTimeout(() => { el.hidden = true; }, 4200);
  }

  function log(message, level) {
    const box = $('console');
    const line = document.createElement('div');
    line.className = 'log-line log-' + (level || 'info');
    const time = new Date().toLocaleTimeString([], { hour12: false });
    line.innerHTML = '<span class="t">' + esc(time) + '</span>' + esc(message);
    box.appendChild(line);
    box.scrollTop = box.scrollHeight;
    while (box.childNodes.length > 300) box.removeChild(box.firstChild);
  }

  function setOutputPath(state) {
    const el = $('outputPath');
    if (!el) return;
    el.textContent = state.output_path || state.local_output_path || 'not saved yet';
  }

  function setStatus(status) {
    currentStatus = status || 'idle';
    const pill = $('statusPill');
    pill.className = 'pill pill-' + currentStatus;
    pill.textContent = currentStatus;
    const scanning = currentStatus === 'scanning';
    $('startBtn').disabled = scanning;
    $('cancelBtn').disabled = !scanning;
  }

  function applyStats(stats) {
    if (!stats) return;
    $('statTotal').textContent = stats.total || 0;
    $('statUnique').textContent = stats.unique || 0;
    $('statTcp').textContent = stats.tcp_alive || 0;
    $('statFast').textContent = stats.low_latency || 0;
    $('statDone').textContent = stats.verified || 0;
  }

  function setStage(name, phase) {
    const el = stageEls[name];
    if (!el) return;
    Object.values(stageEls).forEach((s) => s.card.classList.remove('active'));
    if (phase === 'start') {
      el.card.classList.add('active');
      el.card.classList.remove('done');
      el.bar.style.width = '0%';
      el.count.textContent = 'running';
    } else if (phase === 'done') {
      el.card.classList.remove('active');
      el.card.classList.add('done');
      el.bar.style.width = '100%';
    }
  }

  function setProgress(stage, percent, done, total) {
    const el = stageEls[stage];
    if (!el) return;
    el.bar.style.width = Math.max(0, Math.min(100, percent || 0)) + '%';
    el.count.textContent = done + '/' + total;
  }

  function ms(v) { return v == null ? '—' : Number(v).toFixed(0) + 'ms'; }
  function rate(v) { return v == null ? '—' : Number(v).toFixed(1) + 'KB/s'; }

  function rowHtml(n) {
    const status = n.status || 'pending';
    const note = n.note ? ' title="' + esc(n.note) + '"' : '';
    return '<tr data-sig="' + esc(n.signature) + '">' +
      '<td class="name-cell"' + note + '>' + esc(n.name) + '</td>' +
      '<td><span class="proto">' + esc((n.protocol || '').toUpperCase()) + '</span></td>' +
      '<td>' + esc(n.display_address || (n.address + ':' + n.port)) + '</td>' +
      '<td>' + (n.tcp_ms != null ? ms(n.tcp_ms) : '—') + '</td>' +
      '<td>' + ms(n.latency_ms) + '</td>' +
      '<td>' + (n.jitter_ms != null ? ms(n.jitter_ms) : '—') + '</td>' +
      '<td>' + rate(n.download_kbps) + '</td>' +
      '<td>' + rate(n.upload_kbps) + '</td>' +
      '<td><span class="status s-' + esc(status) + '">' + esc(status) + '</span></td>' +
      '</tr>';
  }

  function renderTable() {
    const filter = ($('filter').value || '').toLowerCase().trim();
    const body = $('nodesBody');
    if (!nodes.size) {
      body.innerHTML = '<tr><td colspan="9" class="empty">No scan results yet.</td></tr>';
      return;
    }
    let html = '';
    for (const n of nodes.values()) {
      if (filter) {
        const hay = [n.name, n.address, n.protocol, n.status].join(' ').toLowerCase();
        if (hay.indexOf(filter) === -1) continue;
      }
      html += rowHtml(n);
    }
    body.innerHTML = html || '<tr><td colspan="9" class="empty">No matching nodes.</td></tr>';
  }

  function setNode(n) {
    if (!n || !n.signature) return;
    nodes.set(n.signature, n);
    renderTable();
    drawChart();
  }

  function drawChart() {
    const canvas = $('chart');
    const ctx = canvas.getContext('2d');
    const width = canvas.clientWidth || 600;
    const height = 180;
    const dpr = window.devicePixelRatio || 1;
    if (canvas.width !== Math.floor(width * dpr)) {
      canvas.width = Math.floor(width * dpr);
      canvas.height = Math.floor(height * dpr);
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);

    const buckets = [
      { label: '0–50', max: 50 }, { label: '50–100', max: 100 },
      { label: '100–200', max: 200 }, { label: '200–350', max: 350 },
      { label: '350–500', max: 500 }, { label: '500+', max: Infinity },
    ];
    const values = [...nodes.values()].map((n) => n.latency_ms).filter((v) => v != null);
    const counts = buckets.map((b, i) => values.filter((v) =>
      i === buckets.length - 1 ? v >= 500 : (i === 0 ? v < 50 : (v >= buckets[i - 1].max && v < b.max))
    ).length);
    const peak = Math.max(1, ...counts);
    const left = 34, right = 12, top = 14, bottom = 30;
    const plotW = width - left - right;
    const plotH = height - top - bottom;

    ctx.strokeStyle = 'rgba(139,155,173,.18)';
    ctx.fillStyle = '#8b9bad';
    ctx.font = '10px ui-monospace, monospace';
    ctx.lineWidth = 1;
    for (let i = 0; i <= 4; i++) {
      const y = top + plotH * i / 4;
      ctx.beginPath(); ctx.moveTo(left, y); ctx.lineTo(width - right, y); ctx.stroke();
      ctx.textAlign = 'right';
      ctx.fillText(String(Math.round(peak * (4 - i) / 4)), left - 7, y + 3);
    }
    const slot = plotW / buckets.length;
    const barW = Math.min(46, slot * 0.58);
    counts.forEach((count, i) => {
      const h = count / peak * plotH;
      const x = left + slot * i + (slot - barW) / 2;
      const y = top + plotH - h;
      const grad = ctx.createLinearGradient(0, y, 0, top + plotH);
      grad.addColorStop(0, '#3ddc97');
      grad.addColorStop(1, '#1c7f9c');
      ctx.fillStyle = grad;
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(x, y, barW, Math.max(h, 1), [4, 4, 0, 0]);
      else ctx.rect(x, y, barW, Math.max(h, 1));
      ctx.fill();
      ctx.fillStyle = '#8b9bad';
      ctx.textAlign = 'center';
      ctx.fillText(buckets[i].label, x + barW / 2, height - 10);
      if (count) {
        ctx.fillStyle = '#e6edf3';
        ctx.fillText(String(count), x + barW / 2, y - 5);
      }
    });
    if (values.length) {
      const avg = values.reduce((a, b) => a + b, 0) / values.length;
      const min = Math.min(...values);
      $('chartMeta').textContent = values.length + ' samples · avg ' + avg.toFixed(0) +
        'ms · best ' + min.toFixed(0) + 'ms';
    } else {
      $('chartMeta').textContent = 'no samples yet';
    }
  }

  function handleEvent(ev) {
    if (!ev || !ev.id) return;
    if (ev.id <= lastEventId) return;
    lastEventId = ev.id;
    switch (ev.type) {
      case 'state':
        setStatus(ev.status);
        applyStats(ev.stats);
        if (ev.stage && ev.stage !== 'done') {
          Object.keys(stageEls).forEach((k) => stageEls[k].card.classList.remove('active'));
        }
        break;
      case 'log':
        log(ev.message, ev.level);
        if (ev.level === 'error') toast(ev.message);
        break;
      case 'stage':
        setStage(ev.stage, ev.phase);
        if (ev.phase === 'done') {
          const el = stageEls[ev.stage];
          if (el) {
            el.bar.style.width = '100%';
            const key = ev.stage === 'tcp' ? 'alive' : (ev.stage === 'latency' ? 'fast' : 'verified');
            if (ev[key] != null) el.count.textContent = ev[key] + '/' + (ev.total || 0);
          }
        }
        break;
      case 'progress':
        setProgress(ev.stage, ev.percent, ev.done, ev.total);
        break;
      case 'parsed':
        nodes.clear();
        (ev.nodes || []).forEach(setNode);
        renderTable();
        break;
      case 'node':
        setNode(ev.node);
        break;
      case 'done':
        setStatus(ev.status);
        applyStats(ev.stats);
        if (ev.output_path) $('outputPath').textContent = ev.output_path;
        if (ev.error) toast('Scan failed: ' + ev.error);
        else toast('Scan complete — ' + (ev.stats.verified || 0) + ' usable nodes');
        break;
      case 'error':
        toast(ev.message || 'Error');
        break;
      default:
        break;
    }
  }

  async function post(path, body) {
    const options = { method: 'POST' };
    if (body !== undefined) {
      options.headers = { 'Content-Type': 'application/json' };
      options.body = JSON.stringify(body);
    }
    const resp = await fetch(path, options);
    return resp.json();
  }

  async function loadState() {
    try {
      const resp = await fetch('/api/state');
      const state = await resp.json();
      setStatus(state.status);
      applyStats(state.stats);
      setOutputPath(state);
      if (state.storage_warning) log(state.storage_warning, 'warn');
      if (state.error) log(state.error, 'error');
      const badge = $('engineBadge');
      badge.textContent = state.xray_available ? 'engine: xray-core ready' : 'engine: handshake-only';
      badge.className = 'badge ' + (state.xray_available ? 'badge-ok' : 'badge-warn');
      (state.nodes || []).forEach((n) => {
        if (!nodes.has(n.signature)) nodes.set(n.signature, n);
      });
      renderTable();
      drawChart();
    } catch (err) {
      log('Failed to load state: ' + err.message, 'error');
    }
  }

  function bind() {
    $('startBtn').addEventListener('click', async () => {
      const inputs = $('subs').value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
      if (!inputs.length) { toast('Paste at least one subscription input'); return; }
      const options = {
        max_concurrency: Number($('concurrency').value) || 80,
        latency_limit_ms: Number($('latency').value) || 500,
        tcp_timeout: Number($('tcpTimeout').value) || 3,
        latency_samples: Number($('samples').value) || 2,
      };
      nodes.clear();
      renderTable();
      setStatus('scanning');
      $('console').innerHTML = '';
      Object.values(stageEls).forEach((s) => { s.bar.style.width = '0%'; s.card.classList.remove('done', 'active'); s.count.textContent = '—'; });
      try {
        const res = await post('/api/scan', { subscriptions: inputs, options });
        if (!res.ok) { toast(res.error || 'Could not start scan'); setStatus(currentStatus); }
        else log('Scan started with ' + res.count + ' input(s)', 'ok');
      } catch (err) { toast(err.message); }
    });
    $('cancelBtn').addEventListener('click', async () => {
      await post('/api/cancel');
      toast('Cancellation requested');
    });
    $('exportBtn').addEventListener('click', () => { window.location.href = '/api/export'; });
    $('downloadBtn').addEventListener('click', () => { window.location.href = '/api/export'; });
    $('splitterBtn').addEventListener('click', () => { window.location.href = '/splitter.html'; });
    $('saveBtn').addEventListener('click', async () => {
      try {
        const res = await post('/api/save');
        if (res.device_path) {
          $('outputPath').textContent = res.device_path;
          toast('Saved to device: ' + res.device_path + ' (' + res.nodes + ' nodes)');
        } else {
          toast('Device storage unavailable — saved to ' + res.local_path);
        }
      } catch (err) { toast(err.message); }
    });
    $('stopBtn').addEventListener('click', async () => {
      await post('/api/stop');
      toast('Server stopped. Run ./run.sh to start it again.');
    });
    $('filter').addEventListener('input', renderTable);
    window.addEventListener('resize', drawChart);
  }

  bind();
  loadState();
  const stream = new EventSource('/api/events');
  stream.onmessage = (e) => {
    try { handleEvent(JSON.parse(e.data)); } catch (err) { /* ignore malformed frame */ }
  };
  stream.onerror = () => { /* EventSource reconnects automatically */ };
})();
