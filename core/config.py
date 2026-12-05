"""Configuration handling for SubGuard.

All settings can be overridden with environment variables prefixed with
``SUBGUARD_`` (e.g. ``SUBGUARD_MAX_CONCURRENCY=64``) or by editing
``~/.subguard/config.json``.
"""
from __future__ import annotations

import json
import os
import random
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Any, Dict


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def default_home() -> Path:
    return Path(os.environ.get("SUBGUARD_HOME", str(Path.home() / ".subguard")))


@dataclass
class Config:
    """Runtime configuration."""

    # Web server
    listen_host: str = "127.0.0.1"
    listen_port: int = field(default_factory=lambda: _env_int("SUBGUARD_PORT", 8765))
    open_browser: bool = field(default_factory=lambda: _env_bool("SUBGUARD_OPEN_BROWSER", True))

    # Pipeline tuning
    max_concurrency: int = field(default_factory=lambda: _env_int("SUBGUARD_CONCURRENCY", 80))
    tcp_timeout: float = field(default_factory=lambda: _env_float("SUBGUARD_TCP_TIMEOUT", 3.0))
    http_timeout: float = field(default_factory=lambda: _env_float("SUBGUARD_HTTP_TIMEOUT", 9.0))
    latency_limit_ms: float = field(default_factory=lambda: _env_float("SUBGUARD_LATENCY_LIMIT", 500.0))
    jitter_limit_ms: float = field(default_factory=lambda: _env_float("SUBGUARD_JITTER_LIMIT", 220.0))
    latency_samples: int = field(default_factory=lambda: _env_int("SUBGUARD_LATENCY_SAMPLES", 2))
    download_bytes: int = field(default_factory=lambda: _env_int("SUBGUARD_DOWNLOAD_BYTES", 65536))
    upload_bytes: int = field(default_factory=lambda: _env_int("SUBGUARD_UPLOAD_BYTES", 32768))
    min_download_bytes: int = field(default_factory=lambda: _env_int("SUBGUARD_MIN_DOWNLOAD", 32768))
    min_upload_bytes: int = field(default_factory=lambda: _env_int("SUBGUARD_MIN_UPLOAD", 16384))
    min_throughput_kbps: float = field(default_factory=lambda: _env_float("SUBGUARD_MIN_KBPS", 2.0))

    # Real payload endpoints.  Latency itself is measured with a small real
    # GET (a 204 has no body, so it cannot prove a working connection).  The
    # payload endpoints below return/accept a verifiable number of bytes.
    test_urls: list = field(default_factory=lambda: [
        "http://www.cloudflare.com/robots.txt",
        "http://www.google.com/robots.txt",
    ])
    download_url: str = "http://speed.cloudflare.com/__down"
    upload_url: str = "http://speed.cloudflare.com/__up"

    # Xray
    xray_path: str = ""
    tls_insecure: bool = field(default_factory=lambda: _env_bool("SUBGUARD_TLS_INSECURE", False))
    xray_start_timeout: float = 12.0
    proxy_port_base: int = 0  # 0 = choose a random safe base

    # Paths / device storage
    home: Path = field(default_factory=default_home)
    shared_storage_dir: str = field(
        default_factory=lambda: os.environ.get("SUBGUARD_SHARED_DIR", "/sdcard/Download/SubGuard")
    )

    def __post_init__(self) -> None:
        self.home = Path(self.home)
        self.home.mkdir(parents=True, exist_ok=True)
        if not self.proxy_port_base:
            self.proxy_port_base = random.randint(21000, 40000)
        self.max_concurrency = max(1, min(512, self.max_concurrency))
        self.latency_samples = max(1, min(5, self.latency_samples))

    # ------------------------------------------------------------------
    @property
    def config_path(self) -> Path:
        return self.home / "config.json"

    @property
    def state_path(self) -> Path:
        return self.home / "state.json"

    @property
    def export_path(self) -> Path:
        return self.home / "export.txt"

    @property
    def device_export_path(self) -> Path:
        return Path(self.shared_storage_dir) / "subscription.txt"

    def save_export(self, text: str) -> tuple[Path, Path | None, str]:
        """Write the subscription locally and (when possible) to shared storage.

        Returns ``(local_path, device_path_or_None, warning_or_empty)``.
        """
        self.export_path.parent.mkdir(parents=True, exist_ok=True)
        self.export_path.write_text(text, encoding="utf-8")
        device_path = self.device_export_path
        warning = ""
        try:
            device_path.parent.mkdir(parents=True, exist_ok=True)
            device_path.write_text(text, encoding="utf-8")
        except OSError as exc:
            warning = f"could not write to device storage ({exc})"
            device_path = None
        return self.export_path, device_path, warning

    @property
    def pid_path(self) -> Path:
        return self.home / "server.pid"

    @property
    def log_path(self) -> Path:
        return self.home / "server.log"

    @property
    def xray_log_path(self) -> Path:
        return self.home / "xray.log"

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["home"] = str(self.home)
        return d

    def save(self) -> None:
        self.config_path.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: Path | None = None, **overrides: Any) -> "Config":
        path = path or default_home() / "config.json"
        data: Dict[str, Any] = {}
        if path.exists():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    data = loaded
            except (OSError, json.JSONDecodeError):
                data = {}
        known = {f.name for f in fields(cls)}
        data.update({k: v for k, v in overrides.items() if k in known})
        if "home" not in overrides:
            data.pop("home", None)
        return cls(**{k: v for k, v in data.items() if k in known})
