// Loads demo/web/static-api.js against a snapshot in a bare VM context and replays every
// recorded tool run through the shim's fetch(), the way the touch UI would.
// usage: node demo_shim_harness.js <static-api.js> <snapshot.json>   (prints one JSON line)
const vm = require('vm'), fs = require('fs');
const [, , shimPath, snapPath] = process.argv;
const SNAP = JSON.parse(fs.readFileSync(snapPath, 'utf8'));
const notes = [];
const win = { __NS_SNAP__: SNAP, __NS_TICK_MS: 1, setTimeout, Response, URL,
  fetch: async () => { throw new Error('no network in this test'); }, postMessage: m => notes.push(m) };
win.window = win; win.parent = win;
vm.createContext(win);
vm.runInContext(fs.readFileSync(shimPath, 'utf8'), win);
const call = async (path, body, method) => {
  const r = await win.fetch('/api/' + path, body === undefined ? { method: method || 'GET' }
    : { method: method || 'POST', body: JSON.stringify(body) });
  return r.json();
};
const sleep = ms => new Promise(r => setTimeout(r, ms));
const poll = async id => { for (let i = 0; i < 400; i++) { const j = await call('jobs/' + id); if (j.state !== 'running') return j; await sleep(2); } throw new Error('job never finished'); };
(async () => {
  const bad = []; let checked = 0;
  const strip = x => JSON.stringify(x, (k, v) => k === 'started' ? undefined : v);   // replay re-stamps `started`
  const same = (j, v) => strip([j.state, j.error ?? null, j.result ?? null]) ===
    strip(v.error ? ['error', v.error, null] : ['done', null, v.result]);
  for (const sid of Object.keys(SNAP.runs)) {
    await call('sim/scenario', { id: sid });                  // also clears the port's IP configuration
    const info = await call('info');
    if (info.provenance !== 'simulated') bad.push(`${sid}: provenance ${info.provenance}`);
    const run = async (tid, v) => {
      const params = Object.fromEntries(JSON.parse(v.key));
      if (SNAP.tools.find(t => t.id === tid).disruptive) params.authorized = true;
      const { id } = await call('jobs', { tool: tid, params });
      const j = await poll(id); checked++;
      if (!same(j, v)) bad.push(`${sid}/${tid}${v.key} net=${v.net}`);
    };
    const all = Object.entries(SNAP.runs[sid].tools).flatMap(([tid, vs]) => vs.map(v => [tid, v]));
    // 1) port not configured: entries valid before a lease (those that do not themselves configure it)
    for (const [tid, v] of all) if (v.net !== true && !v.sets_net) await run(tid, v);
    // 2) a tool that configures the port, then the entries that only hold once it is configured
    for (const [tid, v] of all) if (v.sets_net) await run(tid, v);
    for (const [tid, v] of all) if (v.net === true) await run(tid, v);
    // 3) Auto Diagnose, steps arriving one by one
    const { id } = await call('jobs', { tool: 'autodiag', params: {} });
    const j = await poll(id); checked++;
    if (strip(j.result) !== strip(SNAP.runs[sid].autodiag) || j.steps.length !== SNAP.runs[sid].autodiag.results.length) bad.push(`${sid}/autodiag`);
  }
  // reports: save, list, load, delete
  const rep = await call('reports', { job: 'WO 1', technician: 't', notes: '', test_type: 'x', results: SNAP.runs.healthy.autodiag.results });
  const list = await call('reports'); const got = await call('reports/' + rep.id);
  await call('reports/' + rep.id, undefined, 'DELETE');
  const after = await call('reports');
  console.log(JSON.stringify({ checked, bad, fallbacks: notes.filter(n => n.ns === 'fallback').length,
    report: { id: rep.id, listed: list.length, loaded: got.id === rep.id, deleted: after.length === 0, overall: rep.overall } }));
})().catch(e => { console.log(JSON.stringify({ crash: String(e && e.stack || e) })); process.exit(1); });
