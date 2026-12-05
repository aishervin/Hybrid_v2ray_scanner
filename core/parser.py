"""Subscription fetching, decoding and normalization.

Supported inputs:
  * plain subscription URLs (fetch -> base64 / raw text)
  * raw node URIs (vmess://, vless://, trojan://, ss://)
  * base64 blobs (standard / url-safe, with or without padding)
  * Clash YAML ``proxies:`` blocks
  * JSON arrays of proxy objects (Clash / sing-box style)
"""
from __future__ import annotations

import base64
import json
import re
import ssl
import urllib.error
import urllib.request
from typing import Any, Dict, Iterable, List, Optional
from urllib.parse import parse_qs, unquote, urlsplit

from .models import Node, SUPPORTED_PROTOCOLS

SCHEMES = ("vmess://", "vless://", "trojan://", "trojan-go://", "ss://", "ssr://")
B64_RE = re.compile(r"^[A-Za-z0-9+/_=-]{16,}$")


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def fix_b64(value: str) -> str:
    value = value.strip().replace("-", "+").replace("_", "/")
    return value + "=" * (-len(value) % 4)


def b64decode(value: str) -> str:
    return base64.b64decode(fix_b64(value)).decode("utf-8", "replace")


def looks_like_b64(value: str) -> bool:
    return bool(B64_RE.match(value.strip())) and not value.strip().startswith(SCHEMES)


def split_hostport(value: str) -> tuple[str, int]:
    """Parse ``host:port`` including bracketed IPv6 addresses."""
    value = value.strip()
    if value.startswith("["):
        end = value.find("]")
        if end == -1:
            raise ValueError("unclosed IPv6 bracket")
        host = value[1:end]
        rest = value[end + 1:].lstrip(":")
    else:
        if value.count(":") >= 2:  # unbracketed IPv6, no port
            host, rest = value, ""
        else:
            host, _, rest = value.partition(":")
    try:
        port = int(rest or 80)
    except ValueError as exc:
        raise ValueError(f"invalid port in {value!r}") from exc
    if not 1 <= port <= 65535:
        raise ValueError(f"port out of range: {port}")
    return host, port


def _flatten_qs(query: str) -> Dict[str, str]:
    parsed = parse_qs(query, keep_blank_values=True)
    return {k: (v[0] if v else "") for k, v in parsed.items()}


def _stream_params(q: Dict[str, str]) -> Dict[str, str]:
    """Normalize query parameters into SubGuard's internal keys."""
    security = (q.get("security") or q.get("tls") or "none").lower()
    if security in ("auto", "1", "true", "yes"):
        security = "tls"
    return {
        "network": (q.get("type") or q.get("network") or "raw").lower(),
        "security": security,
        "host": q.get("host") or q.get("Host") or "",
        "path": q.get("path") or "",
        "sni": q.get("sni") or q.get("serverName") or q.get("servername") or "",
        "fp": q.get("fp") or "",
        "alpn": q.get("alpn") or "",
        "pbk": q.get("pbk") or "",
        "sid": q.get("sid") or "",
        "spx": q.get("spx") or "",
        "flow": q.get("flow") or "",
        "header": q.get("headerType") or q.get("header") or "",
        "serviceName": q.get("serviceName") or q.get("service-name") or "",
        "quicSecurity": q.get("quicSecurity") or "",
        "key": q.get("key") or "",
        "aid": q.get("aid") or "0",
    }


# ---------------------------------------------------------------------------
# Fetch
# ---------------------------------------------------------------------------
def fetch_subscription(url: str, timeout: float = 15.0) -> str:
    """Fetch a subscription URL and return the decoded text body."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "SubGuard/1.0 (Termux; +https://github.com/)",
            "Accept": "*/*",
            "Accept-Encoding": "identity",
        },
    )
    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
        raw = resp.read(8 * 1024 * 1024)
    for encoding in ("utf-8", "gb18030", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


# ---------------------------------------------------------------------------
# Individual URI parsers
# ---------------------------------------------------------------------------
def _parse_vmess(uri: str, source: str = "") -> Optional[Node]:
    payload = uri[len("vmess://"):]
    try:
        text = b64decode(payload)
    except Exception:
        return None
    text = text.strip()
    if text.startswith(SCHEMES):
        return parse_uri(text, source)
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        return None
    if not isinstance(obj, dict):
        return None
    address = str(obj.get("add") or obj.get("address") or "").strip()
    port_raw = obj.get("port") or obj.get("p") or 80
    try:
        port = int(port_raw)
    except (TypeError, ValueError):
        return None
    if not address or not 1 <= port <= 65535:
        return None
    q = {
        "type": str(obj.get("net") or "raw"),
        "security": "tls" if obj.get("tls") in ("tls", "1", True, "true") else "none",
        "host": str(obj.get("host") or ""),
        "path": str(obj.get("path") or ""),
        "headerType": str(obj.get("type") or ""),
        "sni": str(obj.get("sni") or ""),
        "alpn": str(obj.get("alpn") or ""),
        "fp": str(obj.get("fp") or ""),
        "aid": str(obj.get("aid") or 0),
    }
    node = Node(
        protocol="vmess",
        name=str(obj.get("ps") or obj.get("name") or f"vmess-{address}"),
        address=address,
        port=port,
        uuid=str(obj.get("id") or obj.get("uuid") or ""),
        params=_stream_params(q),
        raw=uri,
        source=source,
    )
    if node.params.get("security") == "tls" and obj.get("tls") == "reality":
        node.params["security"] = "reality"
    if obj.get("scy"):
        node.params["scy"] = str(obj["scy"])
    return node if node.uuid else None


def _parse_userinfo_uri(uri: str, protocol: str, source: str = "") -> Optional[Node]:
    """Parse vless:// and trojan:// style URIs."""
    try:
        parts = urlsplit(uri)
    except ValueError:
        return None
    if not parts.hostname:
        return None
    try:
        port = parts.port or 443
    except ValueError:
        return None
    if not 1 <= port <= 65535:
        return None
    identity = unquote(parts.username or "")
    if not identity:
        return None
    q = _flatten_qs(parts.query)
    params = _stream_params(q)
    if protocol == "vless":
        params["encryption"] = q.get("encryption", "none")
        if q.get("pbk"):
            params["security"] = "reality"
    elif protocol == "trojan":
        # Trojan is TLS by default; only honour an explicit plaintext request.
        if params["security"] == "none" and not any(k in q for k in ("security", "tls")):
            params["security"] = "tls"
    name = unquote(parts.fragment) or f"{protocol}-{parts.hostname}"
    node = Node(
        protocol=protocol,
        name=name,
        address=parts.hostname,
        port=port,
        uuid=identity if protocol == "vless" else "",
        password=identity if protocol == "trojan" else "",
        params=params,
        raw=uri,
        source=source,
    )
    return node


def _parse_shadowsocks(uri: str, source: str = "") -> Optional[Node]:
    body = uri[len("ss://"):]
    fragment = ""
    if "#" in body:
        body, fragment = body.split("#", 1)
        fragment = unquote(fragment)
    query = ""
    if "?" in body:
        body, query = body.split("?", 1)
    if "@" in body:
        userinfo, hostport = body.rsplit("@", 1)
        try:
            cred = b64decode(userinfo) if looks_like_b64(userinfo) else unquote(userinfo)
        except Exception:
            cred = unquote(userinfo)
    else:
        try:
            decoded = b64decode(body)
        except Exception:
            return None
        if "@" not in decoded:
            return None
        cred, hostport = decoded.rsplit("@", 1)
    if ":" not in cred:
        return None
    method, password = cred.split(":", 1)
    try:
        host, port = split_hostport(hostport.strip("/"))
    except ValueError:
        return None
    params = _stream_params(_flatten_qs(query))
    params["method"] = method.strip()
    if query:
        params["plugin"] = query
    return Node(
        protocol="shadowsocks",
        name=fragment or f"ss-{host}",
        address=host,
        port=port,
        password=password,
        params=params,
        raw=uri,
        source=source,
    )


def parse_uri(uri: str, source: str = "") -> Optional[Node]:
    """Parse one node URI into a normalized ``Node``."""
    uri = uri.strip()
    low = uri.lower()
    try:
        if low.startswith("vmess://"):
            return _parse_vmess(uri, source)
        if low.startswith("vless://"):
            return _parse_userinfo_uri(uri, "vless", source)
        if low.startswith(("trojan://", "trojan-go://")):
            normalized = "trojan://" + uri.split("://", 1)[1]
            return _parse_userinfo_uri(normalized, "trojan", source)
        if low.startswith("ss://"):
            return _parse_shadowsocks(uri, source)
    except Exception:
        return None
    return None


# ---------------------------------------------------------------------------
# Clash YAML / JSON object parsing
# ---------------------------------------------------------------------------
def _node_from_object(obj: Dict[str, Any], source: str = "") -> Optional[Node]:
    protocol = str(obj.get("type") or obj.get("protocol") or "").lower()
    protocol = {"ss": "shadowsocks", "ssr": "shadowsocks", "trojan-go": "trojan"}.get(protocol, protocol)
    if protocol not in SUPPORTED_PROTOCOLS:
        return None
    address = str(obj.get("server") or obj.get("address") or obj.get("add") or "").strip()
    try:
        port = int(obj.get("port") or 80)
    except (TypeError, ValueError):
        return None
    if not address or not 1 <= port <= 65535:
        return None
    uuid = str(obj.get("uuid") or obj.get("id") or "")
    password = str(obj.get("password") or "")
    q: Dict[str, str] = {
        "type": str(obj.get("network") or obj.get("net") or "raw"),
        "security": "tls" if obj.get("tls") in (True, "true", "tls", 1, "1") else "none",
        "host": str(obj.get("host") or obj.get("obfs-host") or ""),
        "path": str(obj.get("path") or ""),
        "headerType": str(obj.get("header") or obj.get("obfs") or ""),
        "sni": str(obj.get("servername") or obj.get("sni") or ""),
        "fp": str(obj.get("fingerprint") or obj.get("fp") or ""),
        "alpn": ",".join(obj.get("alpn") or []) if isinstance(obj.get("alpn"), list) else str(obj.get("alpn") or ""),
        "pbk": str(obj.get("pbk") or ""),
        "sid": str(obj.get("sid") or ""),
        "spx": str(obj.get("spider-x") or obj.get("spx") or ""),
        "flow": str(obj.get("flow") or ""),
        "serviceName": str(obj.get("serviceName") or ""),
        "aid": str(obj.get("alterId") or obj.get("aid") or 0),
    }
    if obj.get("reality"):
        q["security"] = "reality"
    params = _stream_params(q)
    if protocol == "trojan":
        explicit = any(k in obj for k in ("tls", "security", "reality"))
        if params["security"] == "none" and not explicit:
            params["security"] = "tls"
    if protocol == "shadowsocks":
        params["method"] = str(obj.get("cipher") or obj.get("method") or "aes-128-gcm")
    return Node(
        protocol=protocol,
        name=str(obj.get("name") or obj.get("ps") or f"{protocol}-{address}"),
        address=address,
        port=port,
        uuid=uuid,
        password=password,
        params=params,
        source=source,
    )


def _parse_clash_yaml(text: str, source: str = "") -> List[Node]:
    """Minimal YAML reader for the ``proxies:`` list (no PyYAML needed)."""
    proxies: List[Dict[str, Any]] = []
    current: Optional[Dict[str, Any]] = None
    in_proxies = False
    for raw_line in text.splitlines():
        line = raw_line.rstrip()
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        indent = len(line) - len(line.lstrip())
        if stripped.startswith("proxies:"):
            in_proxies = True
            current = None
            continue
        if not in_proxies:
            continue
        if indent == 0 and not stripped.startswith("-"):
            if current:
                proxies.append(current)
                current = None
            in_proxies = False
            continue
        if stripped.startswith("- "):
            if current:
                proxies.append(current)
            current = {}
            rest = stripped[2:].strip()
            if rest and ":" in rest:
                key, value = rest.split(":", 1)
                current[key.strip()] = _yaml_scalar(value)
        elif current is not None and ":" in stripped:
            key, value = stripped.split(":", 1)
            current[key.strip()] = _yaml_scalar(value)
    if current:
        proxies.append(current)
    nodes: List[Node] = []
    for obj in proxies:
        node = _node_from_object(obj, source)
        if node:
            nodes.append(node)
    return nodes


def _yaml_scalar(value: str) -> Any:
    value = value.strip()
    if not value:
        return ""
    if value[0] in "\"'" and value[-1] == value[0]:
        return value[1:-1]
    if value.lower() in ("true", "yes"):
        return True
    if value.lower() in ("false", "no"):
        return False
    if value.startswith("[") and value.endswith("]"):
        return [v.strip().strip("\"'") for v in value[1:-1].split(",") if v.strip()]
    return value


# ---------------------------------------------------------------------------
# Subscription text expansion
# ---------------------------------------------------------------------------
def parse_subscription(text: str, source: str = "", depth: int = 0) -> List[Node]:
    """Recursively decode a subscription body into normalized nodes."""
    if depth > 4 or not text or not text.strip():
        return []
    text = text.strip()
    stripped = text.strip("\ufeff \t\r\n")

    # JSON config / array
    if stripped.startswith(("[", "{")):
        try:
            data = json.loads(stripped)
        except json.JSONDecodeError:
            data = None
        if data is not None:
            objects: List[Dict[str, Any]] = []
            if isinstance(data, list):
                objects = [o for o in data if isinstance(o, dict)]
            elif isinstance(data, dict):
                for key in ("proxies", "outbounds", "nodes", "links"):
                    if isinstance(data.get(key), list):
                        objects.extend(o for o in data[key] if isinstance(o, dict))
                if not objects and data.get("protocol"):
                    objects = [data]
            nodes: List[Node] = []
            for obj in objects:
                if "settings" in obj and isinstance(obj.get("settings"), dict):
                    node = _node_from_xray_outbound(obj, source)
                else:
                    node = _node_from_object(obj, source)
                if node:
                    nodes.append(node)
            if nodes:
                return nodes

    # Clash YAML
    if re.search(r"(?m)^\s*proxies\s*:", text):
        yaml_nodes = _parse_clash_yaml(text, source)
        if yaml_nodes:
            return yaml_nodes

    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    nodes = []
    uri_lines = [ln for ln in lines if ln.lower().startswith(SCHEMES)]
    if uri_lines:
        for line in uri_lines:
            node = parse_uri(line, source)
            if node:
                nodes.append(node)
        return nodes

    # A whole blob or one base64 line per node
    candidates = lines if len(lines) > 1 else [text]
    decoded_any = False
    for line in candidates:
        if not looks_like_b64(line):
            continue
        try:
            decoded = b64decode(line)
        except Exception:
            continue
        if decoded and decoded != line:
            decoded_any = True
            nodes.extend(parse_subscription(decoded, source, depth + 1))
    if decoded_any:
        return nodes

    # Single URI on a single line
    if len(lines) == 1 and lines[0].lower().startswith(SCHEMES):
        node = parse_uri(lines[0], source)
        return [node] if node else []
    return []


def _node_from_xray_outbound(obj: Dict[str, Any], source: str = "") -> Optional[Node]:
    """Parse an Xray-style outbound object (rare in subscriptions)."""
    protocol = str(obj.get("protocol") or "").lower()
    settings = obj.get("settings") or {}
    stream = obj.get("streamSettings") or {}
    if protocol == "vmess":
        vnext = (settings.get("vnext") or [{}])[0]
        user = (vnext.get("users") or [{}])[0]
        return _node_from_object({
            "type": "vmess", "server": vnext.get("address"), "port": vnext.get("port"),
            "uuid": user.get("id"), "network": stream.get("network"),
            "tls": stream.get("security") == "tls", "name": obj.get("tag") or "vmess",
        }, source)
    if protocol == "vless":
        vnext = (settings.get("vnext") or [{}])[0]
        user = (vnext.get("users") or [{}])[0]
        return _node_from_object({
            "type": "vless", "server": vnext.get("address"), "port": vnext.get("port"),
            "uuid": user.get("id"), "network": stream.get("network"),
            "tls": stream.get("security") == "tls", "name": obj.get("tag") or "vless",
        }, source)
    if protocol == "trojan":
        server = (settings.get("servers") or [{}])[0]
        return _node_from_object({
            "type": "trojan", "server": server.get("address"), "port": server.get("port"),
            "password": server.get("password"), "network": stream.get("network"),
            "tls": True, "name": obj.get("tag") or "trojan",
        }, source)
    if protocol == "shadowsocks":
        server = (settings.get("servers") or [{}])[0]
        return _node_from_object({
            "type": "ss", "server": server.get("address"), "port": server.get("port"),
            "password": server.get("password"), "cipher": server.get("method"),
            "name": obj.get("tag") or "ss",
        }, source)
    return None


# ---------------------------------------------------------------------------
# Input ingestion
# ---------------------------------------------------------------------------
def is_url(value: str) -> bool:
    return bool(re.match(r"^https?://", value.strip(), re.I))


def ingest_inputs(inputs: Iterable[str], timeout: float = 15.0) -> List[Node]:
    """Accept URLs, plain URIs, base64 blobs or file paths and return nodes."""
    nodes: List[Node] = []
    for item in inputs:
        item = item.strip()
        if not item:
            continue
        source = item[:120]
        if is_url(item):
            try:
                text = fetch_subscription(item, timeout)
            except Exception as exc:
                # A failed URL is not fatal: other inputs may still work.
                continue
            nodes.extend(parse_subscription(text, source))
        else:
            # Covers a single URI, a raw multi-line splitter payload, and
            # base64 subscription blobs in one code path.
            nodes.extend(parse_subscription(item, source))
    return nodes
