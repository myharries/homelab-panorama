"""Konfiguration: Secrets/Betrieb aus Env, Struktur aus YAML."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Alles, was pro Umgebung anders ist. Kommt aus .env bzw. Compose-Env."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    panorama_mode: str = "auto"  # auto | live | demo

    # Leer oder "auto" = beim ersten Seitenaufruf aus der Adresse des Browsers
    # ableiten (app/discovery.py). Explizit gesetzt gewinnt immer.
    host_url: str = ""
    host_api_key: str = ""
    host_verify_tls: bool = True

    # Per-Container-Metriken: die Host-API liefert dafuer nichts, deshalb
    # direkt an der Container-Engine. unix:// wenn Panorama auf demselben Host laeuft.
    docker_stats_enabled: bool = True
    docker_host: str = "unix:///var/run/docker.sock"

    # Leer oder "auto" = .1 im Subnetz des Hosts, per TR-064 geprueft.
    router_url: str = ""
    router_enabled: bool = True
    # Nur fuer die Geraeteliste noetig; WAN-Durchsatz geht ohne.
    router_username: str = ""
    router_password: str = ""

    # LAN devices from an ASUSWRT router. Read only.
    asus_url: str = ""
    asus_username: str = ""
    asus_password: str = ""
    asus_verify_tls: bool = True

    panorama_host: str = "0.0.0.0"
    panorama_port: int = 8800
    # Sprache der Oberflaeche und der Server-Texte: de | en. Der Browser kann
    # jederzeit umschalten, diese Variable setzt nur den Default.
    panorama_language: str = "de"
    # Zusaetzlich erlaubte Host-Namen (Komma-Liste, Wildcards wie
    # `*.example.com`, `*` schaltet die Pruefung ab). IPs, localhost und
    # lokale Namen (tower, *.local, *.lan, *.home.arpa) gehen immer.
    # Details: app/security.py.
    panorama_allowed_hosts: str = ""
    log_level: str = "INFO"

    config_file: Path = ROOT / "config.yaml"
    external_nodes_file: Path = ROOT / "external-nodes.yaml"
    # Groups picked in the web UI. Empty = device-groups.json next to config.yaml.
    device_groups_file: str = ""

    @property
    def assignments_path(self) -> Path:
        if self.device_groups_file:
            return Path(self.device_groups_file)
        return self.config_file.parent / "device-groups.json"

    @property
    def mode(self) -> str:
        """Aufgeloester Modus: `live` oder `demo`.

        `auto` (Default) heisst: ohne API-Key gibt es nichts abzufragen, also
        Demo; mit Key wird live abgefragt. `demo` bleibt auch mit Key Demo.
        """
        configured = self.panorama_mode.strip().lower()
        if configured in ("live", "demo"):
            return configured
        return "live" if self.host_api_key.strip() else "demo"

    @property
    def demo(self) -> bool:
        return self.mode == "demo"

    @property
    def auto_mode(self) -> bool:
        """Modus war nicht ausdruecklich gesetzt (dann gehoert ein Hinweis in die UI)."""
        return self.panorama_mode.strip().lower() not in ("live", "demo")

    @property
    def detect_host(self) -> bool:
        return self.host_url.strip().lower() in ("", "auto")

    @property
    def detect_router(self) -> bool:
        return self.router_enabled and self.router_url.strip().lower() in ("", "auto")


def _load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8") as fh:
        return yaml.safe_load(fh) or {}


# Liegt die per CONFIG_FILE/EXTERNAL_NODES_FILE gesetzte Datei nicht vor (z.B.
# leeres /config-Volume im Container), greifen die mitgelieferten Defaults aus
# dem Image statt einer leeren Konfiguration.
def _bundled_fallback(configured: Path, bundled: Path) -> Path:
    return configured if configured.exists() else bundled


@lru_cache
def get_settings() -> Settings:
    return Settings()


@lru_cache
def get_config() -> dict[str, Any]:
    """Inhalt von config.yaml (Gruppen, Layout, Poll-Intervalle)."""
    path = _bundled_fallback(get_settings().config_file, ROOT / "config.yaml")
    return _load_yaml(path)


@lru_cache
def get_external_nodes() -> list[dict[str, Any]]:
    path = _bundled_fallback(
        get_settings().external_nodes_file, ROOT / "external-nodes.yaml"
    )
    data = _load_yaml(path)
    return data.get("external_nodes") or []


def poll_interval(name: str, default: float) -> float:
    return float(get_config().get("poll", {}).get(name, default))
