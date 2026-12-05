"""Node data model with URI reconstruction for clean exports."""
from __future__ import annotations

import base64
import hashlib
import json
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Optional
from urllib.parse import quote, urlencode

SUPPORTED_PROTOCOLS = {"vmess", "vless", "trojan", "shadowsocks"}


@dataclass
class Node:
    """A single normalized proxy node."""

    protocol: str
    name: str
    address: str
    port: int
    uuid: str = ""
    password: str = ""
    params: Dict[str, str] = field(default_factory=dict)
    raw: str = ""
    source: str = ""

    # Test results -----------------------------------------------------
    tcp_ok: bool = False
    tcp_ms: Optional[float] = None
    latency_ms: Optional[float] = None
    jitter_ms: Optional[float] = None
    download_kbps: Optional[float] = None
    upload_kbps: Optional[float] = None
    download_bytes: int = 0
    upload_bytes: int = 0
    status: str = "pending"  # pending | dead | slow | verified | unverified | error
    note: str = ""

    # ------------------------------------------------------------------
    @property
    def identity(self) -> str:
        return self.uuid or self.password

    @property
    def signature(self) -> str:
        payload = "|".join(
            [
                self.protocol,
                (self.address or "").strip().lower().rstrip("."),
                str(int(self.port or 0)),
                self.identity,
                self.params.get("method", ""),
            ]
        ).encode("utf-8", "replace")
        return hashlib.sha256(payload).hexdigest()[:16]

    @property
    def security(self) -> str:
        return (self.params.get("security") or "none").lower()

    @property
    def network(self) -> str:
        net = (self.params.get("network") or self.params.get("type") or "raw").lower()
        return {"tcp": "raw", "http": "h2"}.get(net, net)

    @property
    def display_address(self) -> str:
        if ":" in self.address and not self.address.startswith("["):
            return f"[{self.address}]:{self.port}"
        return f"{self.address}:{self.port}"

    def to_dict(self, with_raw: bool = False) -> Dict[str, Any]:
        d = asdict(self)
        d["signature"] = self.signature
        if not with_raw:
            d.pop("raw", None)
        for key in ("tcp_ms", "latency_ms", "jitter_ms", "download_kbps", "upload_kbps"):
            if d.get(key) is not None:
                d[key] = round(float(d[key]), 2)
        return d

    # ------------------------------------------------------------------
    def export_uri(self) -> str:
        """Rebuild a canonical subscription URI (falls back to original raw)."""
        if self.raw and self.raw.startswith(("vmess://", "vless://", "trojan://", "ss://")):
            return self.raw
        p = self.params
        if self.protocol == "vmess":
            obj: Dict[str, Any] = {
                "v": "2",
                "ps": self.name,
                "add": self.address,
                "port": str(self.port),
                "id": self.uuid,
                "aid": int(p.get("aid") or 0),
                "net": p.get("network") or p.get("type") or "raw",
                "type": p.get("header") or "none",
                "host": p.get("host") or "",
                "path": p.get("path") or "",
                "tls": p.get("security") if p.get("security") in ("tls", "reality") else "",
            }
            if p.get("sni"):
                obj["sni"] = p["sni"]
            if p.get("scy"):
                obj["scy"] = p["scy"]
            blob = base64.b64encode(json.dumps(obj, separators=(",", ":")).encode()).decode()
            return f"vmess://{blob}"
        if self.protocol in ("vless", "trojan"):
            scheme = self.protocol
            userinfo = quote(self.uuid if scheme == "vless" else self.password, safe="")
            q: Dict[str, str] = {}
            key_map = {
                "network": "type", "security": "security", "sni": "sni",
                "host": "host", "path": "path", "flow": "flow",
                "pbk": "pbk", "sid": "sid", "spx": "spx", "fp": "fp", "alpn": "alpn",
                "serviceName": "serviceName", "header": "headerType",
            }
            for src, dst in key_map.items():
                val = p.get(src)
                if val and val not in ("none", "raw", ""):
                    q[dst] = val
            host = self.address
            if ":" in host and not host.startswith("["):
                host = f"[{host}]"
            netloc = f"{userinfo}@{host}:{self.port}"
            query = ("?" + urlencode(q)) if q else ""
            frag = ("#" + quote(self.name, safe="")) if self.name else ""
            return f"{scheme}://{netloc}{query}{frag}"
        if self.protocol == "shadowsocks":
            method = p.get("method", "aes-128-gcm")
            cred = base64.b64encode(f"{method}:{self.password}".encode()).decode()
            host = self.address
            if ":" in host and not host.startswith("["):
                host = f"[{host}]"
            frag = ("#" + quote(self.name, safe="")) if self.name else ""
            return f"ss://{cred}@{host}:{self.port}{frag}"
        return self.raw
