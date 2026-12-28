# Homelab Panorama

**A walkable 3D digital twin of your homelab** – from the internet uplink through
the router down to every single container on your host. Nodes glow with load,
traffic flows as particles, busy services pulse.

![Homelab Panorama – full scene](docs/img/hero.png)

One container, no build step: FastAPI serves the WebGL frontend directly and
pushes live state over a WebSocket.

> [!NOTE]
> Hobby project, developed with AI assistance, provided as is, without warranty.
> The UI is bilingual (German/English): `PANORAMA_LANGUAGE` sets the default, a
> DE/EN button in the HUD switches live. Code, config and docs are English.

## Features

- **Live topology** – host, containers and VMs from the host GraphQL API,
  router + LAN devices from a TR-064 capable router, external boxes via HTTP health checks
- **Real load** – per-container CPU/RAM straight from the container engine
  (the host API has no per-container metrics)
- **Service edges** – derived from shared container networks, rendered as particle flows
- **Auto grouping** – containers are grouped (Security, Monitoring, Media, AI …)
  by name/image patterns in `config.yaml`, no per-container setup
- **Walk mode** – fly through your lab with WASD (`F`)
- **Demo mode** – a realistic fake homelab (45 containers, 2 VMs, fiber uplink)
  so you can try it without any credentials
- **Mobile ready** – responsive HUD, bottom sheets, throttled resolution

| Detail panel | Phone |
|---|---|
| ![Detail panel](docs/img/detail.png) | <img src="docs/img/phone.png" width="260" alt="Phone view"> |

## Quickstart (demo, no homelab needed)

```bash
git clone https://github.com/d-loibl/homelab-panorama.git && cd homelab-panorama
docker compose up --build
# -> http://localhost:8800
```

Without containers:

```bash
uv run python -m app   # no key set -> demo mode; PANORAMA_HOST/PANORAMA_PORT apply
```

Prebuilt image (amd64 + arm64): `ghcr.io/d-loibl/homelab-panorama:latest`
– built by [`.github/workflows/release.yml`](.github/workflows/release.yml) on
every push to `main` and every `v*` tag. Use it instead of `build: .` in the
compose files or the stack file. GitHub releases carry release notes only
(no binary assets); GitHub attaches the source archives automatically.

## Community Applications

The Community Applications metadata lives in [`ca_profile.xml`](ca_profile.xml)
and [`templates/homelab-panorama.xml`](templates/homelab-panorama.xml); the
submission checklist and the support-thread draft are in
[`docs/community-apps.md`](docs/community-apps.md).

The template does not mount the container-engine socket, so per-container
CPU/RAM is off. To get it, use the stack file (`deploy/stack.yml`) or
`docker-compose.live.yml`, which ship the filtering socket proxy. With the
template, run the `socket-proxy` service from one of these files yourself:
name that container `socket-proxy` (or adjust `DOCKER_HOST`), put both
containers on the same custom container network (not an `internal` one, Panorama
still has to reach the host and the router), set `-allowfrom=` to the name of
the Panorama container and turn on `DOCKER_STATS_ENABLED`.

## Live mode on a host

1. Create an API key in the host web UI: *Settings → Management Access → API Keys*
   (read access to containers, system info and array).
2. Configure and start:

   ```bash
   cp .env.example .env      # nur HOST_API_KEY eintragen - live schaltet sich dann selbst ein
   docker compose -f docker-compose.live.yml up -d --build
   ```

3. Check what your host version actually exposes:

   ```bash
   uv run scripts/check_host.py --schema
   ```

Recent host releases block GraphQL introspection, so Panorama probes the query
blocks one by one at startup and builds its poll query from whatever your
version supports. A host update does not break the whole query.

Building on a Mac for a server? Images are arm64 by default – use
`docker buildx build --platform linux/amd64` or build on the server.
A stack file for compose-capable UIs lives in [`deploy/stack.yml`](deploy/stack.yml).

## Configuration

Environment (`.env`, see [`.env.example`](.env.example)):

| Variable | Default | Purpose |
|---|---|---|
| `PANORAMA_MODE` | `auto` | `auto` = `live` as soon as `HOST_API_KEY` is set, `demo` without one; `live`/`demo` force the mode |
| `HOST_URL` | _(auto)_ | host GraphQL endpoint; empty = auto-detect from the address you open the WebUI with (probes 5000/5001, then 80/443) |
| `HOST_API_KEY` | – | host API key (read only) |
| `HOST_VERIFY_TLS` | `true` | set `false` for self-signed HTTPS |
| `DOCKER_STATS_ENABLED` | `true` | per-container CPU/RAM from the container engine |
| `DOCKER_HOST` | `unix:///var/run/docker.sock` | `tcp://socket-proxy:2375` with the socket proxy |
| `ROUTER_URL` | _(auto)_ | TR-064 endpoint; empty = `.1` in the server's /24, verified via `/tr64desc.xml` (no router found = off) |
| `ROUTER_ENABLED` | `true` | WAN throughput works without credentials |
| `ROUTER_USERNAME` / `ROUTER_PASSWORD` | – | only needed for the device list |
| `ASUS_URL` | – | ASUSWRT router web address; LAN devices straight from the router |
| `ASUS_USERNAME` / `ASUS_PASSWORD` | – | router login, used only to read the client list; leave the password empty to be asked in the web UI (kept in memory only) |
| `ASUS_VERIFY_TLS` | `true` | set `false` for a self-signed HTTPS certificate |
| `PANORAMA_HOST` / `PANORAMA_PORT` | `0.0.0.0` / `8800` | bind address of `python -m app` (the container image starts that way); adjust the compose `ports:` mapping when you change the port |
| `PANORAMA_ALLOWED_HOSTS` | – | extra host names Panorama may be reached under, e.g. `panorama.example.com,*.router.box` (see [Security](#security)) |
| `PANORAMA_LANGUAGE` | `de` | default UI language, `de` or `en`; the DE/EN button in the HUD switches live and stores the choice per browser |
| `CONFIG_FILE` | `/app/config.yaml` | path to `config.yaml`; falls back to the bundled file when missing |
| `EXTERNAL_NODES_FILE` | `/app/external-nodes.yaml` | path to `external-nodes.yaml`; falls back to the bundled file when missing |
| `LOG_LEVEL` | `INFO` | |

Files:

| File | Content |
|---|---|
| `device-groups.json` | groups picked in a node's details panel; saved next to `config.yaml`, so that folder must be writable by uid 10001 |
| `config.yaml` | groups + colors, poll intervals, pinned node positions |
| `external-nodes.yaml` | devices outside the host (e.g. a GPU box running a model server) |

### Poll intervals and idle mode

The `poll` block in `config.yaml` (all values in seconds, all keys optional):

| Key | Default | Purpose |
|---|---|---|
| `host_seconds` | `3` | host GraphQL API |
| `containers_seconds` | `5` | per-container CPU/RAM/network |
| `router_seconds` | `5` | router throughput |
| `router_clients_seconds` | `60` | router device list |
| `external_seconds` | `15` | health checks of external nodes |
| `broadcast_seconds` | `2` | push interval to the browsers |
| `idle_seconds` | `60` | poll interval of every source while no browser is connected, `0` = pause completely |
| `linger_seconds` | `30` | how long the normal pace continues after the last client left |

The first client after a pause triggers an immediate refresh of all sources and
gets its first image as soon as they answered (3 s at most – sources that are
still missing then are flagged in the HUD). A request to `/api/state` counts as
a short visit, `/healthz` does not: while idle it reports the last known status,
which is up to `idle_seconds` old. With `idle_seconds: 0` it stays at the
status from before the pause. Hidden browser tabs disconnect after 15 s.

### Router (TR-064)

| | needs credentials | provides |
|---|---|---|
| WAN | no | throughput up/down, line type, max rate, uptime, totals |
| Devices | yes | currently connected LAN/WiFi devices |

For the device list enable *Home Network → Network → Network Settings →
"Allow access for applications"* on the router
(menu names vary by model).

## Controls

| Input | Action |
|---|---|
| Drag / scroll | rotate, zoom |
| Hover | highlight a node and its direct connections |
| Click | detail panel |
| `F` | walk mode (WASD, Shift faster, Q/E up/down, Esc back) |
| `L` | labels on/off |
| `G` | group legend |
| `R` | re-roll layout |
| `I` | replay intro animation |
| `C` | center camera |
| `M` | switch the centre between Unraid and the router |
| Space | auto-rotation on/off |

## Architecture

```mermaid
flowchart LR
  subgraph Sources
    H[Host GraphQL API]
    C[Container Engine<br/>via socket proxy]
    R[Router TR-064]
    E[External health checks]
  end
  H & C & R & E --> O[PanoramaHub<br/>one poll loop per source]
  O --> S[SceneState<br/>groups, load, edges]
  S -->|WebSocket every 2 s| B[Browser<br/>WebGL + bloom]
  S -->|/api/state| J[JSON]
```

Collectors run on their own schedule, independent of how many browser tabs are
open, and slow down while there are none (see
[idle mode](#poll-intervals-and-idle-mode)). Grouping, colors and load normalization happen in the backend, so the
scene is reproducible and the client stays dumb.

| Endpoint | Purpose |
|---|---|
| `/` | the scene |
| `/ws` | WebSocket, pushes the scene state every 2 s |
| `/api/state` | the same state as JSON (`curl … \| jq`) |
| `/healthz` | status, mode, node/client counts |

## Security

- **Panorama has no authentication.** Run it on your LAN or behind your VPN /
  reverse proxy with auth. Do not expose it to the internet.
- **Host / Origin check.** To stop other web pages opened in your LAN from
  reading the scene (DNS rebinding, cross-site WebSocket hijacking), Panorama
  only answers to known host names and only accepts WebSocket connections
  whose `Origin` matches the host. Out of the box that is any IP address,
  `localhost` and local names (`tower`, `*.local`, `*.lan`, `*.home.arpa`,
  `*.internal`) – a rebinding attack needs a public domain, and those names
  cannot be registered. Behind a reverse proxy with your own domain (or for
  `*.router.box` names) add the name to `PANORAMA_ALLOWED_HOSTS`. The proxy has to
  pass the original `Host` header through (Nginx Proxy Manager, Traefik and
  Caddy do by default); `X-Forwarded-Host` is ignored on purpose, because
  without a proxy any client could set it. Non-browser clients without an
  `Origin` header (curl, websocat) keep working. `PANORAMA_ALLOWED_HOSTS=*`
  disables the check.
- **Container-engine socket:** access to `/var/run/docker.sock` is effectively
  root on the host. The live compose file therefore puts
  [wollomatic/socket-proxy](https://github.com/wollomatic/socket-proxy) in
  front, which filters by method *and* path: only `GET` on `/_ping`,
  `/version`, `/containers/json` and `/containers/<id>/stats` (optionally with
  a `/v1.xx` prefix) reach the engine. Container inspect (which would reveal
  every container's environment, including API keys), logs, file archives,
  exec and all write calls are rejected. The proxy only accepts connections
  from the Panorama container, sits on an internal network, runs with a
  read-only root filesystem, no capabilities and `no-new-privileges`. Panorama
  itself runs as an unprivileged user and never starts or stops anything.
- Secrets live only in `.env` / your orchestrator's environment, never in the
  compose files or the repo.
- No telemetry, no external calls except to the endpoints you configure.

See [SECURITY.md](SECURITY.md) for reporting vulnerabilities.

### Verify the container socket proxy

After `docker compose -f docker-compose.live.yml up -d`:

```bash
# 1. Allowed vs. blocked endpoints, tested from inside the Panorama container
#    (the only client the proxy accepts). Expect "all good".
docker exec -i homelab-panorama python - < scripts/check_socket_proxy.py

# 2. Any other container is refused outright (403, "forbidden IP"):
docker run --rm --network "$(basename "$PWD")_socket-proxy" curlimages/curl \
  -s -o /dev/null -w '%{http_code}\n' http://socket-proxy:2375/containers/json

# 3. Panorama still gets its metrics:
curl -s http://localhost:8800/healthz   # "container_stats": "<n> Container"
```

The proxy runs as uid 0 *without* capabilities so it can open the root-owned
socket on any host. To run it as `nobody` instead, set
`SOCKET_PROXY_USER=65534:<gid>` in `.env`, where `<gid>` is the group of the
socket (`stat -c %g /var/run/docker.sock`).

## Development

```bash
uv sync
uv run ruff check .
uv run pytest
uv run --with playwright scripts/screenshots.py   # regenerate docs/img from demo mode
uv run python scripts/bench_idle.py   # CPU + upstream requests with/without a client (Linux)
```

## Roadmap

- English UI (i18n)
- Real service-to-service edges from DNS query logs
- More sources: virtualization hosts, plain container hosts, firewalls

## License

[MIT](LICENSE). Bundled third-party code is listed in [THIRD_PARTY.md](THIRD_PARTY.md).
Homelab Panorama is an independent hobby project; no third-party trademarks or
logos are used.
