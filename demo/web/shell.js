// NetScope X1 interactive demo shell.
//
// The device screen is the project's real touch UI in an iframe.  This file
// only adds the housing around it: working keys, status LEDs, a situation
// picker and a guided tour.  It talks to the engine through the screen's own
// fetch(), so it behaves the same against the live simulator server and
// against the offline copy (see demo/build_static.py).
(() => {
  'use strict';
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const sleep = ms => new Promise(r => setTimeout(r, ms));
  const STATIC = !!window.NS_STATIC;
  const bare = new URLSearchParams(location.search).has('bare');
  if (bare) document.body.classList.add('bare');

  // The X1 numbers are the defaults; the X2 concept page (demo/x2/) sets window.NS_DEVICE before this runs.
  // w, h: outer size of the device with its bumper (mm); aw: width of the active display area (mm); uiw: UI width in px.
  const DEV = Object.assign({ w: 114, h: 218, aw: 62.1, uiw: 720 }, window.NS_DEVICE || {});
  const frame = $('#screen'), device = $('#device'), active = $('#active');
  const W = () => frame.contentWindow, D = () => frame.contentDocument;
  const ui = sel => { try { return D().querySelector(sel); } catch { return null; } };
  async function until(fn, ms = 10000, step = 70) {
    const t0 = performance.now();
    for (;;) {
      let v = null; try { v = fn(); } catch { /* page still loading */ }
      if (v) return v;
      if (performance.now() - t0 > ms) return null;
      await sleep(step);
    }
  }

  // ------------------------------------------------------------ size
  function fit() {
    const st = $('#stage').getBoundingClientRect();
    const padY = bare ? 24 : 30, capH = bare ? 0 : 60;
    const mm = Math.max(1.3, Math.min((st.height - 2 * padY - capH) / DEV.h, (st.width - 40) / DEV.w, 7));
    device.style.setProperty('--mm', mm + 'px');
    device.style.setProperty('--s', String(DEV.aw * mm / DEV.uiw));
  }
  addEventListener('resize', fit); fit();

  // ------------------------------------------------------------ keys
  let screenOn = true;
  function flash(key) {
    const el = $(`.key[data-key="${key}"]`);
    if (!el) return;
    el.classList.add('pressed'); setTimeout(() => el.classList.remove('pressed'), 130);
  }
  function sendKey(key) {
    const d = D(), w = W();
    if (!d || !screenOn) return;
    if (key === 'Enter') {                       // OK activates whatever has focus
      const a = d.activeElement;
      if (a && a.tagName === 'BUTTON') a.click();
      else if (a && a.tagName === 'INPUT') a.dispatchEvent(new w.MouseEvent('dblclick', { bubbles: true }));
      return;
    }
    d.dispatchEvent(new w.KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }));
  }
  function press(key) { flash(key); sendKey(key); }
  // A tap on a key must not take keyboard focus away from the screen, or OK would have nothing to activate.
  $$('.key').forEach(b => b.addEventListener('mousedown', e => e.preventDefault()));
  $$('.key[data-key]').forEach(b => b.addEventListener('click', () => press(b.dataset.key)));
  addEventListener('keydown', e => {
    const t = e.target;
    if (t && t.closest && t.closest('#panel') && /^(BUTTON|INPUT|A)$/.test(t.tagName)) return;
    if (!['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', 'Enter', 'Escape', 'F1', 'F2'].includes(e.key)) return;
    e.preventDefault(); press(e.key);
  });
  $('#power').addEventListener('click', () => {
    screenOn = !screenOn;
    active.classList.toggle('is-off', !screenOn);
    updateLeds();
  });

  // ------------------------------------------------------------ LEDs and readout
  const led = { link: false, poe: false, res: null };
  function updateLeds() {
    const on = { pwr: screenOn, link: screenOn && led.link, poe: screenOn && led.poe, res: screenOn && !!led.res };
    $$('.led').forEach(el => {
      const k = el.dataset.led;
      el.classList.toggle('on', !!on[k]);
      for (const c of ['PASS', 'FAIL', 'WARNING']) el.classList.toggle(c, k === 'res' && led.res === c);
    });
  }
  let jobSerial = 0;
  const seen = new Set();
  function onJob(job) {
    if (job.state !== 'done' && job.state !== 'error') return;
    if (seen.has(job.id)) return;
    seen.add(job.id); jobSerial++;
    const last = $('#last');
    if (job.state === 'error') { last.className = 'last'; last.innerHTML = `<span class="chip FAIL">ERROR</span><span class="why">${esc(job.error)}</span>`; return; }
    const res = job.result, all = res.results || [];
    const link = all.find(r => r.test_id === 'link'), poe = all.find(r => r.test_id === 'poe');
    if (link) led.link = !!(link.measurements && link.measurements.up);
    if (poe) led.poe = !!(poe.measurements && poe.measurements.kind && poe.measurements.kind !== 'none');
    led.res = res.overall in { PASS: 1, FAIL: 1, WARNING: 1 } ? res.overall : null;
    updateLeds();
    const d = res.diagnosis;
    const why = (d && d.headline) || (all[0] && all[0].summary) || '';
    last.className = 'last';
    last.innerHTML = `<span class="chip ${esc(res.overall)}">${esc(String(res.overall).replace('_', ' '))}</span><b>${esc(job.tool === 'autodiag' ? 'Auto Diagnose' : all[0] ? all[0].title : job.tool)}</b><span class="why">${esc(why)}</span>`;
  }
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

  function toast(msg, ms = 6500) {
    const t = $('#toast'); t.textContent = msg; t.hidden = false;
    clearTimeout(toast.t); toast.t = setTimeout(() => { t.hidden = true; }, ms);
  }
  addEventListener('message', e => {
    if (e.data && e.data.ns === 'fallback') toast('Offline demo: that value was not pre-computed, so the stored default result is shown. Run demo/serve.py to compute any value.');
    if (e.data && e.data.ns === 'note') toast(e.data.text);
  });

  // ------------------------------------------------------------ screen lifecycle
  frame.addEventListener('load', () => {
    seen.clear(); led.link = led.poe = false; led.res = null; updateLeds();
    const w = W(), orig = w.fetch.bind(w);
    w.fetch = (u, o) => orig(u, o).then(r => {
      if (/\/api\/jobs\/\d+/.test(String(u))) r.clone().json().then(onJob).catch(() => {});
      return r;
    });
    w.addEventListener('keydown', e => flash(e.key), true);   // light the key when the real keyboard is used on the screen
  });
  const sapi = (path, body) => W().fetch('/api/' + path, body === undefined ? {} :
    { method: 'POST', headers: { 'content-type': 'application/json' }, body: JSON.stringify(body) }).then(r => r.json());
  const screenReady = () => until(() => D() && D().readyState === 'complete' && ui('#view .row, #view h1'), 12000);
  function reloadScreen() {
    return new Promise(res => {
      frame.addEventListener('load', () => res(), { once: true });
      try { W().location.reload(); } catch { frame.src = frame.src; }
    });
  }

  // What each situation is mainly for: which function to open after it is chosen.
  const GROUPS = [
    ['Healthy', ['healthy', 'rt1_pass']],
    ['Cable faults', ['open_pair', 'short', 'reversed', 'split', 'two_pair_100']],
    ['Link', ['no_link', 'duplex']],
    ['Network', ['no_dhcp', 'gateway_down', 'dns_fail', 'no_internet']],
    ['PoE', ['passive_poe', 'poe_denied', 'poe_bt', 'poe_sag']],
    ['Fiber', ['fiber_dirty', 'fiber_no_light', 'fiber_mismatch', 'fiber_empty']],
  ];
  const OPENS = { rt1_pass: 'cable', open_pair: 'cable', short: 'cable', reversed: 'cable', split: 'cable', two_pair_100: 'cable',
    passive_poe: 'poe', poe_denied: 'poe', poe_bt: 'poe', poe_sag: 'poe',
    fiber_dirty: 'fiber', fiber_no_light: 'fiber', fiber_mismatch: 'fiber', fiber_empty: 'fiber' };
  const FN = { auto: ['Auto Diagnose', 'auto'], cable: ['Cable Test', 'tool:cable'], poe: ['PoE Analyzer', 'poe'], net: ['Network', 'network'],
    fiber: ['Fiber Test', 'tool:fiber'], speed: ['Speed Test', 'speedtest'], wifi: ['Wi-Fi Analyzer', 'wifi'], disc: ['Device Discovery', 'discovery'],
    reports: ['Test Reports', 'reports'], settings: ['Settings', 'settings'] };
  let titles = {}, current = null, token = 0;

  async function loadScenarios() {
    const data = await sapi('sim/scenarios');
    current = data.current; titles = Object.fromEntries(data.scenarios.map(s => [s.id, s.title]));
    TOUR = TOUR.filter(t => titles[t.sc]); renderSteps();      // a model without a fiber port has no fiber step
    const known = new Set(GROUPS.flatMap(g => g[1]));
    const groups = [...GROUPS, ['Other', data.scenarios.map(s => s.id).filter(i => !known.has(i))]].filter(g => g[1].some(i => titles[i]));
    $('#scenarios').innerHTML = groups.map(([name, ids]) => `<div class="group">${esc(name)}</div>` +
      ids.filter(i => titles[i]).map(i => `<button class="sc${i === current ? ' active' : ''}" data-sc="${i}"><span class="t">${esc(titles[i])}</span><span class="o">${esc(FN[OPENS[i] || 'auto'][0])}</span></button>`).join('')).join('');
    $$('#scenarios .sc').forEach(b => b.addEventListener('click', () => { stopTour(); applyScenario(b.dataset.sc, OPENS[b.dataset.sc] || 'auto'); }));
  }
  function markActive() { $$('#scenarios .sc').forEach(b => b.classList.toggle('active', b.dataset.sc === current)); }

  // `my` is the caller's token: the tour passes its own so that its steps do not cancel themselves;
  // anything else gets a fresh one, which cancels whatever was in flight.
  async function applyScenario(id, fn, my = ++token) {
    if (id && id !== current) {
      await sapi('sim/scenario', { id }); current = id; markActive();
      await reloadScreen(); await screenReady();
    } else {
      press('F1'); await sleep(150);
    }
    if (my !== token) return;
    if (fn) await openFunction(fn, my);
  }

  // Drive the screen the way a finger would: tap tiles, wait for results.
  async function waitJob(ms = 20000) { const s = jobSerial; return until(() => jobSerial > s, ms, 90); }
  // A technician gets an address before a network test; the demo does it for them, the same way the
  // simulator's own DHCP tool would.
  async function leaseAddress() {
    const { id } = await sapi('jobs', { tool: 'dhcp', params: {} });
    for (let i = 0; i < 60; i++) { const j = await sapi('jobs/' + id); if (j.state !== 'running') return; await sleep(100); }
  }
  async function openFunction(fn, my) {
    const [, go] = FN[fn];
    if (fn === 'speed') await leaseAddress();
    press('F1'); await sleep(120);
    const tile = await until(() => ui(`[data-go="${go}"]`), 6000); if (!tile) return;
    const before = jobSerial;
    tile.click();
    if (fn === 'cable' || fn === 'speed') { const run = await until(() => ui('#run'), 5000); if (run) run.click(); }
    if (['auto', 'cable', 'poe', 'fiber', 'speed', 'wifi', 'disc'].includes(fn)) {
      await until(() => jobSerial > before || my !== token, 25000, 90);
    }
  }

  // ------------------------------------------------------------ guided tour
  let TOUR = [
    { sc: 'healthy', fn: 'auto', say: '<b>Auto Diagnose</b> runs the whole chain, cable to internet, and says what is wrong in plain words.', hold: 4200 },
    { sc: 'open_pair', fn: 'cable', say: '<b>Cable Test</b>: the wiremap shows each pair. Here a pair is open, with the distance to the fault.', hold: 4800 },
    { sc: 'short', fn: 'cable', say: 'A <b>short</b> between conductors is drawn on the wiremap too.', hold: 4200 },
    { sc: 'poe_bt', fn: 'poe', say: '<b>PoE Analyzer</b> identifies the power source, class and voltage before you plug anything in.', hold: 4500 },
    { sc: 'fiber_dirty', fn: 'fiber', say: '<b>Fiber Test</b> reads the SFP+ module and the light level, and flags a dirty connector.', hold: 4500 },
    { sc: 'dns_fail', fn: 'auto', say: 'A network fault: the chain passes up to DNS, then <b>stops at the cause</b>.', hold: 4800 },
    { sc: 'two_pair_100', fn: 'speed', say: '<b>Speed Test</b>: internet latency, download and upload (and iperf3 to a LAN server if you enter one). Only two pairs work here, so the link tops out near 100 Mb/s, and the result says so.', hold: 5200 },
    { sc: 'healthy', fn: 'wifi', say: '<b>Wi-Fi Analyzer</b>: networks, channels and signal.', hold: 4200 },
    { sc: 'healthy', fn: 'disc', say: '<b>Device Discovery</b>: the switch port, VLAN and neighbours.', hold: 4200 },
    { sc: 'healthy', fn: 'auto', save: true, say: '<b>Reports</b>: save the run with a work-order number, then export it.', hold: 5200 },
  ];
  let touring = false;
  const setCaption = html => { $('#caption').innerHTML = html; };
  const defaultCaption = 'Tap the screen, press the keys on the device, or use your keyboard.';
  setCaption(defaultCaption);
  const renderSteps = () => { $('#steps').innerHTML = TOUR.map(t => `<li>${esc((FN[t.fn] || [t.fn])[0])}${t.save ? ' and save a report' : ''}<span class="dim"> - ${esc(t.sc.replace(/_/g, ' '))}</span></li>`).join(''); };
  renderSteps();

  async function saveReport(my) {
    const ctx = await until(() => { const b = ui('#k-ctx'); return b && !b.hidden && b; }, 5000); if (!ctx) return;
    ctx.click();
    const job = await until(() => ui('#job'), 5000); if (!job) return;
    await sleep(500);
    const set = (sel, v) => { const e = ui(sel); if (e) { e.value = v; e.dispatchEvent(new (W().Event)('input', { bubbles: true })); } };
    set('#job', 'WO-123456 (demo)'); set('#tech', 'Demo technician'); set('#notes', 'Simulated run, not a field result');
    await sleep(900);
    if (my !== token) return;
    const go = ui('#do'); if (go) go.click();
    await until(() => ui('[data-x]'), 6000);
  }
  async function playTour() {
    if (touring) return;
    touring = true; const my = ++token;
    $('#tour').hidden = true; $('#stop').hidden = false;
    const items = $$('#steps li'); items.forEach(li => li.className = '');
    for (let i = 0; i < TOUR.length && touring && my === token; i++) {
      const s = TOUR[i]; items[i].className = 'now';
      setCaption(`${s.say}<br><span class="dim">Situation: ${esc(titles[s.sc] || s.sc)}</span>`);
      await applyScenario(s.sc, s.fn, my);
      if (!touring || my !== token) break;
      if (s.save) await saveReport(my);
      await sleep(s.hold);
      items[i].className = 'done';
    }
    if (touring && my === token) { setCaption('Tour finished. It is your turn: pick a situation on the right, or tap the screen.'); }
    endTour();
  }
  function endTour() { touring = false; $('#tour').hidden = false; $('#stop').hidden = true; }
  function stopTour() { if (!touring) return; touring = false; token++; endTour(); setCaption(defaultCaption); $$('#steps li').forEach(li => li.className = ''); }
  $('#tour').addEventListener('click', playTour);
  $('#stop').addEventListener('click', stopTour);

  // ------------------------------------------------------------ boot
  $('#mode').textContent = STATIC
    ? 'Offline copy: results were pre-computed by the real engine for each situation'
    : 'Live: the real engine and simulator are running on this machine';
  if (window.NS_BUILD) $('#build').textContent = window.NS_BUILD;
  (async () => {
    await screenReady();
    try { await loadScenarios(); } catch (e) { toast('Could not reach the simulator: ' + e.message); }
    if (new URLSearchParams(location.search).has('tour')) playTour();
  })();
  window.nsDemo = { press, applyScenario, openFunction, playTour, stopTour, sapi, screenReady, saveReport: () => saveReport(token) };   // for tests and screenshots
})();
