// NetScope X1 / X2 viewer: loads the assembled GLB embedded in the page and lets you look at every port.
// Positions are CAD coordinates (front = +Z, Y along the length). The GLB root node carries the Z-up to Y-up
// rotation, so anything added to a CAD group node uses CAD coordinates directly.
import * as THREE from 'three';
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js';
import { RoomEnvironment } from 'three/examples/jsm/environments/RoomEnvironment.js';

const CFG = JSON.parse(document.getElementById('cfg').textContent);
const $ = (s, r = document) => r.querySelector(s);
const stage = $('#stage');

const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
renderer.outputColorSpace = THREE.SRGBColorSpace;
renderer.toneMapping = THREE.ACESFilmicToneMapping;
stage.insertBefore(renderer.domElement, stage.firstChild);

const scene = new THREE.Scene();
const camera = new THREE.PerspectiveCamera(28, 1, 5, 4000);
const controls = new OrbitControls(camera, renderer.domElement);
controls.enableDamping = true; controls.dampingFactor = 0.08;
controls.minDistance = 60; controls.maxDistance = 1600;
controls.autoRotate = true; controls.autoRotateSpeed = 1.4;
controls.minPolarAngle = 0.0005; controls.maxPolarAngle = Math.PI - 0.0005;

const pmrem = new THREE.PMREMGenerator(renderer);
scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
const sun = new THREE.DirectionalLight(0xffffff, 1.4); sun.position.set(160, 320, 140); scene.add(sun);

const V = (x, y, z) => new THREE.Vector3(x, y, z);
const cadToWorld = (x, y, z) => V(x, z, -y);             // what the GLB root rotation does

// ---- views (world space: Y up, device lies screen-up, top end towards -Z)
// S is 1 for the X1 (108 x 212 mm): the camera distances below were set for that size and grow with the device.
const S = Math.max(CFG.dims.W / 108, CFG.dims.H / 212);
const YE = CFG.dims.H / 2 - 6;
const endDir = (face) => face === 'top' ? V(0, 0.48, -0.88) : V(0, 0.48, 0.88);
const VIEWS = {
  iso: { t: V(0, 0, 0), p: V(250 * S, 230 * S, 330 * S) },
  top: { t: cadToWorld(0, YE, 0), p: cadToWorld(0, YE, 0).add(endDir('top').multiplyScalar(340 * S)) },
  bottom: { t: cadToWorld(0, -YE, 0), p: cadToWorld(0, -YE, 0).add(endDir('bottom').multiplyScalar(340 * S)) },
  front: { t: V(0, 0, 0), p: V(0, 560 * S, 1) },
  back: { t: V(0, 0, 0), p: V(0, -560 * S, -1) },
};
camera.position.copy(VIEWS.iso.p); controls.target.copy(VIEWS.iso.t); controls.update();

let fly = null;
function flyTo(t, p, ms = 900) {
  controls.autoRotate = false; $('#spin').checked = false;
  fly = { t0: performance.now(), ms, p0: camera.position.clone(), t0v: controls.target.clone(), p1: p.clone(), t1: t.clone() };
}
const ease = (k) => k < 0.5 ? 4 * k * k * k : 1 - Math.pow(-2 * k + 2, 3) / 2;

// ---- model
const nodes = {};
const meshes = [];
let root = null;
const XRAY_GROUPS = new Set(['front_shell', 'rear_shell', 'bumper', 'battery_door']);

function groupOf(o) { for (let n = o; n; n = n.parent) if (CFG.explode[n.name] !== undefined) return n.name; return null; }

const screenMat = new THREE.MeshBasicMaterial({ color: 0x05070a, toneMapped: false });
const textures = {};
const labels = [];
const frames = {};
let selected = null;

function build(gltf) {
  scene.add(gltf.scene);
  root = gltf.scene.getObjectByName('netscope_' + CFG.name);
  for (const g of CFG.order) nodes[g] = root.getObjectByName(g);
  gltf.scene.traverse((o) => {
    if (!o.isMesh) return;
    o.material = o.material.clone();
    const m = o.material;
    m.metalness = 0.18; m.roughness = 0.5; m.envMapIntensity = 0.9; m.side = THREE.DoubleSide;
    o.userData.group = groupOf(o);
    meshes.push(o);
  });

  // the touch UI on the display
  const s = CFG.screen;                                   // null on the X0, which has no display
  if (s) {
    const screen = new THREE.Mesh(new THREE.PlaneGeometry(s.x1 - s.x0, s.y1 - s.y0), screenMat);
    screen.position.set((s.x0 + s.x1) / 2, (s.y0 + s.y1) / 2, s.z + 0.03);
    nodes.display.add(screen);
  }

  // soft contact shadow, so the device does not float
  const c = document.createElement('canvas'); c.width = c.height = 256;
  const g = c.getContext('2d'); const rg = g.createRadialGradient(128, 128, 20, 128, 128, 126);
  rg.addColorStop(0, 'rgba(20,30,40,0.55)'); rg.addColorStop(1, 'rgba(20,30,40,0)');
  g.fillStyle = rg; g.fillRect(0, 0, 256, 256);
  const shadow = new THREE.Mesh(new THREE.PlaneGeometry(CFG.dims.W + 90, CFG.dims.H + 90),
    new THREE.MeshBasicMaterial({ map: new THREE.CanvasTexture(c), transparent: true, depthWrite: false }));
  shadow.rotation.x = -Math.PI / 2; shadow.position.y = -CFG.dims.D / 2 - 0.6; shadow.renderOrder = -1;
  scene.add(shadow); build.shadow = shadow;

  // outlines and label anchors, parented to the node they move with
  const frameMat = new THREE.MeshBasicMaterial({ color: 0xee4d14, side: THREE.DoubleSide, transparent: true,
    polygonOffset: true, polygonOffsetFactor: -4, polygonOffsetUnits: -4 });
  for (const p of CFG.ports) {
    const y = (p.face === 'top' ? 1 : -1) * (CFG.dims.H / 2);
    const f = new THREE.Mesh(p.shape === 'round' ? ringGeom(p.w) : frameGeom(p.w, p.h), frameMat.clone());
    f.rotation.x = p.face === 'top' ? -Math.PI / 2 : Math.PI / 2;
    f.position.set(p.x, y + (p.face === 'top' ? 0.15 : -0.15), p.z);
    nodes.rear_shell.add(f); frames[p.key] = f;
    addLabel({ kind: 'port', key: p.key, text: p.short, node: nodes.rear_shell, pos: [p.x, y, p.z], normal: [0, p.face === 'top' ? 1 : -1, 0],
      dy: (p.face === 'top' ? -1 : 1) * (46 + 34 * p.row), dx: p.dx * 3 });
  }
  for (const f of CFG.features) {
    addLabel({ kind: 'feat', key: f.text, text: f.short, node: nodes[f.node], pos: f.at, normal: [0, 0, f.face === 'front' ? 1 : -1], dy: f.dy || 0, dx: 0, face: f.face });
  }
  applyState();
  $('#loading').remove();
  window.nsViewer.ready = true;
}

function ringGeom(d, t = 0.6) {                      // round opening (the X2's VFL port)
  const sh = new THREE.Shape(); sh.absarc(0, 0, d / 2 + t, 0, Math.PI * 2, false);
  const hole = new THREE.Path(); hole.absarc(0, 0, d / 2, 0, Math.PI * 2, true);
  sh.holes.push(hole);
  return new THREE.ShapeGeometry(sh, 48);
}

function frameGeom(w, h, t = 0.6) {
  const sh = new THREE.Shape();
  sh.moveTo(-w / 2 - t, -h / 2 - t); sh.lineTo(w / 2 + t, -h / 2 - t); sh.lineTo(w / 2 + t, h / 2 + t); sh.lineTo(-w / 2 - t, h / 2 + t); sh.closePath();
  const hole = new THREE.Path();
  hole.moveTo(-w / 2, -h / 2); hole.lineTo(-w / 2, h / 2); hole.lineTo(w / 2, h / 2); hole.lineTo(w / 2, -h / 2); hole.closePath();
  sh.holes.push(hole);
  return new THREE.ShapeGeometry(sh);
}

// ---- labels (DOM pills with a leader line, shown only while their face looks at the camera)
const leaders = $('#leaders'), labelBox = $('#labels');
function addLabel(o) {
  const anchor = new THREE.Object3D(); anchor.position.set(...o.pos); o.node.add(anchor);
  const el = document.createElement('button'); el.className = 'pill' + (o.kind === 'feat' ? ' feat' : ''); el.textContent = o.text; el.type = 'button';
  el.title = o.kind === 'port' ? 'Show this port' : o.key;
  const ln = document.createElementNS('http://www.w3.org/2000/svg', 'line');
  labelBox.appendChild(el); leaders.appendChild(ln);
  const L = { ...o, anchor, el, ln, normal: new THREE.Vector3(...o.normal) };
  if (o.kind === 'port') el.addEventListener('click', () => select(o.key, true));
  labels.push(L);
}

const tmp = V(0, 0, 0), toCam = V(0, 0, 0), nrm = V(0, 0, 0), ndc = V(0, 0, 0);
function updateLabels() {
  const w = stage.clientWidth, h = stage.clientHeight;
  const showPorts = $('#lab').checked, showFeat = $('#feat').checked;
  for (const L of labels) {
    L.anchor.getWorldPosition(tmp);
    toCam.copy(camera.position).sub(tmp).normalize();
    nrm.copy(L.normal).transformDirection(L.anchor.matrixWorld);
    ndc.copy(tmp).project(camera);
    const on = (L.kind === 'port' ? showPorts : showFeat) && nrm.dot(toCam) > 0.22 && ndc.z < 1;
    L.el.style.display = on ? '' : 'none'; L.ln.style.display = on ? '' : 'none';
    if (!on) continue;
    const px = (ndc.x * 0.5 + 0.5) * w, py = (-ndc.y * 0.5 + 0.5) * h;
    let dx = L.dx, dy = L.dy;
    if (L.kind === 'feat') dx = (px < w / 2 ? -1 : 1) * 96;
    const lx = px + dx, ly = py + dy;
    L.el.style.transform = `translate(${lx}px,${ly}px) translate(-50%,-50%)`;
    L.ln.setAttribute('x1', px); L.ln.setAttribute('y1', py); L.ln.setAttribute('x2', lx); L.ln.setAttribute('y2', ly);
  }
}

// ---- state: selection, explode, x-ray, screen
function select(key, fly_) {
  selected = key;
  for (const b of document.querySelectorAll('#portlist button')) b.classList.toggle('sel', b.dataset.key === key);
  for (const L of labels) L.el.classList.toggle('sel', L.kind === 'port' && L.key === key);
  const p = CFG.ports.find((q) => q.key === key);
  const d = $('#detail');
  d.replaceChildren();
  if (p) {
    const h = document.createElement('p'); h.innerHTML = `<b></b>`; h.firstChild.textContent = p.title; d.appendChild(h);
    const t = document.createElement('p'); t.textContent = p.detail; d.appendChild(t);
    const s = document.createElement('p'); const tag = document.createElement('span'); tag.className = 'tag'; tag.textContent = p.status;
    s.appendChild(tag); s.append(`Opening in the model: ${p.w.toFixed(1)} x ${p.h.toFixed(1)} mm`); d.appendChild(s);
    if (fly_) {
      const c = cadToWorld(p.x, (p.face === 'top' ? 1 : -1) * (CFG.dims.H / 2 - 4), p.z);
      flyTo(c, c.clone().add(endDir(p.face).multiplyScalar(180 * S)));
    }
  }
}

function setExplode(t) {
  for (const g of CFG.order) if (nodes[g]) nodes[g].position.z = CFG.explode[g] * t;
  if (build.shadow) build.shadow.material.opacity = 1 - Math.min(1, t * 1.6);
}
function setXray(on) {
  for (const m of meshes) {
    const x = on && XRAY_GROUPS.has(m.userData.group);
    m.material.transparent = x; m.material.opacity = x ? 0.16 : 1; m.material.depthWrite = !x; m.material.needsUpdate = true;
    m.renderOrder = x ? 2 : 0;
  }
}
function setScreen(id) {
  const s = CFG.screens.find((q) => q.id === id);
  $('#screennote').textContent = s ? s.note : '';
  if (!s || !s.src) { screenMat.map = null; screenMat.color.set(0x05070a); screenMat.needsUpdate = true; return; }
  const apply = (tex) => { screenMat.map = tex; screenMat.color.set(0xffffff); screenMat.needsUpdate = true; };
  if (textures[id]) return apply(textures[id]);
  new THREE.TextureLoader().load(s.src, (tex) => {
    tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = renderer.capabilities.getMaxAnisotropy(); textures[id] = tex; apply(tex);
  });
}
function applyState() { setExplode(+$('#explode').value); setXray($('#xray').checked); setScreen($('#screens').value); }

// ---- UI wiring
for (const p of CFG.ports) {
  const li = document.createElement('li'), b = document.createElement('button');
  b.dataset.key = p.key; b.type = 'button';
  b.innerHTML = '<span class="badge"></span><span class="pt"><b></b><small></small></span>';
  b.querySelector('.badge').textContent = p.short;
  b.querySelector('b').textContent = p.title;
  b.querySelector('small').textContent = p.sub;
  b.addEventListener('click', () => select(p.key, true));
  li.appendChild(b); $('#portlist').appendChild(li);
}
for (const s of CFG.screens) { const o = document.createElement('option'); o.value = s.id; o.textContent = s.label; $('#screens').appendChild(o); }
if (CFG.screens.length) $('#screens').value = CFG.screens[0].id; else $('#screenbox').hidden = true;
for (const b of document.querySelectorAll('#views button')) b.addEventListener('click', () => { const v = VIEWS[b.dataset.view]; flyTo(v.t, v.p); });
$('#spin').addEventListener('change', (e) => { controls.autoRotate = e.target.checked; });
$('#screens').addEventListener('change', (e) => setScreen(e.target.value));
$('#xray').addEventListener('change', (e) => setXray(e.target.checked));
$('#explode').addEventListener('input', (e) => setExplode(+e.target.value));
renderer.domElement.addEventListener('pointerdown', () => { controls.autoRotate = false; $('#spin').checked = false; fly = null; });
renderer.domElement.addEventListener('wheel', () => { fly = null; }, { passive: true });

function resize() {
  const w = stage.clientWidth, h = stage.clientHeight;
  if (!w || !h) return;                              // hidden (a tab that is not showing): keep the last size, not NaN
  renderer.setSize(w, h, false); camera.aspect = w / h;
  // keep the whole device in frame on narrow screens
  camera.fov = w / h < 0.9 ? 40 : 28; camera.updateProjectionMatrix();
}
new ResizeObserver(resize).observe(stage); resize();

let last = performance.now();
function frame(now) {
  requestAnimationFrame(frame);
  if (!stage.clientWidth || !stage.clientHeight) { last = now; return; }   // nothing to draw while hidden
  if (fly) {
    const k = Math.min(1, (now - fly.t0) / fly.ms), e = ease(k);
    camera.position.lerpVectors(fly.p0, fly.p1, e); controls.target.lerpVectors(fly.t0v, fly.t1, e);
    if (k >= 1) fly = null;
  }
  controls.update();
  if (selected && frames[selected]) {
    const s = 1 + 0.06 * Math.sin(now / 220); frames[selected].scale.set(s, s, 1);
  }
  renderer.render(scene, camera);
  updateLabels();
  last = now;
}
requestAnimationFrame(frame);

window.nsViewer = { ready: false, flyTo, select, setExplode, setXray, setScreen, VIEWS, camera, controls,
  state: () => ({ selected, explode: +$('#explode').value, xray: $('#xray').checked, autoRotate: controls.autoRotate,
                  visibleLabels: labels.filter((l) => l.el.style.display !== 'none').map((l) => l.key) }) };

const b64 = document.getElementById('glb').textContent.trim();
const bin = Uint8Array.from(atob(b64), (c) => c.charCodeAt(0));
new GLTFLoader().parse(bin.buffer, '', build, (e) => { $('#loading').textContent = 'Could not read the model: ' + (e.message || e); });
