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

<p dir="rtl" align="right"><bdi dir="ltr">Hybrid Scanner</bdi> ابزاری برای استخراج، مرتب‌سازی و سنجش واقعی کانفیگ‌های <bdi dir="ltr">V2Ray</bdi> و <bdi dir="ltr">Xray</bdi> است که با تمرکز بر اجرای ساده در <bdi dir="ltr">Termux</bdi> و اندروید ساخته شده است.</p>

<p dir="rtl" align="right">پنل تحت وب، کانفیگ‌ها را دریافت می‌کند و با یک فرایند سه‌مرحله‌ای، از اتصال <bdi dir="ltr">TCP</bdi> تا بررسی تأخیر و تبادل واقعی داده، کانفیگ‌های قابل‌استفاده را جدا می‌کند.</p>

</div>

## ویژگی‌ها

<ul dir="rtl" align="right">
  <li dir="rtl"><b>دریافت از چند منبع:</b> آدرس اشتراک، لینک خام، <bdi dir="ltr">Base64</bdi>، فایل‌های <bdi dir="ltr">Clash YAML</bdi> و <bdi dir="ltr">JSON</bdi>.</li>
  <li dir="rtl"><b>پشتیبانی از پروتکل‌ها:</b> <bdi dir="ltr">VMess</bdi>، <bdi dir="ltr">VLESS</bdi>، <bdi dir="ltr">Trojan</bdi> و <bdi dir="ltr">Shadowsocks</bdi>.</li>
  <li dir="rtl"><b>پردازش هوشمند:</b> یکسان‌سازی داده‌ها، پشتیبانی از <bdi dir="ltr">IPv6</bdi> و حذف موارد تکراری.</li>
  <li dir="rtl"><b>آزمایش سه‌مرحله‌ای:</b> اتصال <bdi dir="ltr">TCP</bdi>، سنجش تأخیر با <bdi dir="ltr">Xray</bdi> و آزمایش واقعی دانلود و آپلود.</li>
  <li dir="rtl"><b>خروجی تأییدشده:</b> فقط کانفیگ‌هایی ذخیره می‌شوند که مرحله نهایی انتقال داده را با موفقیت پشت سر بگذارند.</li>
  <li dir="rtl"><b>پنل زنده:</b> نمایش پیشرفت و آمار اسکن، کپی در کلیپ‌بورد و دریافت فایل <bdi dir="ltr">TXT</bdi>.</li>
  <li dir="rtl"><b>مناسب ترموکس:</b> هسته‌ی سبک مبتنی بر <bdi dir="ltr">Python</bdi> بدون وابستگی اجباری به بسته‌های <bdi dir="ltr">pip</bdi>.</li>
</ul>

## Web interface

<div dir="rtl" align="right">
  <p dir="rtl"><bdi dir="ltr"><strong>START</strong></bdi> — واردکردن و استخراج کانفیگ‌ها</p>
  <p dir="rtl"><bdi dir="ltr"><strong>HYBRID SCAN</strong></bdi> — اجرای آزمایش چندمرحله‌ای</p>
  <p dir="rtl"><bdi dir="ltr"><strong>COPY / DOWNLOAD</strong></bdi> — دریافت خروجی تأییدشده</p>
</div>

<p dir="rtl" align="right">پنل وب به‌صورت محلی در نشانی <bdi dir="ltr"><code>http://127.0.0.1:8765/</code></bdi> اجرا می‌شود و در شبکه‌ی محلی منتشر نمی‌شود.</p>

## Installation

```bash
pkg update -y && pkg install -y git curl
git clone https://github.com/aishervin/Hybrid_v2ray_scanner.git
cd Hybrid_v2ray_scanner
bash install.sh
```

<p dir="rtl" align="right">برای ذخیره‌ی خروجی در حافظه‌ی مشترک اندروید، فقط یک‌بار مجوز دسترسی را فعال کنید:</p>

```bash
termux-setup-storage
```

## Run

<p dir="rtl" align="right">برای اجرای پنل وب:</p>

```bash
bash run.sh
```

<p dir="rtl" align="right">سپس این نشانی را در مرورگر باز کنید:</p>

```text
http://127.0.0.1:8765/
```

<p dir="rtl" align="right">برای متوقف‌کردن سرویس:</p>

```bash
bash stop.sh
```

<p dir="rtl" align="right">نصب‌کننده نسخه‌ی سازگار <bdi dir="ltr">Xray-core</bdi> را دریافت می‌کند و پیش از نصب، صحت آن را با بررسی چک‌سام رسمی <bdi dir="ltr">SHA-256</bdi> می‌سنجد.</p>

## How the scan works

| Stage | Test | Purpose |
|---|---|---|
| 01 · TCP | TCP connection | Remove unreachable nodes |
| 02 · Latency | Xray-core proxy request | Measure real proxy response |
| 03 · Payload | Download + upload | Confirm actual two-way data transfer |

<p dir="rtl" align="right">پاسخ موفق یک درخواست سبک <bdi dir="ltr">HTTP</bdi> به‌تنهایی به معنی تأیید کانفیگ نیست؛ مرحله‌ی پایانی باید انتقال واقعی داده را در هر دو جهت، یعنی دانلود و آپلود، با موفقیت انجام دهد.</p>

## Output

<p dir="rtl" align="right">کانفیگ‌های تأییدشده در مسیرهای زیر ذخیره می‌شوند:</p>

- `~/.subguard/export.txt`
- `/sdcard/Download/SubGuard/subscription.txt` (when shared-storage permission is available)

<p dir="rtl" align="right">برای حفظ سازگاری با نسخه‌های قبلی، اجراکننده‌ی <bdi dir="ltr"><code>subguard</code></bdi> و مسیرهای ذخیره‌سازی قدیمی حفظ شده‌اند؛ نام و هویت اصلی پروژه <bdi dir="ltr"><strong>Hybrid Scanner</strong></bdi> است.</p>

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

<p dir="rtl" align="right">از این ابزار فقط برای آزمایش کانفیگ‌ها و اشتراک‌هایی استفاده کنید که مالک آن‌ها هستید یا مجوز بررسی‌شان را دارید. همچنین شرایط ارائه‌دهنده‌ی سرویس و قوانین مربوطه را رعایت کنید.</p>

## Full interface preview

<p dir="rtl" align="right">نمای کامل رابط کاربری در مرورگر موبایل در تصویر زیر آمده است. برای مشاهده‌ی تصویر در اندازه‌ی اصلی، روی آن بزنید.</p>

<div align="center">
  <a href="https://raw.githubusercontent.com/aishervin/Hybrid_v2ray_scanner/main/docs/assets/Screenshot_20261206_030411_com_brave_browser_CustomTabActivity.jpg">
    <img src="https://raw.githubusercontent.com/aishervin/Hybrid_v2ray_scanner/main/docs/assets/Screenshot_20261206_030411_com_brave_browser_CustomTabActivity.jpg" alt="Hybrid Scanner — full-length mobile web interface screenshot" width="380" />
  </a>
  <br />
  <sub>تصویر کامل صفحه · مرورگر موبایل · برای مشاهده با وضوح اصلی لمس کنید</sub>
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
