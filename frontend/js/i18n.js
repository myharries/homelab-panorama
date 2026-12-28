// UI-Sprache DE/EN. Der Default kommt vom Server (PANORAMA_LANGUAGE, liegt als
// state.lang im Scene State); eine Auswahl im Browser (localStorage) gewinnt
// und bleibt ueber Reloads erhalten.
//
// Konvention: Schluessel 'lateinischer.name', Platzhalter {name}. Die Woerter-
// buecher stehen bewusst als einfache Objekt-Literale untereinander - so kann
// tests/test_i18n.py die Schluessel beider Sprachen ohne Node pruefen.

export const LANGS = ['de', 'en'];
const STORAGE_KEY = 'panorama-lang';

const de = {
  'action.hub.title': 'Mittelpunkt wechseln: Unraid oder Router (M)',
  'group.auto': 'Automatisch',
  'find.label': 'Gerät nach IP oder Name suchen',
  'find.go': 'Suchen',
  'find.none': 'Kein Treffer',
  'action.find.title': 'Nach IP oder Name suchen (/)',
  'group.saveFailed': 'Nicht gespeichert. Ist der Config-Ordner beschreibbar?',
  'router.password': 'Router-Passwort',
  'router.signIn': 'Anmelden',
  'router.failed': 'Anmeldung fehlgeschlagen',
  'router.wait': 'Bitte 30 Sekunden warten',
  'scene.aria': '3D-Ansicht des Homelabs',
  'conn.label': 'Verbindung',
  'conn.connecting': 'Verbinde…',
  'conn.live': 'Live',
  'conn.offline': 'Getrennt',
  'fps.title': 'Bilder pro Sekunde',
  'lang.title': 'Sprache wechseln (Deutsch/Englisch)',
  'groups.title': 'Gruppen',
  'groups.all': 'Alle',
  'groups.none': 'Keine',
  'groups.close': 'Gruppen schließen',
  'groups.toggleItem': '{name} ein-/ausblenden',
  'groups.toggleTitle': 'Gruppen ein-/ausblenden (G)',
  'groups.toggleHidden': '– {n} ausgeblendet',
  'detail.aria': 'Details',
  'detail.close': 'Schließen',
  'actions.aria': 'Aktionen',
  'action.legend.title': 'Gruppen ein-/ausblenden (G)',
  'action.labels.title': 'Beschriftungen (L)',
  'action.labels.label': 'Labels',
  'action.relayout.title': 'Layout neu berechnen (R)',
  'action.relayout.label': 'Layout neu',
  'action.relayout.short': 'Layout',
  'action.intro.title': 'Intro abspielen (I)',
  'action.intro.label': 'Intro',
  'action.center.title': 'Ansicht zentrieren (C)',
  'action.center.label': 'Zentrieren',
  'action.center.short': 'Mitte',
  'action.rotate.title': 'Auto-Rotation (Leertaste)',
  'action.rotate.label': 'Rotation',
  'action.rotate.short': 'Drehen',
  'action.walk.title': 'Begehbarer Modus (F)',
  'action.walk.label': 'Begehen',
  'hint.dragKey': 'Drag',
  'hint.drag': 'drehen',
  'hint.zoomKey': 'Scroll',
  'hint.zoom': 'zoomen',
  'hint.clickKey': 'Klick',
  'hint.click': 'Details',
  'hint.escKey': 'Esc',
  'hint.esc': 'schließen',
  'touch.drag': 'Ziehen: drehen',
  'touch.zoom': 'Zwei Finger: zoomen',
  'touch.tap': 'Tippen: Details',
  'walk.title': 'Begehbarer Modus',
  'walk.move': 'bewegen',
  'walk.mouseKey': 'Maus',
  'walk.look': 'schauen',
  'walk.faster': 'schneller',
  'walk.downUp': 'runter/hoch',
  'walk.back': 'zurück',
  'walk.start': 'Klicken, um zu starten',
  'stat.cpu': 'CPU',
  'stat.ram': 'RAM',
  'stat.containers': 'Container',
  'stat.array': 'Array',
  'hud.error': 'fehler',
  'hud.setupHint': 'API-Key fehlt',
  'hud.stopped': '{n} gestoppt',
  'hud.allRunning': 'alle laufen',
  'hud.disksOk': '{healthy}/{total} Disks ok',
  'hud.hostUp': 'up {age}',
  'metric.cpu': 'CPU',
  'metric.ram': 'RAM',
  'metric.throughput': 'Durchsatz',
  'metric.notMeasured': 'nicht gemessen',
  'row.state': 'Status',
  'row.group': 'Gruppe',
  'row.type': 'Typ',
  'row.links': 'Verbindungen',
  'row.created': 'Erstellt',
  'row.ports': 'Ports',
  'row.info': 'Info',
  'links.one': '1 Dienst',
  'links.many': '{n} Dienste',
  'links.none': 'keine',
  'created.ago': 'vor {age}',
  'kind.host': 'Host',
  'kind.container': 'Container',
  'kind.vm': 'VM',
  'kind.external': 'Extern',
  'kind.router': 'Router',
  'kind.internet': 'Internet',
  'kind.client': 'Client',
  'state.running': 'läuft',
  'state.started': 'läuft',
  'state.exited': 'gestoppt',
  'state.stopped': 'gestoppt',
  'state.paused': 'pausiert',
  'state.restarting': 'startet neu',
  'state.removing': 'wird entfernt',
  'state.dead': 'abgestürzt',
  'state.created': 'erstellt',
  'state.unknown': 'unbekannt',
  'state.connected': 'verbunden',
  'state.disconnected': 'getrennt',
  'state.up': 'online',
  'state.down': 'offline',
  'state.online': 'online',
  'state.offline': 'offline',
  'state.active': 'aktiv',
  'state.no-url': 'keine URL',
};

const en = {
  'action.hub.title': 'Switch the centre: Unraid or router (M)',
  'group.auto': 'Automatic',
  'find.label': 'Find a device by IP or name',
  'find.go': 'Find',
  'find.none': 'No match',
  'action.find.title': 'Find by IP or name (/)',
  'group.saveFailed': 'Not saved. Is the config folder writable?',
  'router.password': 'Router password',
  'router.signIn': 'Sign in',
  'router.failed': 'Sign-in failed',
  'router.wait': 'Please wait 30 seconds',
  'scene.aria': '3D view of the homelab',
  'conn.label': 'Connection',
  'conn.connecting': 'Connecting…',
  'conn.live': 'Live',
  'conn.offline': 'Offline',
  'fps.title': 'Frames per second',
  'lang.title': 'Switch language (German/English)',
  'groups.title': 'Groups',
  'groups.all': 'All',
  'groups.none': 'None',
  'groups.close': 'Close groups',
  'groups.toggleItem': 'Show/hide {name}',
  'groups.toggleTitle': 'Show/hide groups (G)',
  'groups.toggleHidden': '– {n} hidden',
  'detail.aria': 'Details',
  'detail.close': 'Close',
  'actions.aria': 'Actions',
  'action.legend.title': 'Show/hide groups (G)',
  'action.labels.title': 'Labels (L)',
  'action.labels.label': 'Labels',
  'action.relayout.title': 'Recalculate layout (R)',
  'action.relayout.label': 'Relayout',
  'action.relayout.short': 'Layout',
  'action.intro.title': 'Play intro (I)',
  'action.intro.label': 'Intro',
  'action.center.title': 'Center view (C)',
  'action.center.label': 'Center',
  'action.center.short': 'Center',
  'action.rotate.title': 'Auto-rotation (Space)',
  'action.rotate.label': 'Rotation',
  'action.rotate.short': 'Rotate',
  'action.walk.title': 'Walk mode (F)',
  'action.walk.label': 'Walk',
  'hint.dragKey': 'Drag',
  'hint.drag': 'rotate',
  'hint.zoomKey': 'Scroll',
  'hint.zoom': 'zoom',
  'hint.clickKey': 'Click',
  'hint.click': 'details',
  'hint.escKey': 'Esc',
  'hint.esc': 'close',
  'touch.drag': 'Drag: rotate',
  'touch.zoom': 'Two fingers: zoom',
  'touch.tap': 'Tap: details',
  'walk.title': 'Walk mode',
  'walk.move': 'move',
  'walk.mouseKey': 'Mouse',
  'walk.look': 'look',
  'walk.faster': 'faster',
  'walk.downUp': 'down/up',
  'walk.back': 'back',
  'walk.start': 'Click to start',
  'stat.cpu': 'CPU',
  'stat.ram': 'RAM',
  'stat.containers': 'Containers',
  'stat.array': 'Array',
  'hud.error': 'error',
  'hud.setupHint': 'API key missing',
  'hud.stopped': '{n} stopped',
  'hud.allRunning': 'all running',
  'hud.disksOk': '{healthy}/{total} disks ok',
  'hud.hostUp': 'up {age}',
  'metric.cpu': 'CPU',
  'metric.ram': 'RAM',
  'metric.throughput': 'Throughput',
  'metric.notMeasured': 'not measured',
  'row.state': 'State',
  'row.group': 'Group',
  'row.type': 'Type',
  'row.links': 'Connections',
  'row.created': 'Created',
  'row.ports': 'Ports',
  'row.info': 'Info',
  'links.one': '1 service',
  'links.many': '{n} services',
  'links.none': 'none',
  'created.ago': '{age} ago',
  'kind.host': 'Host',
  'kind.container': 'Container',
  'kind.vm': 'VM',
  'kind.external': 'External',
  'kind.router': 'Router',
  'kind.internet': 'Internet',
  'kind.client': 'Client',
  'state.running': 'running',
  'state.started': 'running',
  'state.exited': 'stopped',
  'state.stopped': 'stopped',
  'state.paused': 'paused',
  'state.restarting': 'restarting',
  'state.removing': 'removing',
  'state.dead': 'crashed',
  'state.created': 'created',
  'state.unknown': 'unknown',
  'state.connected': 'connected',
  'state.disconnected': 'disconnected',
  'state.up': 'up',
  'state.down': 'down',
  'state.online': 'online',
  'state.offline': 'offline',
  'state.active': 'active',
  'state.no-url': 'no URL',
};

const DICTS = { de, en };

export function normalizeLang(v) {
  return String(v ?? '').trim().toLowerCase().startsWith('en') ? 'en' : 'de';
}

class I18n {
  constructor() {
    let stored = null;
    try { stored = localStorage.getItem(STORAGE_KEY); } catch { /* Privacy-Modus */ }
    this.stored = !!(stored && LANGS.includes(normalizeLang(stored)));
    this.lang = normalizeLang(stored || document.documentElement.lang || 'de');
    this._listeners = new Set();
  }

  // vars = Platzhalter, fallback = Rueckfall fuer unbekannte Schluessel (z.B.
  // Rohwerte wie Container-States).
  t(key, vars, fallback) {
    const s = DICTS[this.lang][key] ?? de[key];
    if (s === undefined) return fallback ?? key;
    if (!vars) return s;
    return s.replace(/\{(\w+)\}/g, (_, k) => (vars[k] ?? `{${k}}`));
  }

  set(lang, { persist = true } = {}) {
    const next = normalizeLang(lang);
    if (persist) {
      this.stored = true;
      try { localStorage.setItem(STORAGE_KEY, next); } catch { /* egal */ }
    }
    if (next === this.lang) return;
    this.lang = next;
    this._emit();
  }

  toggle() { this.set(this.lang === 'de' ? 'en' : 'de'); }

  // Server-Default (PANORAMA_LANGUAGE) uebernehmen, solange der Nutzer im Browser
  // noch nichts gewaehlt hat.
  adoptDefault(lang) { if (!this.stored) this.set(lang, { persist: false }); }

  onChange(fn) { this._listeners.add(fn); return () => this._listeners.delete(fn); }

  _emit() { for (const fn of this._listeners) fn(this.lang); }
}

export const i18n = new I18n();
export const t = (key, vars, fallback) => i18n.t(key, vars, fallback);

// Statische Texte im HTML: data-i18n (Text), data-i18n-title (title),
// data-i18n-aria (aria-label), data-i18n-short (data-short).
export function applyTranslations(root = document) {
  document.documentElement.lang = i18n.lang;
  for (const el of root.querySelectorAll('[data-i18n]')) el.textContent = t(el.dataset.i18n);
  for (const el of root.querySelectorAll('[data-i18n-title]')) el.title = t(el.dataset.i18nTitle);
  for (const el of root.querySelectorAll('[data-i18n-aria]')) {
    el.setAttribute('aria-label', t(el.dataset.i18nAria));
  }
  for (const el of root.querySelectorAll('[data-i18n-short]')) {
    el.dataset.short = t(el.dataset.i18nShort);
  }
  const btn = document.getElementById('lang-btn');
  if (btn) btn.textContent = i18n.lang.toUpperCase();
}
