// NetScope X2 concept demo: what the X2 page adds to the X1 shell (demo/web/shell.js, loaded first).
//
// shell.js drives the device: screen, keys, LEDs, situations, tour.  This file adds
//   - the Device / 3D model tabs; the 3D viewer is the project's one-file viewer, unpacked on first use;
//   - the top end strip (the ports) and a jump from a port to its place in the 3D model;
//   - a sketch of how a VFL key could behave.  The VFL is proposed, not designed: this animation is not a
//     working laser, and there is no VFL screen in the UI.
(() => {
  'use strict';
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const X2 = window.NS_X2 || { ports: [] };
  const stage = $('#stage'), device = $('#device'), frame3d = $('#v3d'), msg3d = $('#v3d-msg');
  const note = text => window.postMessage({ ns: 'note', text }, '*');   // shell.js shows it as a toast

  // ------------------------------------------------------------ tabs
  let tab = 'device';
  function showTab(name) {
    tab = name;
    stage.classList.toggle('is-3d', name === '3d');
    $('main').classList.toggle('is-3d', name === '3d');
    $('#view3d').hidden = name !== '3d';
    $('#tab-device').setAttribute('aria-selected', String(name === 'device'));
    $('#tab-3d').setAttribute('aria-selected', String(name === '3d'));
    if (name === '3d') loadViewer().catch(() => {});
    else window.dispatchEvent(new Event('resize'));   // shell.js refits the device
  }
  $('#tab-device').addEventListener('click', () => showTab('device'));
  $('#tab-3d').addEventListener('click', () => showTab('3d'));
  $('#tour').addEventListener('click', () => showTab('device'));
  $('#scenarios').addEventListener('click', e => { if (e.target.closest('.sc')) showTab('device'); });

  // ------------------------------------------------------------ the 3D viewer
  // The page carries the committed viewer (mechanical/viewer/netscope-x2-viewer.html), gzipped and base64
  // encoded; it is unpacked the first time the tab is opened and shown in the frame.
  let viewer = null;
  function loadViewer() {
    if (viewer) return viewer;
    viewer = new Promise((resolve, reject) => {
      (async () => {
        if (typeof DecompressionStream === 'undefined') throw new Error('this browser cannot unpack it');
        const b64 = $('#viewer-gz').textContent.trim();
        const bin = Uint8Array.from(atob(b64), c => c.charCodeAt(0));
        const text = await new Response(new Blob([bin]).stream().pipeThrough(new DecompressionStream('gzip'))).text();
        frame3d.addEventListener('load', async () => {
          const t0 = performance.now();
          while (!(frame3d.contentWindow.nsViewer && frame3d.contentWindow.nsViewer.ready)) {
            if (performance.now() - t0 > 90000) return reject(new Error('the model did not finish loading'));
            await new Promise(r => setTimeout(r, 120));
          }
          msg3d.hidden = true;
          resolve(frame3d.contentWindow);
        }, { once: true });
        frame3d.srcdoc = text;
      })().catch(reject);
    });
    viewer.catch(e => {
      msg3d.hidden = false;
      msg3d.textContent = `Could not open the 3D model in this page (${e.message}). The same model is in the package as netscope-x2-viewer.html.`;
    });
    return viewer;
  }

  async function openPort(key) {
    showTab('3d');
    const w = await loadViewer();
    const spin = w.document.getElementById('spin');
    if (spin) spin.checked = false;
    w.nsViewer.controls.autoRotate = false;
    w.nsViewer.select(key, true);
  }

  // ------------------------------------------------------------ top end strip
  const info = $('#port-info'), go3d = $('#port-3d');
  function selectPort(key) {
    const p = X2.ports.find(q => q.key === key);
    $$('.topend .port').forEach(g => g.classList.toggle('sel', g.dataset.key === key));
    info.replaceChildren();
    if (!p) { go3d.hidden = true; return; }
    const b = document.createElement('b'); b.textContent = p.title;
    const tag = document.createElement('span'); tag.className = 'tag'; tag.textContent = p.status;
    const d = document.createElement('div'); d.append(tag, b);
    const t = document.createElement('div'); t.textContent = p.detail;
    info.append(d, t);
    go3d.hidden = false; go3d.dataset.key = key;
  }
  $$('.topend .port').forEach(g => {
    g.addEventListener('click', () => selectPort(g.dataset.key));
    g.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); selectPort(g.dataset.key); } });
  });
  go3d.addEventListener('click', () => openPort(go3d.dataset.key));

  // ------------------------------------------------------------ VFL (concept sketch)
  const LABEL = ['VFL: off', 'VFL: steady (concept)', 'VFL: blinking (concept)'];
  let vfl = 0, told = false;
  function setVfl(n) {
    vfl = n % 3;
    const btn = $('#vfl-btn');
    btn.textContent = LABEL[vfl]; btn.setAttribute('aria-pressed', String(vfl > 0));
    $('.key.vfl').classList.toggle('on', vfl > 0);
    device.classList.toggle('vfl-on', vfl > 0); device.classList.toggle('vfl-blink', vfl === 2);
    const strip = $('.topend');
    strip.classList.toggle('vfl-on', vfl > 0); strip.classList.toggle('vfl-blink', vfl === 2);
    if (vfl > 0 && !told) {
      told = true;
      note('VFL is a concept sketch: no laser module, class, driver, arming or safety design exists yet, and there is no VFL screen in the UI.');
    }
  }
  $('#vfl-btn').addEventListener('click', () => setVfl(vfl + 1));
  $('.key.vfl').addEventListener('mousedown', e => e.preventDefault());   // keep keyboard focus on the screen, like the other keys
  $('.key.vfl').addEventListener('click', () => setVfl(vfl + 1));

  // ------------------------------------------------------------ X1 size on top
  $('#cmp').addEventListener('change', e => device.classList.toggle('show-x1', e.target.checked));

  // ------------------------------------------------------------ boot
  const want = (location.hash.match(/^#(3d|device)$/) || [])[1] || new URLSearchParams(location.search).get('tab');
  if (want === '3d') showTab('3d');
  window.nsX2 = { showTab, openPort, selectPort, setVfl, loadViewer, tab: () => tab, vfl: () => vfl };   // for tests and screenshots
})();
