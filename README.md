<div align="center">
  <img src="https://raw.githubusercontent.com/aishervin/Oh-My-Harness/main/docs/assets/Picsart_26-08-12_03-35-27-014.png" alt="SHΞN emblem" width="112" />
  <br />
  <img src="https://raw.githubusercontent.com/aishervin/Hybrid_v2ray_scanner/main/docs/assets/hybrid-scanner-banner.svg" alt="SHΞN — Hybrid Scanner" width="100%" />
  <br />

  <h1>Hybrid Scanner</h1>
  <p><strong>SHΞN™ · V2Ray / Xray Subscription Analyzer</strong></p>

  <p>
    <img src="https://img.shields.io/badge/Python-3.9%2B-ff7a00?style=for-the-badge&logo=python&logoColor=white" alt="Python" />
    <img src="https://img.shields.io/badge/Termux-Android-ff7a00?style=for-the-badge&logo=android&logoColor=white" alt="Termux Android" />
    <img src="https://img.shields.io/badge/Xray_Core-powered-ff7a00?style=for-the-badge" alt="Xray Core" />
    <img src="https://img.shields.io/badge/License-MIT-8b5cf6?style=for-the-badge" alt="MIT License" />
  </p>

  <p>
    <a href="https://github.com/aishervin/Hybrid_v2ray_scanner">Repository</a>
    ·
    <a href="https://github.com/aishervin/Hybrid_v2ray_scanner/issues">Report an issue</a>
    ·
    <a href="https://t.me/shervini">Telegram</a>
  </p>
</div>

---

<div dir="rtl" align="right">

## درباره‌ی پروژه

**Hybrid Scanner** ابزاری برای استخراج، مرتب‌سازی و سنجش واقعی کانفیگ‌های V2Ray و Xray است که با تمرکز بر اجرای ساده در **Termux و اندروید** ساخته شده است.

پنل تحت وب آن، کانفیگ‌ها را دریافت می‌کند و با یک فرایند سه‌مرحله‌ای از اتصال TCP تا بررسی تأخیر و تبادل واقعی داده، کانفیگ‌های قابل‌استفاده را جدا می‌کند.

</div>

## Features

- **Multi-source input:** subscription URLs, raw links, Base64, Clash YAML and JSON.
- **Protocol support:** VMess, VLESS, Trojan and Shadowsocks.
- **Smart parsing:** normalization, IPv6-aware parsing and duplicate removal.
- **Three-stage testing:** TCP handshake → Xray latency test → real download/upload payload.
- **Verified-only export:** only nodes that pass the final payload check are included.
- **Live web panel:** progress monitor, scan statistics, clipboard copy and TXT download.
- **Termux-friendly:** lightweight Python backend; no mandatory pip dependencies.

## Web interface

<div align="center">
  <p><strong>START</strong> · واردکردن و استخراج کانفیگ‌ها</p>
  <p><strong>HYBRID SCAN</strong> · اجرای تست چندمرحله‌ای</p>
  <p><strong>COPY / DOWNLOAD</strong> · دریافت خروجی تأییدشده</p>
</div>

> The web panel is served locally at `http://127.0.0.1:8765/`. It is not exposed to your local network.

## Installation

```bash
pkg update -y && pkg install -y git curl
git clone https://github.com/aishervin/Hybrid_v2ray_scanner.git
cd Hybrid_v2ray_scanner
bash install.sh
```

To export files to shared Android storage, grant permission once:

```bash
termux-setup-storage
```

## Run

Start the web panel:

```bash
bash run.sh
```

Then open:

```text
http://127.0.0.1:8765/
```

Stop the service:

```bash
bash stop.sh
```

The installer downloads the matching Xray-core binary and verifies its official SHA-256 checksum before installation.

## How the scan works

| Stage | Test | Purpose |
|---|---|---|
| 01 · TCP | TCP connection | Remove unreachable nodes |
| 02 · Latency | Xray-core proxy request | Measure real proxy response |
| 03 · Payload | Download + upload | Confirm actual two-way data transfer |

A successful lightweight HTTP response alone does **not** make a node verified. The final stage requires real payload transfer in both directions.

## Output

Verified configurations are saved to:

- `~/.subguard/export.txt`
- `/sdcard/Download/SubGuard/subscription.txt` (when shared-storage permission is available)

The existing `subguard` launcher and storage paths are retained for compatibility; the project name and README branding are **Hybrid Scanner**.

## Local API

| Method | Endpoint | Description |
|---|---|---|
| GET | `/api/health` | Engine health |
| GET | `/api/state` | Current scan state |
| GET | `/api/events` | Live scan events |
| POST | `/api/scan` | Start a scan |
| POST | `/api/cancel` | Cancel a scan |
| GET | `/api/verified` | Verified configurations |
| GET | `/api/export` | Export results |

## Responsible use

Use this tool only with proxy configurations and subscriptions you own or are authorized to test. Follow your provider's terms and applicable laws.

## Full interface preview

The complete mobile browser view is shown below. Open the image to inspect the original full-size screenshot.

<div align="center">
  <a href="https://raw.githubusercontent.com/aishervin/Hybrid_v2ray_scanner/main/docs/assets/Screenshot_20261206_030411_com_brave_browser_CustomTabActivity.jpg">
    <img src="https://raw.githubusercontent.com/aishervin/Hybrid_v2ray_scanner/main/docs/assets/Screenshot_20261206_030411_com_brave_browser_CustomTabActivity.jpg" alt="Hybrid Scanner — full-length mobile web interface screenshot" width="380" />
  </a>
  <br />
  <sub>Full-page screenshot · Mobile browser · Tap to open full resolution</sub>
</div>

---

<div align="center">
  <strong>☬ Exclusive SHΞN™ Made</strong>
  <br /><br />
  <a href="https://github.com/aishervin">GitHub</a>
  ·
  <a href="https://t.me/shervini">Telegram</a>
  ·
  <a href="https://x.com/shervinonx">X</a>
  <br /><br />
  <sub>Designed and crafted by SHΞЯVIN™</sub>
</div>
