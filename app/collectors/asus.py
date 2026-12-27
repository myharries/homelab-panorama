"""LAN devices straight from an ASUSWRT router (read only).

Uses the unofficial HTTP API behind the router's web UI: login.cgi returns a
session token, appGet.cgi returns the client list, including AiMesh nodes'
clients. Only these two requests are ever sent. A firmware update can break it.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import re

import httpx

from app.collectors.router import NetClient
from app.redact import log_error

log = logging.getLogger(__name__)

# The router only hands the token to app-like user agents.
USER_AGENT = "asusrouter-panorama-DUTUtil-1.0"
HOOKS = "hook=get_clientlist();get_clientlist_from_json_database()"
# Some older firmware omits the braces around the client list.
_UNWRAPPED = re.compile(
    r'("get_clientlist":)\s*(".*?)(\s*,\s*"get_clientlist_from_json_database")', re.DOTALL
)


def _parse(text: str) -> dict:
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return json.loads(_UNWRAPPED.sub(r"\1{\2}\3", text))


class AsusClient:
    def __init__(
        self,
        url: str,
        username: str,
        password: str,
        max_clients: int = 25,
        ignore_names: list[str] | None = None,
        verify_tls: bool = True,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self.url = url.strip().rstrip("/")
        self.max_clients = max_clients
        self.ignore_names = [n.lower() for n in (ignore_names or [])]
        self.username = username
        self._login = self._encode(password) if password else ""
        self._lock = asyncio.Lock()
        self._token: str | None = None
        # The router locks logins after repeated failures, so never retry a refusal.
        self._refused = False
        self._client = httpx.AsyncClient(
            timeout=10.0, verify=verify_tls, transport=transport,
            headers={"User-Agent": USER_AGENT},
        )

    def _encode(self, password: str) -> str:
        return base64.b64encode(f"{self.username}:{password}".encode()).decode()

    @property
    def needs_password(self) -> bool:
        """No password yet, or the router refused the last one."""
        return not self._login or self._refused

    async def login(self, password: str) -> bool:
        """Try a password typed into the web UI. Kept in memory only."""
        async with self._lock:
            self._login, self._token, self._refused = self._encode(password), None, False
            try:
                await self._sign_in()
            except Exception as exc:  # noqa: BLE001
                log.warning("ASUS router: %s", log_error(exc))
                self._login = ""
                return False
            return True

    async def aclose(self) -> None:
        await self._client.aclose()

    async def _sign_in(self) -> None:
        resp = await self._client.post(
            f"{self.url}/login.cgi", data={"login_authorization": self._login}
        )
        resp.raise_for_status()
        token = resp.json().get("asus_token")
        if not token:
            self._refused = True
            raise PermissionError(
                "router refused the login; check the username and password"
            )
        self._token = token

    async def _clientlist(self) -> tuple[dict, dict]:
        """Live client list and the router's stored entries (both keyed by MAC)."""
        for _ in range(2):
            if not self._token:
                await self._sign_in()
            resp = await self._client.post(
                f"{self.url}/appGet.cgi", content=HOOKS,
                headers={"Cookie": f"asus_token={self._token}"},
            )
            resp.raise_for_status()
            if "error_status" not in resp.text:
                data = _parse(resp.text)
                db = data.get("get_clientlist_from_json_database")
                return data["get_clientlist"], db if isinstance(db, dict) else {}
            self._token = None  # session expired: sign in once more
        raise ValueError("router rejected the session")

    async def fetch(self) -> list[NetClient] | None:
        """Devices online now, or None if the router did not answer."""
        if self.needs_password:
            return None
        try:
            clients = []
            async with self._lock:
                devices, stored = await self._clientlist()
            for key, d in devices.items():
                # "maclist" and "ClientAPILevel" sit next to the devices.
                if not isinstance(d, dict) or str(d.get("isOnline")) != "1":
                    continue
                ip = str(d.get("ip") or "")
                mac = str(d.get("mac") or key)
                name = str(d.get("nickName") or d.get("name") or ip or mac)
                if any(pattern in name.lower() for pattern in self.ignore_names):
                    continue
                wired = str(d.get("isWL")) == "0"
                saved = stored.get(key)
                kind = str(d.get("type") or "0")
                if kind == "0" and isinstance(saved, dict):
                    kind = str(saved.get("type") or "0")
                clients.append(NetClient(
                    name=name, ip=ip, mac=mac, active=True,
                    interface="Ethernet" if wired else "Wi-Fi",
                    type=int(kind) if kind.isdecimal() else 0,
                ))
        except Exception as exc:  # noqa: BLE001
            log.warning("ASUS router: %s", log_error(exc))
            return None
        clients.sort(key=lambda c: c.name.lower())
        return clients[: self.max_clients]
