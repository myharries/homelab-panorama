"""Texte, die der Server selbst erzeugt (DE/EN).

Die Oberflaeche uebersetzt sich im Browser (frontend/js/i18n.js). Hier stehen
nur die Strings, die im Scene State oder in /healthz landen. Kommentare bleiben
bewusst ASCII, sichtbare Texte tragen echte Umlaute.
"""

from __future__ import annotations

DEFAULT_LANG = "de"
LANGUAGES = ("de", "en")

_TEXT: dict[str, dict[str, str]] = {
    "host.status": {
        "de": "Array {state} · {healthy}/{total} Disks ok",
        "en": "Array {state} · {healthy}/{total} disks ok",
    },
    "vm.status": {
        "de": "Virtuelle Maschine",
        "en": "Virtual machine",
    },
    "vm.status_template": {
        "de": "Virtuelle Maschine ({template})",
        "en": "Virtual machine ({template})",
    },
    "wan.status": {
        "de": "{access} · {down}/{up} Mbit · seit {hours} h",
        "en": "{access} · {down}/{up} Mbit · up {hours} h",
    },
    "router.rates": {
        "de": "runter {down} · hoch {up}",
        "en": "down {down} · up {up}",
    },
    "router.clients_active_one": {
        "de": "{n} Gerät aktiv",
        "en": "{n} device active",
    },
    "router.clients_active_many": {
        "de": "{n} Geräte aktiv",
        "en": "{n} devices active",
    },
    "lan.status": {
        "de": "Geräte im Netzwerk",
        "en": "network devices",
    },
    "source.no_fetch": {
        "de": "noch kein Abruf",
        "en": "no fetch yet",
    },
    "source.stale": {
        "de": "noch keine frischen Daten: {names}",
        "en": "no fresh data yet: {names}",
    },
    "source.detect": {
        "de": "Host-Adresse wird beim ersten Seitenaufruf erkannt",
        "en": "host address is detected on the first page view",
    },
    "setup.no_key": {
        "de": "Demo-Modus: HOST_API_KEY eintragen, um das echte Homelab zu sehen",
        "en": "demo mode: set HOST_API_KEY to see the real homelab",
    },
    "error.auth": {
        "de": "Zugangsdaten fehlen, sind falsch oder haben zu wenig Rechte",
        "en": "credentials are missing, wrong or lack permissions",
    },
    "error.config": {
        "de": "ungültige Anfrage - URL und Zugangsdaten prüfen (Details im Log)",
        "en": "invalid request - check URL and credentials (details in the log)",
    },
    "error.timeout": {
        "de": "Zeitüberschreitung",
        "en": "timed out",
    },
    "error.network": {
        "de": "nicht erreichbar (Details im Log)",
        "en": "not reachable (details in the log)",
    },
    "error.response": {
        "de": "unerwartete Antwort (Details im Log)",
        "en": "unexpected response (details in the log)",
    },
    "health.off": {"de": "aus", "en": "off"},
    "health.demo": {"de": "Demo", "en": "demo"},
    "health.detect": {
        "de": "Erkennung ausstehend",
        "en": "detection pending",
    },
    "health.ok": {"de": "ok", "en": "ok"},
    "health.containers": {
        "de": "{n} Container",
        "en": "{n} containers",
    },
    "health.unreachable": {
        "de": "nicht erreichbar: {error}",
        "en": "unreachable: {error}",
    },
    "health.error": {
        "de": "Fehler: {error}",
        "en": "error: {error}",
    },
}


def normalize_lang(value: str | None) -> str:
    """'en', 'EN', 'en-US' -> 'en'; alles andere -> 'de'."""
    v = (value or "").strip().lower()
    return "en" if v.startswith("en") else DEFAULT_LANG


def t(lang: str, key: str, **fmt: object) -> str:
    text = _TEXT[key][normalize_lang(lang)]
    return text.format(**fmt) if fmt else text


def both(key: str, **fmt: object) -> dict[str, str]:
    """Beide Sprachvarianten, damit der Browser live umschalten kann."""
    return {code: t(code, key, **fmt) for code in LANGUAGES}
