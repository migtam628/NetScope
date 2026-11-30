// Offline stand-in for the NetScope API.  It is injected into the screen
// document by demo/build_static.py, ahead of the UI, and answers /api/*
// from results the real engine produced for each simulator scenario
// (window.__NS_SNAP__).  Nothing is computed here: it replays.
(() => {
  'use strict';
  const SNAP = window.__NS_SNAP__;
  let P = window; try { if (window.parent && window.parent !== window) { void window.parent.document; P = window.parent; } } catch { /* opaque origin: keep state local */ }
  let current = P.__nsScenario || 'healthy';
  P.__nsScenario = current;
  const reports = P.__nsReports || (P.__nsReports = []);
  const jobs = {}; let nextId = 1;
  const TICK = window.__NS_TICK_MS || 420, SINGLE = window.__NS_TICK_MS || 650;   // tests shrink the pacing
  const realFetch = window.fetch.bind(window);
  const note = (o) => { try { (P === window ? window : P).postMessage(o, '*'); } catch { /* no shell */ } };
  const json = (data, status = 200) => new Response(JSON.stringify(data), { status, headers: { 'content-type': 'application/json' } });
  const canon = p => JSON.stringify(Object.entries(p || {}).filter(([k]) => k !== 'authorized').map(([k, v]) => [k, String(v)]).sort((a, b) => a[0] < b[0] ? -1 : 1));

  // Whether the test port has an IP configuration yet.  The simulator keeps this as state (a DHCP lease),
  // and tools such as 'ping gateway' answer differently before and after.  Kept on the shell so it
  // survives the screen restarting, and cleared when the situation changes, as in the simulator.
  let net = !!P.__nsNet;
  const setNet = v => { net = v; P.__nsNet = v; };
  function pick(variants, params) {
    const key = canon(params);
    const choose = list => list.find(v => v.net === net) || list.find(v => v.net === null) || list[0];
    const same = variants.filter(v => v.key === key);
    if (same.length) return choose(same);
    note({ ns: 'fallback' });
    return choose(variants.filter(v => v.default));
  }

  // Replayed results carry the time of replay, not the time the build ran the engine.
  function restamp(result) {
    const t = Date.now() / 1000, copy = JSON.parse(JSON.stringify(result));
    for (const r of copy.results || []) r.started = t;
    return copy;
  }

  function startJob(tool, params) {
    const run = SNAP.runs[current], id = String(nextId++);
    const job = { id, tool, state: 'running', current: null, steps: [], result: null, error: null,
      plan: tool === 'autodiag' ? SNAP.plan : null };
    jobs[id] = job;
    if (tool === 'autodiag') {
      const final = restamp(run.autodiag), rs = final.results; let i = 0;
      job.current = rs[0] ? rs[0].test_id : null;
      const tick = () => {
        if (i < rs.length) { job.steps.push(rs[i]); i++; job.current = rs[i] ? rs[i].test_id : null; setTimeout(tick, TICK); }
        else { job.result = final; job.state = 'done'; job.current = null; if (run.autodiag_sets_net) setNet(true); }
      };
      setTimeout(tick, TICK);
    } else {
      const variants = run.tools[tool];
      if (!variants) { job.state = 'error'; job.error = `unknown tool '${tool}'`; return id; }
      const v = pick(variants, params); job.current = tool;
      setTimeout(() => {
        if (v.error) { job.state = 'error'; job.error = v.error; }
        else { const res = restamp(v.result); job.steps.push(res.results[0]); job.result = res; job.state = 'done'; if (v.sets_net) setNet(true); }
        job.current = null;
      }, SINGLE);
    }
    return id;
  }

  // Local time with the zone offset, like the device's own reports (the UI shows the first 16 characters).
  function localIso(d) {
    const p = n => String(n).padStart(2, '0'), o = -d.getTimezoneOffset(), a = Math.abs(o);
    return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:${p(d.getSeconds())}${o < 0 ? '-' : '+'}${p(Math.floor(a / 60))}${p(a % 60)}`;
  }
  function buildReport(b) {
    const now = new Date(), pad = n => String(n).padStart(2, '0');
    const stamp = `${now.getFullYear()}${pad(now.getMonth() + 1)}${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}`;
    let id = stamp + '-' + ((b.job || '').replace(/[^A-Za-z0-9]+/g, '').slice(0, 16) || 'nojob'), n = 1;
    while (reports.some(r => r.id === id)) { n++; id = id.replace(/(-r\d+)?$/, `-r${n}`); }
    const rank = { NOT_TESTED: 0, PASS: 1, WARNING: 2, FAIL: 3 };
    const overall = b.overall || b.results.map(r => r.status).reduce((a, s) => rank[s] > rank[a] ? s : a, 'NOT_TESTED');
    const actions = [...((b.diagnosis && b.diagnosis.next_steps) || [])];
    for (const r of b.results) for (const rec of (r.recommendations || [])) if (!actions.includes(rec)) actions.push(rec);
    const dev = SNAP.runs[current].info.device || {};
    return { schema: 'netscope.report/1', id, device: { model: dev.model, serial: dev.serial, hw_rev: dev.hw_rev, firmware: SNAP.version },
      job: b.job || '', technician: b.technician || '', created: now.getTime() / 1000, created_iso: localIso(now),
      test_type: b.test_type || 'Test', overall, provenance: [...new Set(b.results.map(r => r.provenance || 'unknown'))].sort(),
      results: b.results, diagnosis: b.diagnosis || null, notes: b.notes || '', corrective_actions: actions };
  }

  // The same one-row-per-measurement layout the device writes.
  function flatten(prefix, v, out) {
    if (v && typeof v === 'object' && !Array.isArray(v)) { for (const [k, x] of Object.entries(v)) flatten(prefix ? `${prefix}.${k}` : k, x, out); }
    else if (Array.isArray(v) && v.length && v.every(x => x && typeof x === 'object')) v.forEach((x, i) => flatten(`${prefix}[${i}]`, x, out));
    else out.push([prefix, Array.isArray(v) ? JSON.stringify(v) : String(v)]);
  }
  const q = s => /[",\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  function toCsv(rep) {
    const rows = [['report_id', 'job', 'technician', 'datetime', 'device_serial', 'provenance', 'test', 'status', 'summary', 'measurement', 'value']];
    for (const r of rep.results) {
      const head = [rep.id, rep.job, rep.technician, rep.created_iso, rep.device.serial, r.provenance || '', r.title, r.status, r.summary];
      const flat = []; flatten('', r.measurements || {}, flat);
      if (!flat.length) rows.push([...head, '', '']); else flat.forEach(([k, v]) => rows.push([...head, k, v]));
    }
    return rows.map(r => r.map(x => q(String(x ?? ''))).join(',')).join('\n') + '\n';
  }
  window.__nsExport = (id, fmt) => {
    const rep = reports.find(r => r.id === id); if (!rep) return;
    if (fmt === 'pdf') return note({ ns: 'note', text: 'PDF export needs the live demo (python demo/serve.py). JSON and CSV work offline.' });
    const text = fmt === 'csv' ? toCsv(rep) : JSON.stringify(rep, null, 2);
    const a = document.createElement('a');
    a.href = URL.createObjectURL(new Blob([text], { type: fmt === 'csv' ? 'text/csv' : 'application/json' }));
    a.download = `netscope-${id}.${fmt}`; document.body.appendChild(a); a.click(); a.remove();
  };

  window.fetch = async (url, opt = {}) => {
    const u = new URL(url, 'http://netscope.local');
    if (!u.pathname.startsWith('/api/')) return realFetch(url, opt);
    const path = u.pathname.slice(5), method = (opt.method || 'GET').toUpperCase();
    const body = opt.body ? JSON.parse(opt.body) : {};
    if (path === 'info') return json({ ...SNAP.runs[current].info, time: Date.now() / 1000 });
    if (path === 'tools') return json(SNAP.tools);
    if (path === 'sim/scenarios') return json({ current, scenarios: SNAP.scenarios });
    if (path === 'sim/scenario' && method === 'POST') {
      if (!SNAP.runs[body.id]) return json({ error: `unknown scenario ${body.id}` }, 400);
      current = P.__nsScenario = body.id; setNet(false); return json({ current });
    }
    if (path === 'jobs' && method === 'POST') {
      if (body.tool !== 'autodiag' && !SNAP.runs[current].tools[body.tool]) return json({ error: `unknown tool '${body.tool}'` }, 400);
      return json({ id: startJob(body.tool, body.params) });
    }
    if (path.startsWith('jobs/')) { const j = jobs[path.slice(5)]; return j ? json(j) : json({ error: 'no such job' }, 404); }
    if (path === 'assistant') return json({ local: body.diagnosis || null, cloud: null, cloud_error: 'not available in the offline demo' });
    if (path === 'reports' && method === 'GET') {
      return json([...reports].reverse().map(r => Object.fromEntries(['id', 'job', 'technician', 'created_iso', 'test_type', 'overall', 'provenance'].map(k => [k, r[k]]))));
    }
    if (path === 'reports' && method === 'POST') {
      if (!(body.results || []).length) return json({ error: 'a report needs at least one result' }, 400);
      const rep = buildReport(body); reports.push(rep); return json(rep, 201);
    }
    if (path.startsWith('reports/')) {
      const id = path.slice(8), i = reports.findIndex(r => r.id === id);
      if (method === 'DELETE') { if (i >= 0) reports.splice(i, 1); return json({ ok: true }); }
      return i >= 0 ? json(reports[i]) : json({ error: 'no such report' }, 404);
    }
    return json({ error: 'not found' }, 404);
  };
})();
