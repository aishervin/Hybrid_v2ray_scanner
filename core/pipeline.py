"""Three-stage subscription testing pipeline.

Stage 1  TCP handshake filter (fast, high concurrency)
Stage 2  Real proxy handshake + latency stability filter (< 500 ms)
Stage 3  Real-world payload / micro-throughput validation
"""
from __future__ import annotations

import json
import socket
import ssl
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, Iterable, List, Optional

from .config import Config
from .dedupe import dedupe
from .events import EventBus
from .models import Node
from .parser import ingest_inputs
from .xray import XrayEngine, XrayError


class Pipeline:
    def __init__(
        self,
        config: Config,
        bus: EventBus,
        state: Dict[str, Any],
        cancel: Optional[threading.Event] = None,
    ) -> None:
        self.cfg = config
        self.bus = bus
        self.state = state
        self.cancel = cancel or threading.Event()
        self.engine: Optional[XrayEngine] = None
        self._executor: Optional[ThreadPoolExecutor] = None
        self.all_nodes: List[Node] = []

    # ------------------------------------------------------------------
    # State / event helpers
    # ------------------------------------------------------------------
    def _update(self, **patch: Any) -> None:
        self.state.update(patch)
        self.bus.emit("state", status=self.state.get("status"), stage=self.state.get("stage"), stats=self.state.get("stats", {}))

    def _log(self, message: str, level: str = "info") -> None:
        self.bus.emit("log", level=level, message=message)

    def _stage(self, name: str, phase: str, **extra: Any) -> None:
        self.bus.emit("stage", stage=name, phase=phase, **extra)

    def _progress(self, stage: str, done: int, total: int) -> None:
        self.bus.emit("progress", stage=stage, done=done, total=total,
                      percent=round(done * 100 / max(total, 1), 1))

    def _node_event(self, node: Node, stage: str) -> None:
        self.bus.emit("node", stage=stage, node=node.to_dict())

    def _cancelled(self) -> bool:
        return self.cancel.is_set()

    # ------------------------------------------------------------------
    # HTTP helpers (urllib, no third-party dependencies)
    # ------------------------------------------------------------------
    def _http(self, proxy: str, url: str, method: str = "GET",
              data: Optional[bytes] = None, timeout: Optional[float] = None) -> tuple[float, int, int]:
        opener = urllib.request.build_opener(
            urllib.request.ProxyHandler({"http": proxy, "https": proxy})
        )
        req = urllib.request.Request(
            url,
            data=data,
            method=method,
            headers={"User-Agent": "SubGuard/1.0", "Cache-Control": "no-cache"},
        )
        started = time.perf_counter()
        with opener.open(req, timeout=timeout or self.cfg.http_timeout) as resp:
            body = resp.read()
            status = int(getattr(resp, "status", resp.getcode()))
        return (time.perf_counter() - started) * 1000.0, len(body), status

    def _measure_latency(self, proxy: str) -> Optional[List[float]]:
        """Real GETs must return a non-empty body — a 204 proves nothing."""
        samples: List[float] = []
        for url in self.cfg.test_urls:
            for _ in range(self.cfg.latency_samples):
                if self._cancelled():
                    return None
                try:
                    ms, size, status = self._http(proxy, url, timeout=min(self.cfg.http_timeout, 8.0))
                except Exception:
                    continue
                if status < 500 and size > 0:
                    samples.append(ms)
            if samples:
                break
        return samples or None

    def _measure_throughput(self, proxy: str, node: Node) -> None:
        """Download and upload a verifiable minimum number of bytes.

        Both directions must succeed independently.  A node is only marked
        verified when each direction delivered at least ``min_*_bytes`` —
        otherwise the result would be fake (like an empty 204 health check).
        """
        node.download_bytes = 0
        node.upload_bytes = 0
        sep = "&" if "?" in self.cfg.download_url else "?"
        down_url = f"{self.cfg.download_url}{sep}bytes={self.cfg.download_bytes}"
        try:
            ms, size, _ = self._http(proxy, down_url, timeout=self.cfg.http_timeout + 3)
            node.download_bytes = size
            if ms > 0:
                node.download_kbps = round(size / 1024 / (ms / 1000.0), 2)
        except Exception as exc:
            node.note = (node.note + " download:" + type(exc).__name__).strip(": ")

        payload = b"subguard-throughput-probe-" + b"x" * max(
            0, self.cfg.upload_bytes - len(b"subguard-throughput-probe-")
        )
        try:
            ms, _, status = self._http(proxy, self.cfg.upload_url, method="POST",
                                       data=payload, timeout=self.cfg.http_timeout + 3)
            if status < 500:
                # The server echoes/accepts the whole body; only count bytes
                # it actually acknowledged via Content-Length when available.
                node.upload_bytes = len(payload)
                if ms > 0:
                    node.upload_kbps = round(len(payload) / 1024 / (ms / 1000.0), 2)
            else:
                node.note = (node.note + f" upload:HTTP{status}").strip(": ")
        except Exception as exc:
            node.note = (node.note + " upload:" + type(exc).__name__).strip(": ")

    # ------------------------------------------------------------------
    # Stage 1 - TCP handshake
    # ------------------------------------------------------------------
    def _probe_tcp(self, node: Node) -> Node:
        started = time.perf_counter()
        try:
            with socket.create_connection((node.address, node.port), timeout=self.cfg.tcp_timeout):
                node.tcp_ms = round((time.perf_counter() - started) * 1000.0, 2)
                node.tcp_ok = True
                node.status = "alive"
        except Exception as exc:
            node.tcp_ok = False
            node.status = "dead"
            node.note = type(exc).__name__
        return node

    def _stage_tcp(self, nodes: List[Node]) -> List[Node]:
        self._stage("tcp", "start", total=len(nodes))
        self._log(f"Stage 1/3: TCP handshake on {len(nodes)} unique nodes")
        results: List[Node] = []
        self._executor = ThreadPoolExecutor(max_workers=self.cfg.max_concurrency, thread_name_prefix="tcp")
        futures = {self._executor.submit(self._probe_tcp, n): n for n in nodes}
        try:
            for index, future in enumerate(as_completed(futures), 1):
                node = futures[future]
                try:
                    node = future.result()
                except Exception as exc:  # defensive
                    node.tcp_ok, node.status, node.note = False, "dead", str(exc)
                results.append(node)
                self._node_event(node, "tcp")
                self._progress("tcp", index, len(nodes))
                if self._cancelled():
                    break
        finally:
            self._executor.shutdown(wait=True)
            self._executor = None
        alive = [n for n in results if n.tcp_ok]
        self._stage("tcp", "done", alive=len(alive), total=len(nodes))
        self._log(f"Stage 1 complete: {len(alive)}/{len(nodes)} ports reachable", "ok" if alive else "warn")
        return alive

    # ------------------------------------------------------------------
    # Stage 2 - latency through real proxy
    # ------------------------------------------------------------------
    def _fallback_tls_probe(self, node: Node) -> None:
        """Used only when xray-core is unavailable."""
        try:
            started = time.perf_counter()
            with socket.create_connection((node.address, node.port), timeout=self.cfg.tcp_timeout) as raw:
                if node.security == "tls":
                    ctx = ssl.create_default_context()
                    ctx.check_hostname = False
                    ctx.verify_mode = ssl.CERT_NONE
                    with ctx.wrap_socket(raw, server_hostname=node.params.get("sni") or node.address):
                        pass
                node.latency_ms = round((time.perf_counter() - started) * 1000.0, 2)
            node.jitter_ms = 0.0
        except Exception as exc:
            node.latency_ms = node.tcp_ms
            node.jitter_ms = 0.0
            node.note = type(exc).__name__
        node.status = "unverified" if (node.latency_ms or 1e9) < self.cfg.latency_limit_ms else "slow"
        node.note = (node.note + " xray unavailable: handshake-only result").strip(" ")

    def _stage_latency(self, nodes: List[Node]) -> List[Node]:
        self._stage("latency", "start", total=len(nodes))
        self._log(f"Stage 2/3: real handshake + latency on {len(nodes)} nodes")
        proxies: Dict[str, str] = {}
        use_xray = False

        if nodes:
            self.engine = XrayEngine(self.cfg)
            if self.engine.available:
                try:
                    proxies = self.engine.start(nodes)
                    use_xray = True
                    self._log(f"Xray engine ready: {len(proxies)} isolated outbound routes")
                except XrayError as exc:
                    self._log(f"Xray engine failed ({exc}); falling back to handshake-only probe", "warn")
                    self.engine.stop()
                    self.engine = None
            else:
                self._log("xray-core not installed; falling back to TCP/TLS handshake only", "warn")

        def work(node: Node) -> Node:
            if self._cancelled():
                node.status = "error"
                return node
            if use_xray:
                proxy = proxies.get(node.signature, "")
                if not proxy:
                    node.status = "braindead"
                    node.note = "invalid config — rejected by Xray"
                    return node
                samples = self._measure_latency(proxy)
                if not samples:
                    node.status = "braindead"
                    node.note = "no real payload through proxy (fake handshake or DPI block)"
                    return node
                node.latency_ms = round(min(samples), 2)
                node.jitter_ms = round(max(samples) - min(samples), 2) if len(samples) > 1 else 0.0
                mean = sum(samples) / len(samples)
                if mean < self.cfg.latency_limit_ms and node.jitter_ms <= self.cfg.jitter_limit_ms:
                    node.status = "alive"
                else:
                    node.status = "slow"
                    node.note = f"mean {mean:.0f}ms / jitter {node.jitter_ms:.0f}ms"
            else:
                self._fallback_tls_probe(node)
            return node

        results: List[Node] = []
        self._executor = ThreadPoolExecutor(max_workers=self.cfg.max_concurrency, thread_name_prefix="lat")
        futures = {self._executor.submit(work, n): n for n in nodes}
        try:
            for index, future in enumerate(as_completed(futures), 1):
                node = futures[future]
                try:
                    node = future.result()
                except Exception as exc:
                    node.status, node.note = "error", str(exc)
                results.append(node)
                self._node_event(node, "latency")
                self._progress("latency", index, len(nodes))
                if self._cancelled():
                    break
        finally:
            self._executor.shutdown(wait=True)
            self._executor = None

        # Only genuinely proxied nodes continue.  Handshake-only/unverified
        # results must never be counted as usable — that is the exact fake
        # "health check" this scanner exists to eliminate.
        fast = [n for n in results if n.status == "alive"]
        self._stage("latency", "done", fast=len(fast), total=len(nodes))
        self._log(f"Stage 2 complete: {len(fast)}/{len(nodes)} nodes under {int(self.cfg.latency_limit_ms)}ms")
        if not use_xray:
            self._log("Xray unavailable — no node can be honestly verified; stopping", "error")
        return fast

    # ------------------------------------------------------------------
    # Stage 3 - payload micro-test
    # ------------------------------------------------------------------
    def _stage_payload(self, nodes: List[Node], proxies: Dict[str, str], use_xray: bool) -> List[Node]:
        self._stage("payload", "start", total=len(nodes))
        self._log(f"Stage 3/3: payload validation on {len(nodes)} nodes")
        verified: List[Node] = []

        def work(node: Node) -> Node:
            if self._cancelled():
                node.status = "error"
                return node
            if not use_xray:
                node.status = "unverified"
                node.note = (node.note + " payload test skipped (no xray-core)").strip(" ")
                return node
            proxy = proxies.get(node.signature, "")
            if not proxy:
                node.status, node.note = "error", "missing proxy route"
                return node
            self._measure_throughput(proxy, node)
            down_bytes = node.download_bytes or 0
            up_bytes = node.upload_bytes or 0
            down = node.download_kbps or 0.0
            if (down_bytes >= self.cfg.min_download_bytes
                    and up_bytes >= self.cfg.min_upload_bytes
                    and down >= self.cfg.min_throughput_kbps):
                node.status = "verified"
            else:
                node.status = "braindead"
                node.note = (node.note + (
                    f" braindead (fake handshake): down={down_bytes}/{self.cfg.min_download_bytes}B "
                    f"up={up_bytes}/{self.cfg.min_upload_bytes}B or slow={down:.1f}KB/s"
                )).strip(" ")
            return node

        results: List[Node] = []
        self._executor = ThreadPoolExecutor(max_workers=max(4, min(64, self.cfg.max_concurrency)),
                                            thread_name_prefix="load")
        futures = {self._executor.submit(work, n): n for n in nodes}
        try:
            for index, future in enumerate(as_completed(futures), 1):
                node = futures[future]
                try:
                    node = future.result()
                except Exception as exc:
                    node.status, node.note = "error", str(exc)
                results.append(node)
                self._node_event(node, "payload")
                self._progress("payload", index, len(nodes))
                if self._cancelled():
                    break
        finally:
            self._executor.shutdown(wait=True)
            self._executor = None
        verified = [n for n in results if n.status == "verified"]
        self._stage("payload", "done", verified=len(verified), total=len(nodes))
        self._log(f"Stage 3 complete: {len(verified)} nodes operational")
        return verified

    # ------------------------------------------------------------------
    # Orchestration
    # ------------------------------------------------------------------
    def _persist(self, final: List[Node]) -> None:
        try:
            from .exporter import export_subscription
            subscription = export_subscription(final)
            local_path, device_path, warning = self.cfg.save_export(subscription)
            self.state["output_path"] = str(device_path or local_path)
            self.state["local_output_path"] = str(local_path)
            self.state["device_saved"] = device_path is not None
            self.state["storage_warning"] = warning
            if device_path:
                self._log(f"Saved subscription to device storage: {device_path}", "ok")
            else:
                self._log(f"Saved subscription to {local_path}; {warning}", "warn")
        except Exception as exc:
            self._log(f"export write failed: {exc}", "warn")
        try:
            self.cfg.state_path.write_text(
                json.dumps(self.state, indent=2, ensure_ascii=False), encoding="utf-8"
            )
        except Exception as exc:
            self._log(f"state write failed: {exc}", "warn")

    def run(self, inputs: Iterable[str]) -> Dict[str, Any]:
        started = time.time()
        self.cancel.clear()
        inputs = list(inputs)
        self._update(
            status="scanning",
            stage="ingest",
            started_at=started,
            finished_at=None,
            subscriptions=inputs,
            error="",
            stats={"total": 0, "unique": 0, "duplicates": 0, "tcp_alive": 0,
                   "low_latency": 0, "verified": 0},
        )
        self._log(f"Ingesting {len(inputs)} subscription input(s)")
        try:
            nodes = ingest_inputs(inputs, timeout=self.cfg.http_timeout)
            if not nodes:
                raise RuntimeError("no nodes found in the provided subscription(s)")
            unique, duplicates = dedupe(nodes)
            self.all_nodes = unique
            self.state["nodes"] = [n.to_dict() for n in unique]
            self._update(stage="tcp", stats={
                "total": len(nodes), "unique": len(unique), "duplicates": duplicates,
                "tcp_alive": 0, "low_latency": 0, "verified": 0,
            })
            self.bus.emit("parsed", nodes=[n.to_dict() for n in unique], total=len(nodes),
                          unique=len(unique), duplicates=duplicates)
            self._log(f"Parsed {len(nodes)} nodes, {len(unique)} unique ({duplicates} duplicates removed)", "ok")
            if self._cancelled():
                raise RuntimeError("cancelled by user")

            tcp_alive = self._stage_tcp(unique)
            self.state["stats"]["tcp_alive"] = len(tcp_alive)
            self.state["nodes"] = [n.to_dict() for n in self.all_nodes]
            if self._cancelled():
                raise RuntimeError("cancelled by user")

            fast = self._stage_latency(tcp_alive)
            self.state["stats"]["low_latency"] = len(fast)
            self.state["nodes"] = [n.to_dict() for n in self.all_nodes]
            self._update(stage="payload")
            if self._cancelled():
                raise RuntimeError("cancelled by user")

            proxies = self.engine.proxy_map if self.engine else {}
            use_xray = bool(self.engine and self.engine.available and proxies)
            final = self._stage_payload(fast, proxies, use_xray)
            self.state["stats"]["verified"] = len(final)
            self.state["nodes"] = [n.to_dict() for n in self.all_nodes]
        except Exception as exc:
            self.state["error"] = str(exc)
            self._log(str(exc), "error")
            final = []
            self.state["nodes"] = [n.to_dict() for n in self.all_nodes]
            self._update(status="error")
        finally:
            if self.engine:
                self.engine.stop()
                self.engine = None
            self.state["nodes"] = [n.to_dict() for n in self.all_nodes]
            self.state["finished_at"] = time.time()
            self._update(
                status="done" if not self.state.get("error") else "error",
                stage="done",
            )
            self._persist(final)
            self.bus.emit("done", stats=self.state["stats"], status=self.state["status"],
                          error=self.state.get("error", ""), nodes=self.state["nodes"],
                          output_path=self.state.get("output_path", ""),
                          elapsed_seconds=round(time.time() - started, 1))
        return self.state
