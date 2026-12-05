# SubGuard

Automated V2ray/Xray subscription testing and management suite built for **Termux on Android**.
It ingests subscription links, de-duplicates nodes, and runs a three-stage real-world testing
pipeline — all from a standard-library Python backend with a locally served dark-mode dashboard.

![stack](https://img.shields.io/badge/python-3.9%2B-blue) ![platform](https://img.shields.io/badge/platform-Termux%20%7C%20Android-brightgreen) ![license](https://img.shields.io/badge/license-MIT-green)

---

## Features

| Feature | Details |
|---|---|
| **Ingestion** | Single links, batch subscriptions, Base64 blobs, Clash YAML, JSON node arrays, raw `vmess://`, `vless://`, `trojan://`, `ss://` URIs |
| **Normalization** | URL-safe / padded Base64 decoding, IPv6 aware host:port parsing, uniform parameter mapping |
| **De-duplication** | SHA-256 signature over `protocol + address + port + UUID/password + cipher` |
| **Stage 1** | Parallel TCP handshake filter (drops dead ports immediately) |
| **Stage 2** | Real proxy handshake via Xray-core, 2+ latency samples, ping **< 500 ms** and jitter filter |
| **Stage 3** | Real download **and** upload of a verifiable minimum byte count. A node is only marked `verified` when *both* directions actually exchange payload — no more "fake 200/204 = verified" |
| **Protocols** | VMess, VLESS, Trojan, Shadowsocks (including TLS, Reality, WebSocket, gRPC, H2, QUIC, mKCP) |
| **Dashboard** | Dark responsive UI on `127.0.0.1`, live SSE progress, latency histogram, node table, one-click export |
| **CLI** | `serve`, `scan`, `export`, `status`, `stop`, `check`, `install` |
| **Dependencies** | No mandatory pip packages. One verified Xray-core binary downloaded by `install.sh` |

### Why Xray-core for the handshake?

Implementing VMess/Reality/TLS handshakes correctly in pure Python is fragile. SubGuard instead
generates a **single temporary Xray config** with one local HTTP inbound and one outbound per node.
Routing rules pin each inbound port to one node, so ordinary HTTP requests become genuine,
protocol-accurate tests (including WebSocket paths, gRPC service names, SNI and Reality keys).
One process handles hundreds of nodes concurrently.

If Xray-core is missing, the pipeline degrades gracefully to TCP/TLS handshake-only probing and
marks those results as `unverified` in the dashboard — no crash, no fake "verified" status.

---

## Installation (Termux)

```bash
pkg update -y && pkg install -y git curl
git clone https://github.com/aishervin/Hybrid_v2ray_scanner.git
cd Hybrid_v2ray_scanner
bash install.sh
```

If you intend to save the exported subscription inside the device storage, grant Termux
shared-storage access once (the installer will remind you):

```bash
termux-setup-storage   # then allow the permission dialog
```

`install.sh` will:

1. Install `python`, `curl`, `ca-certificates`, `unzip`, `coreutils` via `pkg`.
2. Detect the device architecture (`arm64`, `armv7`, `x86_64`).
3. Download the matching Xray-core release asset from GitHub.
4. Verify it against the official `SHA2-256` digest before installing it to `$PREFIX/bin/xray`.
5. Install the `subguard` launcher into `$PREFIX/bin`.

Upgrade later with `bash install.sh --force`. On a non-Termux Linux host, place the repository
anywhere and run the same script — it will use the system Python and write to `/usr/local` only
if you set `PREFIX` yourself.

Verify the installation:

```bash
subguard check
```

---

## Usage

### Web GUI (recommended)

```bash
bash run.sh
# or:  subguard serve --no-browser
```

Open **http://127.0.0.1:8765/** (Termux will try to open it automatically with
`termux-open-url`). The **splitter is the main page** — the test page is a separate,
simple view:

| Page | Purpose |
|---|---|
| `/` | **SHΞN config splitter** (first screen). Paste configs → START → **⚡ CONNECTION TEST → SUBGUARD** |
| `/test.html` | Simple test view with a **live monitor** showing each stage in real time |
| `/dashboard.html` | Full dashboard (graphs, node table, filters) for power users |

> ⚠ **Before starting any test, turn off every other VPN/proxy on the Android device.**
> A second VPN changes the routing and makes latency/throughput results meaningless.
> This warning is displayed directly above the **Start scan** button (and above the splitter's
> **START** button).

Paste subscription URLs into the text area, tune concurrency / ping limit, and press **Start scan**.
Progress streams live. When the scan finishes:

* the clean subscription is written to `~/.subguard/export.txt`
* it is also written to shared device storage at `/sdcard/Download/SubGuard/subscription.txt`
  (when `termux-setup-storage` permission has been granted)
* **Save to device** re-writes the file and shows the exact path
* **Export / Download .txt** downloads the file straight from the panel

The server binds to loopback only — it is not reachable from the local network.

### Config splitter → connection test (recommended flow)

The dashboard button **Open config splitter ☬** serves the included
`core/web/static/splitter.html` (the SHΞN config splitter) at `/splitter.html`.

1. Paste your raw configs / subscription pool into the splitter and press **START**.
2. When it finishes, press the new **⚡ CONNECTION TEST → SUBGUARD** button at the bottom of the
   results box. Every config produced by the splitter is sent directly to `/api/scan` — no copying,
   no file juggling.
3. The browser returns to the dashboard and the three-stage pipeline runs on exactly that output.
4. Download or save the verified result from the panel as described above.

### Terminal CLI

```bash
# Scan one or more subscriptions and write ~/.subguard/export.txt
subguard scan "https://provider.example/sub/abc" \
              "https://provider.example/sub/def"

# Batch from a file, custom limits, raw output
subguard scan --file subs.txt --latency-limit-ms 350 \
              --max-concurrency 120 --format raw --out clean.txt

# Read subscriptions from stdin
cat subs.txt | subguard scan --stdin

# Re-export results from the last scan
subguard export --out clean.txt

# Inspect engine / last results
subguard status
subguard check

# Stop server and probe processes
bash stop.sh        # or: subguard stop
```

### Configuration

Settings live in `~/.subguard/config.json` (created on first run) and can be overridden with
environment variables:

| Variable | Default | Meaning |
|---|---|---|
| `SUBGUARD_PORT` | `8765` | Local dashboard port |
| `SUBGUARD_CONCURRENCY` | `80` | Parallel workers per stage |
| `SUBGUARD_TCP_TIMEOUT` | `3.0` | TCP connect timeout (seconds) |
| `SUBGUARD_HTTP_TIMEOUT` | `9.0` | HTTP probe timeout (seconds) |
| `SUBGUARD_LATENCY_LIMIT` | `500` | Maximum accepted ping (ms) |
| `SUBGUARD_JITTER_LIMIT` | `220` | Maximum accepted ping jitter (ms) |
| `SUBGUARD_LATENCY_SAMPLES` | `2` | Samples per node in stage 2 |
| `SUBGUARD_DOWNLOAD_BYTES` | `65536` | Stage 3 real download size (bytes) |
| `SUBGUARD_UPLOAD_BYTES` | `32768` | Stage 3 real upload size (bytes) |
| `SUBGUARD_MIN_DOWNLOAD` | `32768` | Minimum bytes that must actually arrive before a node is verified |
| `SUBGUARD_MIN_UPLOAD` | `16384` | Minimum bytes that must actually be accepted upstream |
| `SUBGUARD_MIN_KBPS` | `2.0` | Minimum download rate (KB/s) |

> **چرا قبلاً ۷۶ کانفیگ در ۲ ثانیه «تأیید» شد؟** چون قانون قبلی هر درخواست موفق (حتی `200/204`
> خالی) را تأیید میکرد و آپلود اصلاً چک نمیشد. دقیقاً همان فریبی که در مکالمه مطرح شد:
> سیستمهای فیلترینگ به هندشیک و پاسخهای سبک اجازه عبور میدهند ولی بهمحض جریان بایت واقعی،
> کانکشن را درجا میسوزانند («مرگ مغزی»). حالا تأیید فقط زمانی است که **دانلود و آپلود هر دو**
> حداقل بایت واقعی رد و بدل کنند. کانفیگهایی که هندشیک دارند ولی payload واقعی نمیدهند،
> وضعیت `braindead` میگیرند و **به هیچ عنوان صادر نمیشوند** (حتی `unverified` هم صادر نمیشود).
> اسکن طبیعتاً طولانیتر میشود، ولی خروجی دقیقاً همان چیزی است که یک کلاینت واقعی میبیند.
| `SUBGUARD_XRAY` | auto | Explicit path to the `xray` binary |
| `SUBGUARD_SHARED_DIR` | `/sdcard/Download/SubGuard` | Device-storage folder for `subscription.txt` |

Test endpoints default to lightweight HTTP connectivity checks
(`www.google.com/generate_204`, `cp.cloudflare.com`, `speed.cloudflare.com`). Edit `config.json`
to use endpoints reachable in your region.

### REST API

The dashboard is a thin client over these local endpoints:

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/state` | Current status, stats and node results |
| `GET` | `/api/events` | Server-Sent Events stream of live progress |
| `POST` | `/api/scan` | `{"subscriptions": [...], "options": {...}}` |
| `POST` | `/api/cancel` | Request scan cancellation |
| `GET` | `/api/export?format=base64\|raw` | Download the clean subscription |
| `POST` | `/api/stop` | Shut the local server down |
| `GET` | `/api/health` | Health + Xray availability |

Example:

```bash
curl -s http://127.0.0.1:8765/api/state | python3 -m json.tool
curl -s -X POST http://127.0.0.1:8765/api/scan \
  -H 'Content-Type: application/json' \
  -d '{"subscriptions":["https://provider.example/sub/abc"],"options":{"latency_limit_ms":300}}'
```

---

## Project layout

```
subguard/
├── install.sh              # dependency + Xray installer (checksum verified)
├── run.sh / stop.sh        # service wrappers
├── subguard_cli.py         # CLI entry point
├── requirements.txt        # intentionally dependency-free
└── core/
    ├── config.py           # env/JSON configuration
    ├── models.py           # Node model + URI reconstruction
    ├── parser.py           # fetch, decode, parse, normalize
    ├── dedupe.py           # signature-based de-duplication
    ├── events.py           # thread-safe event bus
    ├── xray.py             # Xray config generation + process control
    ├── pipeline.py         # 3-stage testing pipeline
    ├── exporter.py         # clean subscription export
    └── web/
        ├── server.py       # ThreadingHTTPServer + SSE API
        └── static/
            ├── index.html  # main dashboard
            ├── style.css / app.js
            └── splitter.html  # SHΞN config splitter + "Connection test" bridge
```

---

## Sharing on GitHub

The public repository is already published at:

**https://github.com/aishervin/Hybrid_v2ray_scanner**

Clone / install with the two-line command shown at the top of this README. Add a `LICENSE` file
(MIT is used in the badge) if you want explicit reuse terms.

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `xray-core binary not found` | Run `bash install.sh`; check `subguard check` |
| `xray did not open local ports in time` | Inspect `~/.subguard/xray.log`; a malformed node config may be rejected |
| All nodes show `dead` | Check mobile data/firewall, raise `SUBGUARD_TCP_TIMEOUT` |
| All nodes show `slow` / `error` | Test endpoints may be blocked in your region; edit `test_urls` in `~/.subguard/config.json` |
| `engine: handshake-only` badge | Xray is not installed; Stage 2/3 results are not verified |
| Port `8765` already in use | `subguard serve --port 9000` |
| Server keeps running after app close | `bash stop.sh` |

---

## Responsible use

SubGuard is a connectivity-testing utility. Only test subscriptions and proxy nodes that you own
or are explicitly authorized to use. Respect the terms of service of your provider and applicable
local laws. The tool performs ordinary HTTP requests through the configured nodes; it does not
bypass authentication or access unauthorized systems.
