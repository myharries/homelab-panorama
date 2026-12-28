// Einstiegspunkt: Renderer, Postprocessing, Kamera-Modi, Frameloop.

import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { PointerLockControls } from 'three/addons/controls/PointerLockControls.js';
import { EffectComposer } from 'three/addons/postprocessing/EffectComposer.js';
import { RenderPass } from 'three/addons/postprocessing/RenderPass.js';
import { UnrealBloomPass } from 'three/addons/postprocessing/UnrealBloomPass.js';
import { OutputPass } from 'three/addons/postprocessing/OutputPass.js';

import { connect } from './net.js';
import { ForceLayout } from './layout.js';
import { Graph } from './graph.js';
import { UI } from './ui.js';
import { applyTranslations, i18n, t } from './i18n.js';

// Touch-Geraete: weniger Pixel und ein guenstigerer Bloom - ein Handy-GPU
// bricht sonst bei voller Pixel-Ratio plus Postprocessing ein.
const isMobile = matchMedia('(max-width: 720px), (pointer: coarse)').matches;
document.body.classList.toggle('touch', isMobile);
const reducedMotion = matchMedia('(prefers-reduced-motion: reduce)').matches;

const canvas = document.getElementById('scene');
const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: 'high-performance' });
renderer.setPixelRatio(Math.min(devicePixelRatio, isMobile ? 1.5 : 2));
renderer.setSize(Math.max(1, innerWidth), Math.max(1, innerHeight));
renderer.toneMapping = THREE.ACESFilmicToneMapping;
renderer.toneMappingExposure = 1.05;

const scene = new THREE.Scene();
// Hintergrund als weicher Verlauf statt Flaechenfarbe: in der Mitte ein
// Hauch Tiefblau, zum Rand fast schwarz. Kostet eine einzige Textur.
function backgroundTexture() {
  const c = document.createElement('canvas');
  c.width = c.height = 512;
  const ctx = c.getContext('2d');
  const g = ctx.createRadialGradient(256, 230, 0, 256, 256, 380);
  g.addColorStop(0, '#0c1530');
  g.addColorStop(0.45, '#060b1a');
  g.addColorStop(1, '#020309');
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 512, 512);
  // Ganz leichter Violett-Schleier unten rechts fuer etwas Farbtiefe.
  const v = ctx.createRadialGradient(400, 420, 0, 400, 420, 260);
  v.addColorStop(0, 'rgba(70, 30, 110, 0.20)');
  v.addColorStop(1, 'rgba(70, 30, 110, 0)');
  ctx.fillStyle = v;
  ctx.fillRect(0, 0, 512, 512);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}
scene.background = backgroundTexture();
// Leichter Nebel: entfernte Knoten treten zurueck, das erzeugt Tiefe, ohne
// dass man sie ganz verliert.
scene.fog = new THREE.FogExp2(0x050a16, 0.0016);

// Boden: konzentrische Orbit-Ringe statt Gitter. Ohne Referenzebene wirkt ein
// Force-Layout im Schwarzen flach; Ringe geben Raumbezug, ohne mit ihren
// Speichen selbst Unruhe zu stiften.
function buildFloor() {
  const floor = new THREE.Group();
  floor.position.y = -56;
  const pos = [];
  const col = [];
  const base = new THREE.Color(0x2b6cb0);
  const ringRadii = [26, 52, 78, 104, 130, 156];
  ringRadii.forEach((r, ri) => {
    const seg = 160;
    const k = 0.8 - ri * 0.12;   // aussen leiser
    for (let i = 0; i < seg; i++) {
      const a0 = (i / seg) * Math.PI * 2, a1 = ((i + 1) / seg) * Math.PI * 2;
      // Feine Unterbrechungen auf jedem zweiten Ring - wirkt technischer.
      if (ri % 2 === 1 && i % 8 > 5) continue;
      pos.push(Math.cos(a0) * r, 0, Math.sin(a0) * r, Math.cos(a1) * r, 0, Math.sin(a1) * r);
      for (let v = 0; v < 2; v++) col.push(base.r * k, base.g * k, base.b * k);
    }
  });
  const g = new THREE.BufferGeometry();
  g.setAttribute('position', new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute('color', new THREE.Float32BufferAttribute(col, 3));
  const lines = new THREE.LineSegments(g, new THREE.LineBasicMaterial({
    vertexColors: true, transparent: true, opacity: 0.5, depthWrite: false,
    blending: THREE.AdditiveBlending,
  }));
  floor.add(lines);

  // Weicher Lichtfleck unter dem Zentrum.
  const c = document.createElement('canvas');
  c.width = c.height = 256;
  const ctx = c.getContext('2d');
  const rg = ctx.createRadialGradient(128, 128, 0, 128, 128, 128);
  rg.addColorStop(0, 'rgba(70, 150, 255, 0.55)');
  rg.addColorStop(0.35, 'rgba(50, 110, 220, 0.16)');
  rg.addColorStop(1, 'rgba(30, 60, 140, 0)');
  ctx.fillStyle = rg;
  ctx.fillRect(0, 0, 256, 256);
  const tex = new THREE.CanvasTexture(c);
  tex.colorSpace = THREE.SRGBColorSpace;
  const disc = new THREE.Mesh(
    new THREE.PlaneGeometry(220, 220),
    new THREE.MeshBasicMaterial({
      map: tex, transparent: true, opacity: 0.2, depthWrite: false,
      blending: THREE.AdditiveBlending, toneMapped: false,
    }),
  );
  disc.rotation.x = -Math.PI / 2;
  floor.add(disc);
  return floor;
}
const grid = buildFloor();
scene.add(grid);

const camera = new THREE.PerspectiveCamera(
  58, Math.max(1, innerWidth) / Math.max(1, innerHeight), 0.5, 3000);
camera.position.set(0, 60, 210);

// --- Postprocessing: hier entsteht das Gluehen ------------------------------
const composer = new EffectComposer(renderer);
composer.addPass(new RenderPass(scene, camera));
const bloom = new UnrealBloomPass(
  new THREE.Vector2(Math.max(1, innerWidth), Math.max(1, innerHeight)),
  isMobile ? 0.7 : 0.85,  // strength  - Intensitaet
  0.62,  // radius    - Ausbreitung
  0.12,  // threshold - ab welcher Helligkeit es blueht
);
composer.addPass(bloom);
composer.addPass(new OutputPass());

// --- Kamera-Modi ------------------------------------------------------------
const orbit = new OrbitControls(camera, renderer.domElement);
orbit.enableDamping = true;
orbit.dampingFactor = 0.06;
orbit.minDistance = 12;
orbit.maxDistance = 620;
orbit.autoRotate = !reducedMotion;
orbit.autoRotateSpeed = 0.22;

const walk = new PointerLockControls(camera, document.body);
const keys = new Set();
let walkMode = false;

function setWalkMode(on) {
  if (isMobile) return;   // ohne Tastatur und Maus ergibt das keinen Sinn
  walkMode = on;
  ui.setPressed('walk', on);
  orbit.enabled = !on;
  ui.setLockHint(on && !walk.isLocked);
  if (on) walk.lock();
  else walk.unlock();
}
walk.addEventListener('lock', () => ui.setLockHint(false));
walk.addEventListener('unlock', () => {
  if (walkMode) { walkMode = false; orbit.enabled = true; }
  ui.setLockHint(false);
  ui.setPressed('walk', false);
});
document.getElementById('lock-hint').onclick = () => walk.lock();

// --- Szene ------------------------------------------------------------------
let occlusion = { left: 0, right: 0, bottom: 0, top: 0 };   // von Panels verdeckte Pixel
const viewShift = { x: 0, y: 0 };
const clock = new THREE.Clock();
const layout = new ForceLayout();
const graph = new Graph(scene);
const ui = new UI({
  onGroupToggle: (id, visible) => graph.setGroupVisible(id, visible),
  onAction: (name) => runAction(name),
  onPanelChange: (u) => { occlusion = u.occlusion(); },
});

// Sprache: Default kommt aus PANORAMA_LANGUAGE (state.lang), der Button im HUD
// schaltet live um und merkt sich die Wahl im Browser (localStorage).
applyTranslations();
document.getElementById('lang-btn').onclick = () => i18n.toggle();
i18n.onChange(() => applyTranslations());

function setAutoRotate(on) {
  orbit.autoRotate = on;
  ui.setPressed('rotate', on);
}
ui.setPressed('rotate', orbit.autoRotate);

// Eine Stelle fuer alle Aktionen - Tastatur und Buttons rufen dasselbe auf.
function runAction(name) {
  const t = clock.elapsedTime;
  switch (name) {
    case 'legend': ui.toggleLegend(); break;
    case 'labels': ui.toggleLabels(); break;
    case 'relayout': layout.reset(); fitCamera(); graph.startIntro(t); break;
    case 'intro': graph.startIntro(t); break;
    case 'center': fitCamera(); break;
    case 'hub': toggleHub(); break;
    case 'rotate': if (!walkMode) setAutoRotate(!orbit.autoRotate); break;
    case 'walk': setWalkMode(!walkMode); break;
    case 'find': toggleFind(); break;
    default: break;
  }
}

// Find a device by IP (whole, last number or part of it) or by name.
const findForm = document.getElementById('find');
const findInput = document.getElementById('find-input');
const findMsg = document.getElementById('find-msg');

function ipOf(n) {
  const first = (n.status || '').split(' - ')[0];
  if (/^\d+(\.\d+){3}$/.test(first)) return first;
  return n.id === 'host' && /^\d+(\.\d+){3}$/.test(location.hostname) ? location.hostname : '';
}

function findNode(query) {
  const q = query.trim().toLowerCase();
  if (!q || !lastRaw) return null;
  const tests = [
    (n) => ipOf(n) === q,
    (n) => n.label.toLowerCase() === q,
    (n) => ipOf(n).endsWith(`.${q.replace(/^\./, '')}`),
    (n) => ipOf(n).includes(q),
    (n) => n.label.toLowerCase().includes(q),
  ];
  for (const test of tests) {
    const hit = lastRaw.nodes.find(test);
    if (hit) return hit;
  }
  return null;
}

function showNode(id) {
  // LAN devices are only drawn in router view, containers only in Unraid view.
  let node = arrange(lastRaw).nodes.find((n) => n.id === id);
  if (!node) {
    toggleHub();
    node = arrange(lastRaw).nodes.find((n) => n.id === id);
  }
  const p = node && layout.get(id);
  if (!p) return false;
  if (walkMode) setWalkMode(false);
  setAutoRotate(false);
  if (graph.hidden.has(node.group)) ui._setGroup(node.group, true);
  const target = new THREE.Vector3(p.x, p.y, p.z);
  const offset = camera.position.clone().sub(orbit.target).setLength(70);
  orbit.target.copy(target);
  camera.position.copy(target).add(offset);
  orbit.update();
  ui.select(id);
  return true;
}

function toggleFind(open = findForm.classList.contains('hidden')) {
  findForm.classList.toggle('hidden', !open);
  findMsg.textContent = '';
  if (!open) { findInput.blur(); return; }
  const list = document.getElementById('find-list');
  list.replaceChildren(...(lastRaw?.nodes || []).filter(ipOf).map((n) => {
    const option = document.createElement('option');
    option.value = ipOf(n);
    option.label = n.label;
    return option;
  }));
  findInput.value = '';
  findInput.focus();
}

// Keys must not reach the scene shortcuts while typing.
findForm.addEventListener('keydown', (e) => {
  e.stopPropagation();
  if (e.key === 'Escape') { e.preventDefault(); toggleFind(false); }
});
findForm.addEventListener('submit', (e) => {
  e.preventDefault();
  const node = findNode(findInput.value);
  if (node && showNode(node.id)) toggleFind(false);
  else findMsg.textContent = t('find.none');
});

// Kamera einmalig so setzen, dass die ganze Szene ins Bild passt - die
// Ausdehnung haengt von der Container-Anzahl ab, ein fester Wert passt nie.
function fitCamera(padding = isMobile ? 0.9 : 0.95) {
  const pts = [...layout.nodes.values()];
  if (!pts.length) return;
  const c = new THREE.Vector3();
  for (const p of pts) c.add(new THREE.Vector3(p.x, p.y, p.z));
  c.divideScalar(pts.length);
  // With the router in the middle, the view also turns around it.
  const router = hubCenter === 'router' && layout.get('router');
  if (router) c.set(router.x, router.y, router.z);
  let radius = 0;
  for (const p of pts) radius = Math.max(radius, c.distanceTo(new THREE.Vector3(p.x, p.y, p.z)));
  // Nur den freien Bereich zwischen HUD, Aktionsleiste und Panels nutzen -
  // sonst verschwindet die Haelfte der Szene hinter der Oberflaeche.
  occlusion = ui.occlusion();
  const H = Math.max(1, innerHeight), W = Math.max(1, innerWidth);
  const freeH = Math.max(0.35, (H - occlusion.top - Math.min(occlusion.bottom, H * 0.55)) / H);
  const freeW = Math.max(0.35, (W - occlusion.left - occlusion.right) / W);
  const t = Math.tan((camera.fov * Math.PI) / 360);
  const vFov = 2 * Math.atan(t * freeH);
  const hFov = 2 * Math.atan(t * camera.aspect * freeW);
  const dist = (radius * padding) / Math.sin(Math.min(vFov, hFov) / 2);
  fitDistance = dist;
  orbit.target.copy(c);
  camera.position.set(c.x + dist * 0.22, c.y + dist * 0.34, c.z + dist * 0.91);
  camera.lookAt(c);
  orbit.update();
}

// Waehrend des Aufbaus faehrt die Kamera sanft heran. Die Richtung nimmt sie
// aus ihrer aktuellen Lage, damit sich das mit der Auto-Rotation vertraegt.
function introCamera(time) {
  if (graph.introStart === null || !fitDistance) return;
  const x = Math.min(1, (time - graph.introStart) / (graph.introLength || 2.5));
  const ease = 1 - Math.pow(1 - x, 3);
  const want = fitDistance * (1 + (reducedMotion ? 0 : 0.42) * (1 - ease));
  const dir = camera.position.clone().sub(orbit.target);
  camera.position.copy(orbit.target).add(dir.setLength(want));
}

let fitDistance = 0;
let firstState = true;

// Which node sits in the middle: the server ('host', default) or the router.
const HUB_KEY = 'panorama-hub';
let hubCenter = 'host';
try { if (localStorage.getItem(HUB_KEY) === 'router') hubCenter = 'router'; } catch { /* egal */ }
let lastRaw = null;

function withCounts(state, nodes) {
  return state.groups.map((g) => ({ ...g, count: nodes.filter((n) => n.group === g.id).length }));
}

// Unraid view keeps the LAN collapsed: the router node shows, its devices do not.
// Router view is a network map: the server is one more device in the ring and
// whatever only runs on it (containers, VMs) is hidden.
function arrange(state) {
  if (!state.nodes.some((n) => n.id === 'router')) return state;
  if (hubCenter !== 'router') {
    const nodes = state.nodes.filter((n) => !n.id.startsWith('net:'));
    const ids = new Set(nodes.map((n) => n.id));
    const edges = state.edges.filter((e) => ids.has(e.source) && ids.has(e.target));
    return { ...state, nodes, edges, groups: withCounts(state, nodes) };
  }
  const pins = { router: [0, 0, 0], internet: [0, 46, 0] };
  // Containers with their own router link are LAN devices in their own right.
  const onLan = new Set(state.edges.filter((e) => e.source === 'router').map((e) => e.target));
  const ip = /^\d+(\.\d+){3}$/.test(location.hostname) ? location.hostname : '';
  const nodes = state.nodes
    .filter((n) => !['container', 'vm'].includes(n.kind) || onLan.has(n.id))
    .map((n) => {
      if (n.id === 'host') {
        const group = state.groups.some((g) => g.id === 'netstore') ? 'netstore' : 'clients';
        return { ...n, kind: 'client', group, pin: null, load: 0, traffic: 0,
          status: `${ip} - Unraid`, status_i18n: {} };
      }
      return pins[n.id] ? { ...n, pin: pins[n.id] } : n;
    });
  const ids = new Set(nodes.map((n) => n.id));
  // Externally checked devices hang off the server in the data: move them to the router.
  const edges = state.edges
    .map((e) => (e.source === 'host' && e.target.startsWith('ext:') ? { ...e, source: 'router' } : e))
    .filter((e) => ids.has(e.source) && ids.has(e.target));
  // Device groups sit in a circle around the router, one cluster each.
  const counted = withCounts(state, nodes);
  const ring = counted.filter((g) => g.count && nodes.some((n) => n.kind === 'client' && n.group === g.id));
  const groups = counted.map((g) => {
    if (g.id === 'net') return { ...g, anchor: [0, 8, 0] };
    const i = ring.indexOf(g);
    if (i < 0) return g;
    const angle = (i / ring.length) * Math.PI * 2;
    const radius = ring.length > 1 ? 44 : 0;
    return { ...g, anchor: [Math.cos(angle) * radius, 0, Math.sin(angle) * radius] };
  });
  return { ...state, nodes, edges, groups };
}

function hubLabel() {
  // The button names where a click will take you, not the current view.
  document.getElementById('hub-label').textContent = hubCenter === 'router' ? 'Unraid' : 'Router';
}
hubLabel();

function toggleHub() {
  hubCenter = hubCenter === 'router' ? 'host' : 'router';
  try { localStorage.setItem(HUB_KEY, hubCenter); } catch { /* egal */ }
  hubLabel();
  if (!lastRaw) return;
  const state = arrange(lastRaw);
  layout.sync(state);
  layout.reset();
  graph.setState(state);
  ui.setState(state);
  fitCamera();
}

// Router password prompt. Keys must not reach the scene shortcuts while typing.
const routerForm = document.getElementById('router-login');
const routerInput = document.getElementById('router-password');
routerForm.addEventListener('keydown', (e) => e.stopPropagation());
routerForm.addEventListener('submit', async (e) => {
  e.preventDefault();
  const msg = document.getElementById('router-login-msg');
  msg.textContent = '…';
  const res = await fetch('./api/router-login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ password: routerInput.value }),
  }).catch(() => null);
  routerInput.value = '';
  msg.textContent = res?.ok ? '' : t(res?.status === 429 ? 'router.wait' : 'router.failed');
  if (res?.ok) routerForm.classList.add('hidden');
});
connect({
  onStatus: (s) => ui.setStatus(s),
  onState: (state) => {
    i18n.adoptDefault(state.lang);
    lastRaw = state;
    state = arrange(state);
    layout.sync(state);
    graph.setState(state);
    ui.setState(state);
    routerForm.classList.toggle('hidden', !state.router_login);
    if (firstState) {
      layout.settle(260);
      fitCamera();
      graph.startIntro(clock.elapsedTime);
      firstState = false;
    }
  },
});

// --- Auswahl per Bildschirmnaehe -------------------------------------------
// Raycasting gegen kleine Kugeln in einer InstancedMesh ist fummelig; die
// Projektion auf den Bildschirm trifft zuverlaessiger und ist bei 40 Knoten
// ohnehin billiger.
const projected = new THREE.Vector3();
function pick(clientX, clientY, radiusPx = isMobile ? 34 : 26) {
  if (!graph.state) return null;
  let best = null;
  let bestDist = radiusPx;
  for (const n of graph.state.nodes) {
    const p = layout.get(n.id);
    if (!p || graph.hidden.has(n.group)) continue;
    projected.set(p.x, p.y, p.z).project(camera);
    if (projected.z > 1) continue;
    const sx = (projected.x * 0.5 + 0.5) * innerWidth;
    const sy = (-projected.y * 0.5 + 0.5) * innerHeight;
    const d = Math.hypot(sx - clientX, sy - clientY);
    const tolerance = radiusPx * (n.kind === 'host' ? 1.8 : 1);
    if (d < Math.min(tolerance, bestDist)) { bestDist = d; best = n.id; }
  }
  return best;
}

let hoverId = null;
let downAt = null;
renderer.domElement.addEventListener('pointerdown', (e) => { downAt = [e.clientX, e.clientY]; });
renderer.domElement.addEventListener('pointerup', (e) => {
  if (!downAt) return;
  const moved = Math.hypot(e.clientX - downAt[0], e.clientY - downAt[1]);
  downAt = null;
  if (moved > 6 || walkMode) return; // Drag zum Drehen soll nichts auswaehlen
  const id = pick(e.clientX, e.clientY);
  ui.select(id);
  if (id) setAutoRotate(false);
});
renderer.domElement.addEventListener('pointermove', (e) => {
  if (walkMode) return;
  if (e.pointerType === 'touch') return; // Hover gibt es am Finger nicht
  hoverId = pick(e.clientX, e.clientY, 22);
  renderer.domElement.style.cursor = hoverId ? 'pointer' : '';
});

const KEY_ACTIONS = { '/': 'find', f: 'walk', l: 'labels', r: 'relayout', i: 'intro', c: 'center', g: 'legend', m: 'hub' };
addEventListener('keydown', (e) => {
  if (e.repeat) return;
  keys.add(e.code);
  // Strg+R & Co. gehoeren dem Browser, nicht der Szene.
  if (e.ctrlKey || e.metaKey || e.altKey) return;
  const k = e.key.toLowerCase();
  if (KEY_ACTIONS[k]) {
    if (k === '/') e.preventDefault(); // keep the slash out of the search box
    runAction(KEY_ACTIONS[k]);
  }
  if (k === ' ' && !walkMode) {
    // Leertaste auf einem fokussierten Button loest dort schon einen Klick aus.
    if (document.activeElement?.tagName === 'BUTTON') return;
    runAction('rotate'); e.preventDefault();
  }
  if (e.key === 'Escape') {
    if (ui.selectedId) ui.select(null);
    else if (ui.legendOpen && ui.compact) ui.setLegendOpen(false);
  }
});
addEventListener('keyup', (e) => keys.delete(e.code));

// Groesse nie auf 0 setzen: ein kurzzeitig 0 px breites Fenster (Tab im
// Hintergrund, minimiert) wuerde camera.aspect auf NaN ziehen und die Szene
// bliebe dauerhaft schwarz.
function resize() {
  const w = Math.max(1, innerWidth);
  const h = Math.max(1, innerHeight);
  camera.aspect = w / h;
  camera.updateProjectionMatrix();
  renderer.setSize(w, h);
  composer.setSize(w, h);
  occlusion = ui.occlusion();
}
addEventListener('resize', resize);
resize();

// --- Bildmitte neben offene Panels schieben ---------------------------------
// Ein offenes Panel verdeckt einen Teil der Szene. Statt die Kamera zu
// bewegen, verschieben wir nur den Bildausschnitt (setViewOffset) - Picking und
// Labels laufen ueber dieselbe Projektionsmatrix und bleiben deckungsgleich.
function updateViewShift(dt) {
  const wantX = (occlusion.left - occlusion.right) / 2;
  const wantY = (Math.min(occlusion.bottom, innerHeight * 0.55) - occlusion.top) / 2;
  const k = reducedMotion ? 1 : 1 - Math.exp(-dt * 7);
  viewShift.x += (wantX - viewShift.x) * k;
  viewShift.y += (wantY - viewShift.y) * k;
  if (Math.abs(viewShift.x) < 0.5 && Math.abs(viewShift.y) < 0.5 && !wantX && !wantY) {
    if (camera.view?.enabled) camera.clearViewOffset();
    viewShift.x = viewShift.y = 0;
    return;
  }
  const w = Math.max(1, innerWidth), h = Math.max(1, innerHeight);
  camera.setViewOffset(w, h, -viewShift.x, viewShift.y, w, h);
}

// --- Frameloop --------------------------------------------------------------
const velocity = new THREE.Vector3();
let fps = 60;

function moveWalker(dt) {
  const speed = (keys.has('ShiftLeft') || keys.has('ShiftRight') ? 90 : 34) * dt;
  velocity.set(0, 0, 0);
  if (keys.has('KeyW') || keys.has('ArrowUp')) velocity.z += 1;
  if (keys.has('KeyS') || keys.has('ArrowDown')) velocity.z -= 1;
  if (keys.has('KeyA') || keys.has('ArrowLeft')) velocity.x -= 1;
  if (keys.has('KeyD') || keys.has('ArrowRight')) velocity.x += 1;
  if (keys.has('KeyQ')) camera.position.y -= speed;
  if (keys.has('KeyE')) camera.position.y += speed;
  if (velocity.lengthSq()) {
    velocity.normalize();
    walk.moveForward(velocity.z * speed);
    walk.moveRight(velocity.x * speed);
  }
}

function frame() {
  requestAnimationFrame(frame);
  const dt = Math.min(clock.getDelta(), 0.05);
  const t = clock.elapsedTime;

  // Layout laeuft weiter, solange noch Bewegung drin ist - danach ruht es und
  // die Szene steht still (kein ewiges Zappeln).
  if (layout.energy > 0.006) layout.step();

  if (walkMode && walk.isLocked) moveWalker(dt);
  else { orbit.update(); introCamera(t); }
  updateViewShift(dt);
  grid.rotation.y = t * 0.01;

  graph.update(layout, t, dt, ui.selectedId, hoverId);
  ui.updateLabels(graph, camera, layout, hoverId);

  fps += (1 / Math.max(dt, 0.0001) - fps) * 0.05;
  if (Math.floor(t * 2) % 2 === 0) ui.setFps(fps);

  composer.render();
}
frame();

// Fuer schnelles Nachjustieren in der Browser-Konsole waehrend der Iteration.
window.orbit = { scene, camera, graph, layout, bloom, orbit, renderer };