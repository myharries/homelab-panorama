// Alles Zweidimensionale: HUD, Legende, Detailpanel, Aktionsleiste und die
// Labels, die den Knoten in der 3D-Szene folgen. Bewusst DOM statt
// in-Canvas-Text - Schrift bleibt so gestochen scharf und wird vom
// Bloom-Pass nicht verwaschen.

import * as THREE from 'three';
import { i18n, t } from './i18n.js';

const fmtBytes = (n) => {
  if (!n) return '–';
  const u = ['B', 'KB', 'MB', 'GB', 'TB'];
  let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return `${n.toFixed(n < 10 && i > 0 ? 1 : 0)} ${u[i]}`;
};

const fmtAge = (iso) => {
  if (!iso) return '–';
  const secs = (Date.now() - new Date(iso).getTime()) / 1000;
  if (secs < 0 || Number.isNaN(secs)) return '–';
  const d = Math.floor(secs / 86400);
  const h = Math.floor((secs % 86400) / 3600);
  const m = Math.floor((secs % 3600) / 60);
  if (d) return `${d} d ${h} h`;
  if (h) return `${h} h ${m} min`;
  return `${m} min`;
};

const esc = (s) => String(s ?? '').replace(/[&<>"']/g,
  (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// Ampel fuer Auslastung: gruen bis 60 %, dann gelb, ab 85 % rot.
const loadColor = (pct) => (pct >= 85 ? '#ff5f6d' : pct >= 60 ? '#ffb238' : null);

export class UI {
  constructor({ onGroupToggle, onAction, onPanelChange }) {
    this.el = {
      dot: document.getElementById('conn-dot'),
      connText: document.getElementById('conn-text'),
      hostSub: document.getElementById('host-sub'),
      mode: document.getElementById('mode-badge'),
      stats: document.getElementById('host-stats'),
      legendPanel: document.getElementById('legend'),
      legend: document.getElementById('legend-list'),
      detail: document.getElementById('detail'),
      detailName: document.getElementById('detail-name'),
      detailSub: document.getElementById('detail-sub'),
      detailGroup: document.getElementById('detail-group'),
      detailState: document.getElementById('detail-state'),
      detailMetrics: document.getElementById('detail-metrics'),
      detailBody: document.getElementById('detail-body'),
      labels: document.getElementById('labels'),
      fps: document.getElementById('fps'),
      lockHint: document.getElementById('lock-hint'),
      actions: document.getElementById('actions'),
      toast: document.getElementById('hud-touch'),
    };
    this.onGroupToggle = onGroupToggle;
    this.onAction = onAction;
    this.onPanelChange = onPanelChange;
    this.labelEls = new Map();
    this.groupLabelEls = new Map();
    this.legendButtons = new Map();
    this.showLabels = true;
    this.selectedId = null;
    this._legendKey = '';
    this._v = new THREE.Vector3();
    this.hist = { cpu: [], mem: [] };   // Verlauf fuer die Sparklines (~4 min)
    this.compactQuery = matchMedia('(max-width: 720px), (max-height: 500px)');
    this._status = 'connecting';
    this.lastState = null;
    this._histTs = null;
    this._buildStats();
    i18n.onChange(() => this.refreshLanguage());

    document.getElementById('detail-close').onclick = () => this.select(null);
    document.getElementById('legend-close').onclick = () => this.setLegendOpen(false);
    document.getElementById('legend-all').onclick = () => this._setAllGroups(true);
    document.getElementById('legend-none').onclick = () => this._setAllGroups(false);

    for (const btn of this.el.actions.querySelectorAll('button[data-action]')) {
      btn.addEventListener('click', () => {
        this.onAction?.(btn.dataset.action);
        // Einmal-Aktionen kurz aufleuchten lassen, damit man sieht, dass
        // etwas passiert ist (der Effekt in der Szene ist teils subtil).
        if (!btn.hasAttribute('aria-pressed')) {
          btn.classList.remove('flash');
          void btn.offsetWidth;
          btn.classList.add('flash');
        }
        btn.blur();
      });
    }

    // Legende: am Desktop offen, auf kleinen Displays als Drawer zu.
    this.setLegendOpen(!this.compactQuery.matches);
    this._sheetDrag(this.el.detail, () => this.select(null));
    this._sheetDrag(this.el.legendPanel, () => this.setLegendOpen(false));

    // Touch-Hinweis nur kurz zeigen - danach ist er nur noch Rauschen.
    setTimeout(() => this.el.toast.classList.add('gone'), 7000);
  }

  get compact() { return this.compactQuery.matches; }

  _buildStats() {
    this.el.stats.innerHTML = `
      <div class="stat glass"><i>${t('stat.cpu')}</i><b id="st-cpu">–</b>
        <canvas class="spark" id="sp-cpu" width="220" height="36"></canvas>
        <div class="meter"><span id="mt-cpu"></span></div></div>
      <div class="stat glass"><i>${t('stat.ram')}</i><b id="st-mem">–</b>
        <canvas class="spark" id="sp-mem" width="220" height="36"></canvas>
        <div class="meter"><span id="mt-mem" style="--c:#4aa3ff"></span></div></div>
      <div class="stat glass"><i>${t('stat.containers')}</i><b id="st-ct">–</b>
        <span class="stat-sub" id="sub-ct"></span>
        <div class="meter"><span id="mt-ct"></span></div></div>
      <div class="stat glass"><i>${t('stat.array')}</i><b id="st-array" class="word">–</b>
        <span class="stat-sub" id="sub-array"></span>
        <div class="meter"><span id="mt-array"></span></div></div>`;
    const $ = (id) => document.getElementById(id);
    this.st = {
      cpu: $('st-cpu'), mem: $('st-mem'), ct: $('st-ct'), array: $('st-array'),
      spCpu: $('sp-cpu'), spMem: $('sp-mem'),
      mtCpu: $('mt-cpu'), mtMem: $('mt-mem'), mtCt: $('mt-ct'), mtArray: $('mt-array'),
      subCt: $('sub-ct'), subArray: $('sub-array'),
    };
  }

  // Kleiner Verlaufsgraph - macht aus einer Momentaufnahme eine Tendenz.
  _sparkline(canvas, series, color) {
    const ctx = canvas.getContext('2d');
    const w = canvas.width, h = canvas.height;
    ctx.clearRect(0, 0, w, h);
    if (series.length < 2) return;
    const max = Math.max(20, ...series);
    const x = (i) => (i / (series.length - 1)) * w;
    const y = (v) => h - 3 - (v / max) * (h - 6);

    ctx.beginPath();
    ctx.moveTo(x(0), h);
    series.forEach((v, i) => ctx.lineTo(x(i), y(v)));
    ctx.lineTo(x(series.length - 1), h);
    const grad = ctx.createLinearGradient(0, 0, 0, h);
    grad.addColorStop(0, color + '50');
    grad.addColorStop(1, color + '00');
    ctx.fillStyle = grad;
    ctx.fill();

    ctx.beginPath();
    series.forEach((v, i) => (i ? ctx.lineTo(x(i), y(v)) : ctx.moveTo(x(i), y(v))));
    ctx.strokeStyle = color;
    ctx.lineWidth = 2.2;
    ctx.lineJoin = 'round';
    ctx.stroke();

    // Aktueller Wert als Punkt am rechten Ende.
    const lx = x(series.length - 1), ly = y(series[series.length - 1]);
    ctx.beginPath();
    ctx.arc(Math.min(lx, w - 3), ly, 3, 0, Math.PI * 2);
    ctx.fillStyle = color;
    ctx.fill();
  }

  // 'live' | 'connecting' | 'offline'
  setStatus(status) {
    this._status = status;
    this.el.dot.classList.toggle('live', status === 'live');
    this.el.dot.classList.toggle('connecting', status === 'connecting');
    document.body.classList.toggle('live', status === 'live');
    document.body.classList.toggle('connecting', status === 'connecting');
    const text = t(`conn.${status}`, null, status);
    this.el.connText.textContent = text;
    const label = `${t('conn.label')}: ${text}`;
    this.el.dot.setAttribute('aria-label', label);
    this.el.dot.title = label;
  }

  setState(state) {
    this.state = state;
    this.lastState = state;
    this.byId = new Map(state.nodes.map((n) => [n.id, n]));
    this.groupById = new Map(state.groups.map((g) => [g.id, g]));
    const setup = state.source_ok && state.hint ? ` · ${t('hud.setupHint')}` : '';
    this.el.mode.textContent =
      state.mode + (state.source_ok ? setup : ` · ${t('hud.error')}`);
    this.el.mode.className = 'badge ' + (state.source_ok ? state.mode : 'error');
    const title = state.source_error || state.hint || '';
    if (title) this.el.mode.title = title;

    const h = state.host;
    const st = this.st;
    const running = state.nodes.filter((n) => n.kind === 'container' && n.online).length;
    const total = state.nodes.filter((n) => n.kind === 'container').length;
    const pct = (v) => (v != null ? `${v.toFixed(0)}<small>%</small>` : '–');
    st.cpu.innerHTML = pct(h.cpu_percent);
    st.mem.innerHTML = pct(h.mem_percent);
    st.ct.innerHTML = `${running}<small>/${total}</small>`;
    st.subCt.textContent = total - running ? t('hud.stopped', { n: total - running }) : t('hud.allRunning');
    const arr = h.array_state || '–';
    st.array.textContent = arr.charAt(0) + arr.slice(1).toLowerCase();
    st.array.title = arr;
    const started = /start|online|normal/i.test(arr);
    st.array.className = 'word ' + (h.array_state ? (started ? 'ok' : 'bad') : '');
    const disksOk = h.disks_total ? (h.disks_healthy ?? 0) / h.disks_total : (started ? 1 : 0);
    st.subArray.textContent = h.disks_total
      ? t('hud.disksOk', { healthy: h.disks_healthy ?? '?', total: h.disks_total }) : '';

    const meter = (el, v, base) => {
      el.style.width = `${Math.max(0, Math.min(100, v ?? 0))}%`;
      el.style.setProperty('--c', loadColor(v ?? 0) || base);
    };
    meter(st.mtCpu, h.cpu_percent, '#3ddc97');
    meter(st.mtMem, h.mem_percent, '#4aa3ff');
    st.mtCt.style.width = `${total ? (running / total) * 100 : 0}%`;
    st.mtCt.style.setProperty('--c', running < total ? '#ffb238' : '#3ddc97');
    st.mtArray.style.width = `${disksOk * 100}%`;
    st.mtArray.style.setProperty('--c', disksOk < 1 || !started ? '#ff5f6d' : '#3ddc97');

    const sub = [h.name];
    const up = fmtAge(h.uptime);
    if (up !== '–') sub.push(t('hud.hostUp', { age: up }));
    this.el.hostSub.textContent = sub.filter(Boolean).join(' · ');

    // Nur echte neue Staende in den Verlauf legen - ein Sprachwechsel rendert
    // denselben State noch einmal und darf den Graphen nicht verfaelschen.
    if (state.ts !== this._histTs) {
      this._histTs = state.ts;
      for (const [key, val] of [['cpu', h.cpu_percent], ['mem', h.mem_percent]]) {
        if (val == null) continue;
        const a = this.hist[key];
        a.push(val);
        if (a.length > 120) a.shift();
      }
    }
    this._sparkline(st.spCpu, this.hist.cpu, '#3ddc97');
    this._sparkline(st.spMem, this.hist.mem, '#4aa3ff');

    this._renderLegend(state);
    if (this.selectedId) this._renderDetail();
  }

  // --- Legende ---------------------------------------------------------------

  _groupLabel(g) {
    return g?.label_i18n?.[i18n.lang] || g?.label || g?.id || '';
  }

  _stateText(state) {
    const code = String(state ?? '').toLowerCase();
    return t(`state.${code}`, null, state);
  }

  // Nach Sprachwechsel: Stat-Karten neu beschriften, Legende und Details neu
  // zeichnen. Die 3D-Labels ziehen im naechsten Frame nach (updateLabels).
  refreshLanguage() {
    this._buildStats();
    this._legendKey = '';
    this._syncLegendBadge();
    this.setStatus(this._status);
    if (this.lastState) this.setState(this.lastState);
  }

  _renderLegend(state) {
    const key = state.groups.map((g) => `${g.id}:${g.count}`).join('|') + `|${i18n.lang}`;
    if (key === this._legendKey) return;
    this._legendKey = key;
    this.el.legend.innerHTML = '';
    this.legendButtons.clear();
    for (const g of state.groups) {
      if (!g.count) continue;
      const li = document.createElement('li');
      const btn = document.createElement('button');
      btn.type = 'button';
      const visible = !this.hiddenGroups?.has(g.id);
      btn.setAttribute('aria-pressed', String(visible));
      btn.style.setProperty('--c', g.color);
      const label = this._groupLabel(g);
      btn.title = t('groups.toggleItem', { name: label });
      btn.innerHTML =
        `<span class="swatch"></span><span class="name">${esc(label)}</span>` +
        `<span class="count">${g.count}</span>`;
      btn.onclick = () => this._setGroup(g.id, btn.getAttribute('aria-pressed') !== 'true');
      li.appendChild(btn);
      this.el.legend.appendChild(li);
      this.legendButtons.set(g.id, btn);
    }
  }

  _setGroup(id, on) {
    const btn = this.legendButtons.get(id);
    if (btn) btn.setAttribute('aria-pressed', String(on));
    this.hiddenGroups = this.hiddenGroups || new Set();
    if (on) this.hiddenGroups.delete(id); else this.hiddenGroups.add(id);
    this.onGroupToggle?.(id, on);
    this._syncLegendBadge();
  }

  _setAllGroups(on) {
    for (const id of this.legendButtons.keys()) this._setGroup(id, on);
  }

  _syncLegendBadge() {
    const btn = this.el.actions.querySelector('[data-action="legend"]');
    const n = this.hiddenGroups?.size || 0;
    btn.dataset.hidden = n;
    btn.title = t('groups.toggleTitle') + (n ? ` ${t('groups.toggleHidden', { n })}` : '');
  }

  setLegendOpen(open) {
    this.legendOpen = open;
    document.body.classList.toggle('legend-open', open);
    this.setPressed('legend', open);
    // Auf kleinen Displays teilen sich Legende und Details den unteren Rand.
    if (open && this.compact && this.selectedId) this.select(null);
    this.onPanelChange?.(this);
  }

  toggleLegend() { this.setLegendOpen(!this.legendOpen); }

  setPressed(action, on) {
    this.el.actions.querySelector(`[data-action="${action}"]`)
      ?.setAttribute('aria-pressed', String(!!on));
  }

  // --- Detailpanel -----------------------------------------------------------

  select(id) {
    this.selectedId = id;
    document.body.classList.toggle('detail-open', !!id);
    if (!id) {
      this.el.detail.classList.add('hidden');
      this.onPanelChange?.(this);
      return;
    }
    if (this.compact && this.legendOpen) this.setLegendOpen(false);
    this.el.detail.classList.remove('hidden');
    this._renderDetail();
    this.el.detail.querySelector('.detail-scroll').scrollTop = 0;
    this.onPanelChange?.(this);
  }

  _renderDetail() {
    const n = this.byId?.get(this.selectedId);
    if (!n) {
      this.el.detail.classList.add('hidden');
      document.body.classList.remove('detail-open');
      this.selectedId = null;
      this.onPanelChange?.(this);
      return;
    }
    const group = this.groupById.get(n.group);
    const groupColor = group?.color || '#3ddc97';
    this.el.detail.style.setProperty('--c', groupColor);
    this.el.detailName.textContent = n.label;
    this.el.detailSub.textContent = n.image || n.status || n.kind;
    this.el.detailGroup.textContent = group ? this._groupLabel(group) : n.group;
    this.el.detailState.textContent = this._stateText(n.state);
    this.el.detailState.className = 'pill' + (n.online ? '' : ' off');

    const bar = (pct, color) =>
      `<div class="bar"><i style="width:${Math.max(0, Math.min(100, pct))}%;background:${color}"></i></div>`;
    const na = (t) => `<b class="na">${t}</b>`;

    const cpu = n.cpu_percent != null
      ? `<b>${n.cpu_percent.toFixed(1)} %</b>${bar(n.cpu_percent, loadColor(n.cpu_percent) || groupColor)}`
      : na('–');
    let ram;
    if (n.mem_bytes) {
      ram = `<b>${fmtBytes(n.mem_bytes)}</b>`
        + (n.mem_percent != null
          ? `<span class="sub">${n.mem_percent.toFixed(1)} %</span>`
            // Container liegen meist im einstelligen Prozentbereich - fuer
            // sie ist der Balken 4x gespreizt, beim Host zeigt er echte Werte.
            + bar(n.kind === 'host' ? n.mem_percent : n.mem_percent * 4,
              n.kind === 'host' ? (loadColor(n.mem_percent) || groupColor) : groupColor) : '');
    } else {
      ram = n.mem_percent != null ? `<b>${n.mem_percent.toFixed(1)} %</b>${bar(n.mem_percent, groupColor)}` : na('–');
    }
    const thr = n.throughput != null
      ? `<b>${fmtBytes(n.throughput)}/s</b>${bar(n.traffic * 100, groupColor)}`
      : (n.traffic > 0
        ? `<b>${(n.traffic * 100).toFixed(0)} %</b>${bar(n.traffic * 100, groupColor)}`
        : na(t('metric.notMeasured')));
    this.el.detailMetrics.innerHTML =
      `<div class="metric"><i>${t('metric.cpu')}</i>${cpu}</div>` +
      `<div class="metric"><i>${t('metric.ram')}</i>${ram}</div>` +
      `<div class="metric"><i>${t('metric.throughput')}</i>${thr}</div>`;

    const age = fmtAge(n.created);
    const links = n.links
      ? t(n.links === 1 ? 'links.one' : 'links.many', { n: n.links })
      : `<span class="muted">${t('links.none')}</span>`;
    const info = n.status_i18n?.[i18n.lang] || n.status || '';
    // Nodes with a key can be moved; the list is rebuilt only when it changes,
    // so a refresh does not close an open dropdown.
    const movable = !!n.key && n.id !== 'host';
    let groupCell = esc(group ? this._groupLabel(group) : n.group);
    if (movable) {
      const option = (value, label, on) =>
        `<option value="${esc(value)}"${on ? ' selected' : ''}>${esc(label)}</option>`;
      groupCell = `<select class="group-select" aria-label="${t('row.group')}">`
        + option('', t('group.auto'), !n.chosen)
        + [...this.groupById.values()].map((g) => option(g.id, this._groupLabel(g), n.chosen === g.id)).join('')
        + '</select><span class="group-msg"></span>';
    }
    const rows = [
      [t('row.state'), `<span style="color:${n.online ? 'var(--accent)' : 'var(--warn)'}">${esc(this._stateText(n.state))}</span>`],
      [t('row.group'), groupCell],
      [t('row.type'), esc(t(`kind.${n.kind}`, null, n.kind))],
      [t('row.links'), links],
      [t('row.created'), age === '–' ? '–' : t('created.ago', { age })],
      [t('row.ports'), n.ports?.length ? n.ports.map((p) => `<span class="port">${esc(p)}</span>`).join('') : '–'],
      [t('row.info'), esc(info) || '–'],
    ];
    const html = rows.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('');
    const open = this.el.detailBody.querySelector('.group-select');
    if (open && open === document.activeElement && this._detailId === n.id) return;
    if (html === this._detailHtml && this._detailId === n.id) return;
    this._detailHtml = html;
    this._detailId = n.id;
    this.el.detailBody.innerHTML = html;
    const select = this.el.detailBody.querySelector('.group-select');
    select?.addEventListener('keydown', (e) => e.stopPropagation());
    select?.addEventListener('change', async () => {
      const res = await fetch('./api/node-group', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: n.id, group: select.value }),
      }).catch(() => null);
      select.blur();
      if (!res?.ok) {
        const msg = this.el.detailBody.querySelector('.group-msg');
        if (msg) msg.textContent = t('group.saveFailed');
      }
    });
  }

  // Bottom-Sheet nach unten wischen schliesst es (nur kompakte Layouts).
  _sheetDrag(sheet, close) {
    const grip = sheet.querySelector('.sheet-grip');
    const head = sheet.querySelector('.detail-head, .legend-head');
    let startY = null, dy = 0;
    const down = (e) => {
      if (!this.compact || matchMedia('(max-height: 500px)').matches) return;
      if (e.target.closest('button')) return;
      startY = e.clientY; dy = 0;
      sheet.style.transition = 'none';
      e.currentTarget.setPointerCapture?.(e.pointerId);
    };
    const move = (e) => {
      if (startY === null) return;
      dy = Math.max(0, e.clientY - startY);
      sheet.style.transform = `translateY(${dy}px)`;
    };
    const up = () => {
      if (startY === null) return;
      startY = null;
      sheet.style.transition = '';
      sheet.style.transform = '';
      if (dy > 70) close();
    };
    for (const el of [grip, head]) {
      if (!el) continue;
      el.addEventListener('pointerdown', down);
      el.addEventListener('pointermove', move);
      el.addEventListener('pointerup', up);
      el.addEventListener('pointercancel', up);
    }
  }

  // Pixel, die ein offenes Panel gerade verdeckt - main.js verschiebt die
  // Kamera-Mitte entsprechend, damit die Szene sichtbar bleibt.
  occlusion() {
    const out = { left: 0, right: 0, bottom: 0, top: 0 };
    // Grundzustand: HUD oben und Aktionsleiste unten nehmen immer Platz weg.
    const hud = this.el.stats;
    out.top = hud.offsetTop + hud.offsetHeight;
    const bar = this.el.actions;
    out.bottom = innerHeight - bar.offsetTop;
    const hints = document.getElementById('hud-bottom');
    if (hints.offsetHeight) out.bottom = Math.max(out.bottom, innerHeight - hints.offsetTop);
    const vis = (el) => !el.classList.contains('hidden');
    // offset* statt getBoundingClientRect: ignoriert die Ein-/Ausblend-
    // Transformation, liefert also schon waehrend der Animation das Ziel.
    const r = (el) => ({
      top: el.offsetTop, left: el.offsetLeft,
      right: el.offsetLeft + el.offsetWidth, width: el.offsetWidth,
    });
    if (this.selectedId && vis(this.el.detail)) {
      const b = r(this.el.detail);
      if (b.width > innerWidth * 0.7) out.bottom = Math.max(out.bottom, innerHeight - b.top);
      else out.right = Math.max(out.right, innerWidth - b.left);
    }
    if (this.legendOpen) {
      const b = r(this.el.legendPanel);
      if (b.width > innerWidth * 0.7) out.bottom = Math.max(out.bottom, innerHeight - b.top);
      else out.left = Math.max(out.left, b.right);
    }
    this._occ = out;
    return out;
  }

  toggleLabels() {
    this.showLabels = !this.showLabels;
    this.el.labels.style.display = this.showLabels ? '' : 'none';
    this.setPressed('labels', this.showLabels);
  }

  setLockHint(visible) {
    this.el.lockHint.classList.toggle('hidden', !visible);
  }

  // Projiziert Knoten- und Gruppenpositionen in Bildschirmkoordinaten.
  // Labels werden nach Wichtigkeit vergeben und ueberlappende weggelassen -
  // lieber weniger Text als ein unleserlicher Haufen.
  updateLabels(graph, camera, layout, hoverId) {
    if (!this.showLabels || !this.state) return;
    // Solange nirgends Last gemessen wird (kein Container-Socket erreichbar),
    // waere die Szene voellig unbeschriftet. Dann beschriften wir stattdessen
    // die Dienste, die ueberhaupt Beziehungen haben - das ist die Struktur,
    // die man dann sehen will.
    if (this._labelFallback === undefined || this._labelKey !== this.state.ts) {
      this._labelKey = this.state.ts;
      this._labelFallback = !this.state.nodes.some(
        (n) => n.kind === 'container' && n.load > 0.15);
    }
    const w = window.innerWidth, h = window.innerHeight;
    const small = w < 721;
    // Labels, die unter HUD oder Panels laegen, gar nicht erst zeigen.
    const occ = this._occ || { left: 0, right: 0, top: 0, bottom: 0 };
    const yMin = occ.top + 6, yMax = h - occ.bottom - 6;
    const xMin = occ.left, xMax = w - occ.right;
    const seen = new Set();
    const centroids = new Map(); // Gruppen-Schwerpunkte aus den echten Positionen
    const candidates = [];

    for (const n of this.state.nodes) {
      const p = layout.get(n.id);
      if (!p || graph.hidden.has(n.group)) continue;
      // Waehrend des Aufbaus darf die Beschriftung nicht vor dem Knoten da sein.
      if ((n._appear ?? 1) < 0.35) { this._hide(n.id); continue; }
      if (n.kind !== 'host') {
        let c = centroids.get(n.group);
        if (!c) centroids.set(n.group, (c = { x: 0, y: 0, z: 0, n: 0 }));
        c.x += p.x; c.y += p.y; c.z += p.z; c.n++;
      }

      const focused = graph.focusSet?.has(n.id);
      // Im Fokusmodus nur die Nachbarschaft beschriften, sonst nach Wichtigkeit.
      let prio;
      if (graph.focusSet) prio = focused ? (n.id === graph.focusId ? 100 : 60) : -1;
      else if (n.kind === 'host') prio = 100;
      else if (n.id === this.selectedId || n.id === hoverId) prio = 90;
      else if (!n.online) prio = 40;
      else if (n.kind === 'internet' || n.kind === 'router') prio = 88;
      else if (n.kind === 'external') prio = 70;
      else if (n.kind === 'client') prio = 30;   // name + IP, after the core nodes
      else if (this._labelFallback) prio = n.links ? 20 + n.links : -1;
      else prio = n.load > (small ? 0.55 : 0.42) ? 10 + n.load * 20 : -1;
      if (prio < 0) { this._hide(n.id); continue; }

      this._v.set(p.x, p.y, p.z).project(camera);
      if (this._v.z > 1) { this._hide(n.id); continue; }
      candidates.push({
        n, prio,
        x: (this._v.x * 0.5 + 0.5) * w,
        y: (-this._v.y * 0.5 + 0.5) * h + (n.kind === 'host' ? 28 : 20),
      });
    }

    candidates.sort((a, b) => b.prio - a.prio);
    const boxes = [];
    for (const c of candidates) {
      // LAN devices get a second line with the IP address.
      let text = c.n.label.trim();
      if (c.n.kind === 'client') {
        const ip = (c.n.status || '').split(' - ')[0];
        if (ip && ip !== text) text += `\n${ip}`;
      }
      const lines = text.split('\n');
      const halfW = Math.max(...lines.map((l) => l.length)) * 3.6 + 16;
      const halfH = 11 + (lines.length - 1) * 8;
      // Am Bildrand nicht abschneiden, sondern ans Fenster schieben.
      c.x = Math.min(Math.max(c.x, xMin + halfW + 6), xMax - halfW - 6);
      if (c.y < yMin || c.y > yMax) { this._hide(c.n.id); continue; }
      // A crowded device label may move up or down before it is dropped.
      let box;
      for (const dy of c.n.kind === 'client' ? [0, 30, -30, 60, -60] : [0]) {
        const y = c.y + dy;
        const b0 = [c.x - halfW, y - halfH, c.x + halfW, y + halfH];
        if (!boxes.some((b) => b0[0] < b[2] && b0[2] > b[0] && b0[1] < b[3] && b0[3] > b[1])) {
          box = b0;
          c.y = y;
          break;
        }
      }
      if (!box) {
        this._hide(c.n.id);
        continue;
      }
      boxes.push(box);
      seen.add(c.n.id);

      let el = this.labelEls.get(c.n.id);
      if (!el) {
        el = document.createElement('div');
        this.el.labels.appendChild(el);
        this.labelEls.set(c.n.id, el);
      }
      const hot = c.n.id === hoverId || c.n.id === this.selectedId;
      const cls = 'node-label'
        + (c.n.kind === 'host' ? ' host' : '')
        + (hot ? ' hot' : '')
        + (c.n.online ? '' : ' off');
      // DOM nur anfassen, wenn sich etwas geaendert hat - spart Layout-Arbeit.
      if (el.className !== cls) el.className = cls;
      if (el._text !== text) {
        const box = document.createElement('span');
        box.className = 'node-text';
        box.append(...text.split('\n').map((line) => {
          const row = document.createElement('span');
          row.textContent = line.trim();
          return row;
        }));
        el.replaceChildren(box);
        el._text = text;
      }
      const color = this.groupById?.get(c.n.group)?.color;
      if (el._color !== color) { el.style.setProperty('--c', color || '#8a94a6'); el._color = color; }
      el.style.display = '';
      el.style.transform = `translate(${c.x.toFixed(1)}px,${c.y.toFixed(1)}px) translate(-50%,-50%)`;
      el.style.opacity = hot ? 1 : (0.62 + (c.n.load || 0) * 0.38).toFixed(2);
    }
    for (const id of this.labelEls.keys()) if (!seen.has(id)) this._hide(id);

    // Gruppenlabels: grosse Gruppen zuerst platzieren, kollidierende nach
    // oben/unten ausweichen lassen statt sie uebereinander zu stapeln.
    const gBoxes = [];
    const groups = [...this.state.groups].sort((a, b) => (b.count || 0) - (a.count || 0));
    for (const g of groups) {
      const c = centroids.get(g.id);
      if (!g.count || graph.hidden.has(g.id) || !c) { this._hideGroup(g.id); continue; }
      // Schwerpunkt der Gruppe, nach unten versetzt - so sitzt die Beschriftung
      // unter dem Cluster statt mitten in den Knoten.
      this._v.set(c.x / c.n, c.y / c.n - 17, c.z / c.n).project(camera);
      let el = this.groupLabelEls.get(g.id);
      if (!el) {
        el = document.createElement('div');
        el.className = 'group-label';
        this.el.labels.appendChild(el);
        this.groupLabelEls.set(g.id, el);
      }
      if (this._v.z > 1) { el.style.display = 'none'; continue; }
      const gx = (this._v.x * 0.5 + 0.5) * w;
      let gy = (-this._v.y * 0.5 + 0.5) * h;
      if (gy < yMin || gy > yMax || gx < xMin || gx > xMax) { el.style.display = 'none'; continue; }
      const glabel = this._groupLabel(g);
      const gw = glabel.length * 6 + 12;   // halbe Breite (Versalien + Sperrung)
      const overlaps = (y) => gBoxes.some((b) => gx - gw < b[2] && gx + gw > b[0] && y - 9 < b[3] && y + 9 > b[1]);
      let clash = overlaps(gy);
      if (clash) {
        for (const dy of [20, -20, 40, -40]) {
          if (!overlaps(gy + dy)) { gy += dy; clash = false; break; }
        }
      }
      if (clash) { el.style.display = 'none'; continue; }
      gBoxes.push([gx - gw, gy - 9, gx + gw, gy + 9]);
      // Gruppenlabel nicht ueber ein Knotenlabel legen.
      const hit = boxes.some((b) => gx - gw < b[2] && gx + gw > b[0] && gy - 8 < b[3] && gy + 8 > b[1]);
      if (el._text !== glabel) { el.textContent = glabel; el._text = glabel; }
      el.style.color = g.color;
      el.style.display = '';
      el.style.opacity = (graph.focusSet ? 0.14 : hit ? 0.12 : small ? 0.5 : 0.62)
        * (graph.introStart !== null ? 0.25 : 1);
      el.style.transform = `translate(${gx.toFixed(1)}px,${gy.toFixed(1)}px) translate(-50%,-50%)`;
    }
  }

  _hide(id) { const el = this.labelEls.get(id); if (el) el.style.display = 'none'; }
  _hideGroup(id) { const el = this.groupLabelEls.get(id); if (el) el.style.display = 'none'; }

  setFps(v) { this.el.fps.textContent = `${v.toFixed(0)} fps`; }
}
