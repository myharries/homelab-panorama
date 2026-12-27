"""Zweisprachige Oberflaeche: Server-Texte, Frontend-Woerterbuch, Umlaute."""

from __future__ import annotations

import re

import pytest
import yaml

from app import config
from app.collectors.router import NetClient, RouterSnapshot
from app.i18n import LANGUAGES, normalize_lang, t
from app.models import ContainerInfo, HostInfo, HostSnapshot, VmInfo
from app.scene import build_scene

ROOT = config.ROOT
I18N_JS = ROOT / "frontend" / "js" / "i18n.js"
INDEX_HTML = ROOT / "frontend" / "index.html"

TYPO_WORDS = (
    "Geraete", "Schliessen", "Groesse", "zurueck", "fuer", "ueber",
    "koennen", "muessen", "waehrend", "laeuft", "pruefung", "Schluessel",
)


def _snapshot() -> HostSnapshot:
    return HostSnapshot(
        ok=True,
        host=HostInfo(name="tower", cpu_percent=12.0, mem_percent=40.0,
                      disks_total=5, disks_healthy=5, array_state="STARTED"),
        containers=[ContainerInfo(id="c1", name="immich", state="running")],
        vms=[VmInfo(id="v1", name="win", state="running", template="win11")],
    )


def _router() -> RouterSnapshot:
    return RouterSnapshot(
        ok=True, connected=True, access_type="DSL", link_up=True,
        uptime_seconds=7200, rate_up=300_000, rate_down=1_200_000,
        max_up=500_000_000, max_down=1_000_000_000, clients_available=True,
        clients=[NetClient(name="phone", ip="192.168.1.20", interface="802.11",
                           mac="AA:BB:CC:DD:EE:FF", active=True)],
    )


@pytest.mark.parametrize("raw, want", [
    ("en", "en"), ("EN", "en"), ("en-US", "en"), (" en ", "en"),
    ("de", "de"), ("DE", "de"), ("", "de"), (None, "de"), ("fr", "de"),
])
def test_normalize_lang(raw, want):
    assert normalize_lang(raw) == want


def test_server_texts_exist_in_both_languages():
    for key in ("host.status", "vm.status", "wan.status", "router.rates",
                "router.clients_active_one", "router.clients_active_many",
                "source.no_fetch", "health.off", "health.error"):
        for lang in LANGUAGES:
            assert t(lang, key).strip()


def test_scene_defaults_to_german_with_umlauts():
    state = build_scene(_snapshot(), mode="demo")
    assert state.lang == "de"
    labels = {g.id: g.label for g in state.groups}
    assert labels["clients"] == "Devices"
    assert labels["default"] == "Other"
    host = next(n for n in state.nodes if n.id == "host")
    assert "Disks ok" in host.status
    vm = next(n for n in state.nodes if n.id == "v1")
    assert vm.status == "Virtuelle Maschine (win11)"
    assert vm.status_i18n["en"] == "Virtual machine (win11)"


def test_scene_english_from_explicit_lang():
    state = build_scene(_snapshot(), mode="demo", lang="en")
    assert state.lang == "en"
    groups = {g.id: g for g in state.groups}
    assert groups["infra"].label == "Infrastructure"
    assert groups["clients"].label == "Devices"
    assert groups["default"].label == "Other"
    # Beide Sprachen stecken im State -> Browser kann live umschalten.
    assert groups["clients"].label_i18n == {"de": "Devices", "en": "Devices"}
    vm = next(n for n in state.nodes if n.id == "v1")
    assert vm.status == "Virtual machine (win11)"
    assert vm.status_i18n["de"] == "Virtuelle Maschine (win11)"
    host = next(n for n in state.nodes if n.id == "host")
    assert host.status == "Array STARTED · 5/5 disks ok"


def test_router_texts_follow_language():
    de = build_scene(_snapshot(), router=_router(), mode="demo", lang="de")
    en = build_scene(_snapshot(), router=_router(), mode="demo", lang="en")
    for state, lang in ((de, "de"), (en, "en")):
        router = next(n for n in state.nodes if n.id == "router")
        assert router.ports == [t(lang, "router.clients_active_one", n=1)]
    de_router = next(n for n in de.nodes if n.id == "router")
    en_router = next(n for n in en.nodes if n.id == "router")
    assert de_router.status.startswith("runter ") and " · hoch " in de_router.status
    assert en_router.status.startswith("down ") and " · up " in en_router.status
    assert de_router.ports == ["1 Gerät aktiv"]
    assert en_router.ports == ["1 device active"]


def test_env_variable_sets_default_language(monkeypatch):
    monkeypatch.setenv("PANORAMA_LANGUAGE", "en")
    config.get_settings.cache_clear()
    config.get_config.cache_clear()
    try:
        state = build_scene(_snapshot(), mode="demo")
        assert state.lang == "en"
        assert next(g for g in state.groups if g.id == "data").label == "Data"
    finally:
        monkeypatch.delenv("PANORAMA_LANGUAGE")
        config.get_settings.cache_clear()
        config.get_config.cache_clear()


def _frontend_dicts() -> dict[str, dict[str, str]]:
    src = I18N_JS.read_text(encoding="utf-8")
    out: dict[str, dict[str, str]] = {}
    for lang in LANGUAGES:
        m = re.search(rf"const {lang} = \{{(.*?)\n\}};", src, re.S)
        assert m, f"const {lang} = {{...}} fehlt in i18n.js"
        out[lang] = dict(re.findall(r"'([^']+)':\s*'([^']*)'", m.group(1)))
    return out


def test_frontend_dictionaries_have_same_keys():
    d = _frontend_dicts()
    assert set(d["de"]) == set(d["en"])
    assert len(d["de"]) > 80
    for lang in LANGUAGES:
        for key, val in d[lang].items():
            assert val.strip(), f"{lang}: {key} ist leer"


def test_frontend_dictionary_placeholders_match():
    d = _frontend_dicts()
    for key, de in d["de"].items():
        assert set(re.findall(r"\{(\w+)\}", de)) == set(
            re.findall(r"\{(\w+)\}", d["en"][key])
        ), key


def test_german_ui_texts_use_real_umlauts():
    d = _frontend_dicts()
    for key, val in d["de"].items():
        for bad in TYPO_WORDS:
            assert bad.lower() not in val.lower(), f"{key}: {val!r}"
    # Auch die HTML-Fallbacks (sichtbar ohne JS) duerfen keine Ersatzschreibung haben.
    html = INDEX_HTML.read_text(encoding="utf-8")
    for bad in TYPO_WORDS:
        assert bad.lower() not in html.lower(), bad


def test_html_i18n_keys_exist_in_dictionary():
    d = _frontend_dicts()["de"]
    html = INDEX_HTML.read_text(encoding="utf-8")
    keys = set(re.findall(r'data-i18n(?:-title|-aria|-short)?="([^"]+)"', html))
    assert keys, "keine data-i18n-Attribute gefunden"
    assert keys <= set(d), f"fehlende Schluessel: {sorted(keys - set(d))}"


def test_ui_js_uses_only_existing_keys():
    d = _frontend_dicts()["de"]
    src = (ROOT / "frontend" / "js" / "ui.js").read_text(encoding="utf-8")
    used = set(re.findall(r"\bt\('([\w.-]+)'", src))
    # Dynamische Schluessel (conn.*, state.*, kind.*) werden per Prefix gebaut.
    used = {k for k in used if not k.endswith(".")}
    missing = sorted(k for k in used if k not in d)
    assert not missing, missing
    for prefix in ("state.", "kind.", "conn."):
        assert f"`{prefix}${{" in src, prefix


def test_config_groups_are_bilingual():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    entries = {**cfg["groups"], "default": cfg["default_group"]}
    for gid, g in entries.items():
        assert g.get("label"), gid
        assert g.get("label_en"), f"{gid} hat kein label_en"
        for bad in TYPO_WORDS:
            assert bad.lower() not in g["label"].lower(), f"{gid}: {g['label']}"


def test_ca_template_offers_language_variable():
    tpl = (ROOT / "templates" / "homelab-panorama.xml").read_text(encoding="utf-8")
    assert 'Target="PANORAMA_LANGUAGE"' in tpl
    assert 'Default="en"' in tpl
