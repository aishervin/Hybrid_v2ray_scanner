"""Xray-core backed real protocol probing engine.

Instead of guessing protocol handshakes in Python, SubGuard starts one local
Xray-core process with an HTTP inbound and an outbound for every surviving
node.  Routing rules pin each inbound port to exactly one outbound, so a
normal HTTP client can exercise the *real* Vmess/Vless/Trojan/Shadowsocks
handshake (including TLS, Reality, WebSocket, gRPC, H2, QUIC and mKCP).
"""
from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import time
from pathlib import Path
from typing import Dict, List, Optional

from .config import Config
from .models import Node


class XrayError(RuntimeError):
    pass


def find_xray_binary(explicit: str = "") -> str:
    candidates = [
        explicit,
        os.environ.get("SUBGUARD_XRAY", ""),
        shutil.which("xray") or "",
        os.environ.get("PREFIX", "") + "/bin/xray",
        str(Path.home() / ".local" / "bin" / "xray"),
        str(Path.home() / "subguard" / "bin" / "xray"),
        "/usr/local/bin/xray",
        "/usr/bin/xray",
    ]
    for candidate in candidates:
        if candidate and os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return candidate
    return ""


class XrayEngine:
    """Manage a temporary Xray instance for the test pipeline."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.binary = find_xray_binary(config.xray_path)
        self.proc: Optional[subprocess.Popen] = None
        self.config_path: Path = config.home / "xray-config.json"
        self.log_handle = None
        self.proxy_map: Dict[str, str] = {}
        self._port_map: Dict[str, int] = {}

    # ------------------------------------------------------------------
    @property
    def available(self) -> bool:
        return bool(self.binary)

    # ------------------------------------------------------------------
    @staticmethod
    def _stream_settings(node: Node) -> Dict:
        p = node.params
        network = node.network
        if network not in {"raw", "ws", "h2", "grpc", "quic", "kcp"}:
            network = "raw"
        security = node.security
        if security not in {"tls", "reality"}:
            security = "none"

        stream: Dict = {"network": network, "security": security}
        sni = p.get("sni") or node.address
        fp = p.get("fp") or ""
        alpn = [a for a in (p.get("alpn") or "").split(",") if a]

        if security == "tls":
            tls: Dict = {"serverName": sni, "allowInsecure": True}
            if fp:
                tls["fingerprint"] = fp
            if alpn:
                tls["alpn"] = alpn
            stream["tlsSettings"] = tls
        elif security == "reality":
            stream["realitySettings"] = {
                "serverName": sni,
                "publicKey": p.get("pbk") or "",
                "shortId": p.get("sid") or "",
                "spiderX": p.get("spx") or "/",
                "fingerprint": fp or "chrome",
            }

        header = (p.get("header") or "").lower()
        if network == "raw":
            if header and header != "none":
                stream["tcpSettings"] = {
                    "header": {
                        "type": header,
                        "request": {
                            "version": "1.1",
                            "method": "GET",
                            "path": ["/"],
                            "headers": {
                                "Host": ["www.cloudflare.com"],
                                "User-Agent": ["Mozilla/5.0 (Linux; Android)"],
                                "Accept": ["*/*"],
                            },
                        },
                    }
                }
        elif network == "ws":
            stream["wsSettings"] = {
                "path": p.get("path") or "/",
                "headers": {"Host": p.get("host") or sni},
            }
        elif network == "h2":
            stream["httpSettings"] = {
                "host": [p.get("host") or sni],
                "path": p.get("path") or "/",
            }
        elif network == "grpc":
            stream["grpcSettings"] = {
                "serviceName": p.get("serviceName") or "",
                "multiMode": False,
            }
        elif network == "quic":
            stream["quicSettings"] = {
                "security": p.get("quicSecurity") or "none",
                "key": p.get("key") or "",
                "header": {"type": header or "none"},
            }
        elif network == "kcp":
            stream["kcpSettings"] = {
                "mtu": 1350,
                "tti": 50,
                "uplinkCapacity": 12,
                "downlinkCapacity": 100,
                "congestion": False,
                "readBufferSize": 1,
                "writeBufferSize": 1,
                "header": {"type": header or "none"},
            }
        return stream

    @classmethod
    def build_outbound(cls, node: Node, tag: str) -> Dict:
        out: Dict = {"tag": tag, "protocol": node.protocol, "streamSettings": cls._stream_settings(node)}
        if node.protocol == "vmess":
            security = node.params.get("scy") or "auto"
            out["settings"] = {
                "vnext": [{
                    "address": node.address,
                    "port": node.port,
                    "users": [{
                        "id": node.uuid,
                        "alterId": int(node.params.get("aid") or 0),
                        "security": security,
                    }],
                }]
            }
        elif node.protocol == "vless":
            flow = node.params.get("flow") or ""
            if flow and not flow.startswith("xtls-"):
                flow = ""
            out["settings"] = {
                "vnext": [{
                    "address": node.address,
                    "port": node.port,
                    "users": [{
                        "id": node.uuid,
                        "encryption": node.params.get("encryption") or "none",
                        "flow": flow,
                    }],
                }]
            }
        elif node.protocol == "trojan":
            out["settings"] = {
                "servers": [{
                    "address": node.address,
                    "port": node.port,
                    "password": node.password,
                    "email": "probe@subguard.local",
                }]
            }
        elif node.protocol == "shadowsocks":
            out["settings"] = {
                "servers": [{
                    "address": node.address,
                    "port": node.port,
                    "method": node.params.get("method") or "aes-128-gcm",
                    "password": node.password,
                }]
            }
        return out

    # ------------------------------------------------------------------
    def _allocate_ports(self, count: int) -> List[int]:
        base = self.config.proxy_port_base
        for attempt in range(40):
            ports = [base + attempt * 300 + i for i in range(count)]
            if all(p < 65535 for p in ports):
                free = True
                for port in ports:
                    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                        try:
                            sock.bind(("127.0.0.1", port))
                        except OSError:
                            free = False
                            break
                if free:
                    return ports
        raise XrayError("could not allocate local proxy ports")

    def build_config(self, nodes: List[Node], ports: List[int]) -> Dict:
        inbounds: List[Dict] = []
        outbounds: List[Dict] = []
        rules: List[Dict] = []
        self._port_map = {}
        self.proxy_map = {}
        for node, port in zip(nodes, ports):
            sig = node.signature
            inbounds.append({
                "tag": f"in-{sig}",
                "listen": "127.0.0.1",
                "port": port,
                "protocol": "http",
                "settings": {"auth": "noauth", "udp": False, "allowTransparent": False},
            })
            outbounds.append(self.build_outbound(node, f"out-{sig}"))
            rules.append({
                "type": "field",
                "inboundTag": [f"in-{sig}"],
                "outboundTag": f"out-{sig}",
            })
            self._port_map[sig] = port
            self.proxy_map[sig] = f"http://127.0.0.1:{port}"
        outbounds.append({"tag": "direct", "protocol": "freedom", "settings": {}})
        outbounds.append({"tag": "block", "protocol": "blackhole", "settings": {}})
        return {
            "log": {"loglevel": "warning"},
            "inbounds": inbounds,
            "outbounds": outbounds,
            "routing": {"domainStrategy": "AsIs", "rules": rules},
        }

    # ------------------------------------------------------------------
    def start(self, nodes: List[Node]) -> Dict[str, str]:
        """Start Xray and return ``{node_signature: http_proxy_url}``."""
        if not nodes:
            return {}
        if not self.available:
            raise XrayError("xray-core binary not found (run ./install.sh)")

        ports = self._allocate_ports(len(nodes))
        cfg = self.build_config(nodes, ports)
        self.config_path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        try:
            self.log_handle = open(self.config.home / "xray.log", "wb")
        except OSError:
            self.log_handle = subprocess.DEVNULL
        try:
            self.proc = subprocess.Popen(
                [self.binary, "run", "-c", str(self.config_path)],
                stdout=self.log_handle,
                stderr=subprocess.STDOUT,
                stdin=subprocess.DEVNULL,
                start_new_session=True,
            )
        except OSError as exc:
            raise XrayError(f"failed to start xray: {exc}") from exc

        deadline = time.monotonic() + self.config.xray_start_timeout
        while time.monotonic() < deadline:
            if self.proc.poll() is not None:
                raise XrayError(f"xray exited with code {self.proc.returncode}: {self._log_tail()}")
            if all(self._port_open(p) for p in ports):
                return self.proxy_map
            time.sleep(0.2)
        self.stop()
        raise XrayError(f"xray did not open local ports in time: {self._log_tail()}")

    @staticmethod
    def _port_open(port: int) -> bool:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.3):
                return True
        except OSError:
            return False

    def _log_tail(self, lines: int = 12) -> str:
        path = self.config.home / "xray.log"
        try:
            data = path.read_text(encoding="utf-8", errors="replace").splitlines()
            return " | ".join(data[-lines:])
        except OSError:
            return "(no log)"

    def stop(self) -> None:
        proc = self.proc
        self.proc = None
        if proc is None or proc.poll() is not None:
            self._close_log()
            return
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            proc.terminate()
        try:
            proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                proc.kill()
            proc.wait(timeout=2)
        self._close_log()

    def _close_log(self) -> None:
        if self.log_handle and self.log_handle is not subprocess.DEVNULL:
            try:
                self.log_handle.close()
            except OSError:
                pass
        self.log_handle = None

    def __enter__(self) -> "XrayEngine":
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()
