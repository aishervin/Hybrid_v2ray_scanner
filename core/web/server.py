"""Lightweight local HTTP server + SSE API for the SubGuard dashboard."""
from __future__ import annotations

import json
import mimetypes
import os
import queue
import shutil
import subprocess
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import parse_qs, urlsplit

from ..config import Config
from ..events import EventBus
from ..exporter import export_from_state
from ..pipeline import Pipeline
from ..xray import find_xray_binary

STATIC_DIR = Path(__file__).resolve().parent / "static"

STATE: Dict[str, Any] = {
    "status": "idle",
    "stage": "",
    "started_at": None,
    "finished_at": None,
    "subscriptions": [],
    "stats": {"total": 0, "unique": 0, "duplicates": 0, "tcp_alive": 0,
              "low_latency": 0, "verified": 0},
    "nodes": [],
    "error": "",
    "output_path": "",
    "local_output_path": "",
    "device_saved": False,
    "storage_warning": "",
}
BUS = EventBus()
CANCEL = threading.Event()
CONFIG: Optional[Config] = None
SERVER: Optional[ThreadingHTTPServer] = None
_SCAN_LOCK = threading.Lock()


def load_saved_state(config: Config) -> None:
    """Restore the last scan from disk when the dashboard starts."""
    try:
        saved = json.loads(config.state_path.read_text(encoding="utf-8"))
        if isinstance(saved, dict):
            for key in ("status", "stage", "started_at", "finished_at", "stats", "nodes", "error"):
                if key in saved:
                    STATE[key] = saved[key]
            if STATE.get("status") == "scanning":
                STATE["status"] = "done"
    except (OSError, json.JSONDecodeError, ValueError):
        pass


def start_scan(inputs, options: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Start a background scan. Returns a small acknowledgement object."""
    global CONFIG
    inputs = [str(x).strip() for x in inputs if str(x).strip()]
    if not inputs:
        return {"ok": False, "error": "no subscription inputs provided"}
    with _SCAN_LOCK:
        if STATE.get("status") == "scanning":
            return {"ok": False, "error": "a scan is already running"}
        CONFIG = Config.load(CONFIG.config_path if CONFIG else None, **(options or {}))
        STATE.update({
            "status": "scanning", "stage": "ingest", "error": "",
            "subscriptions": inputs, "nodes": [],
        })
        CANCEL.clear()
        thread = threading.Thread(target=_scan_worker, args=(inputs, CONFIG), daemon=True,
                                  name="subguard-scan")
        thread.start()
    return {"ok": True, "message": "scan started", "count": len(inputs)}


def _scan_worker(inputs, config: Config) -> None:
    try:
        Pipeline(config, BUS, STATE, CANCEL).run(inputs)
    except Exception as exc:  # pragma: no cover - defensive
        STATE["status"] = "error"
        STATE["error"] = str(exc)
        BUS.emit("error", message=str(exc))
        BUS.emit("done", stats=STATE["stats"], status="error", error=str(exc), nodes=STATE["nodes"])


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "SubGuard/1.0"

    # --------------------------------------------------------------
    def log_message(self, fmt: str, *args: Any) -> None:
        if CONFIG is None:
            return
        line = f"{self.address_string()} - {fmt % args}\n"
        try:
            with open(CONFIG.log_path, "a", encoding="utf-8") as fh:
                fh.write(line)
        except OSError:
            pass

    # --------------------------------------------------------------
    def _send(self, code: int, body: bytes = b"", content_type: str = "application/json",
              extra: Optional[Dict[str, str]] = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", "*")
        for key, value in (extra or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if body and self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, obj: Any, code: int = 200) -> None:
        self._send(code, json.dumps(obj, ensure_ascii=False).encode("utf-8"))

    def _body_json(self) -> Dict[str, Any]:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return {}
        if not length:
            return {}
        try:
            data = json.loads(self.rfile.read(length).decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except (json.JSONDecodeError, UnicodeDecodeError):
            return {}

    # --------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802
        parsed = urlsplit(self.path)
        path = parsed.path
        try:
            # One unified experience: the splitter page owns extraction,
            # monitoring and the Hybrid Scan.  Old pages redirect there so
            # bookmarks never land on a disconnected dashboard again.
            if path in ("/dashboard.html", "/test.html"):
                self._send(302, b"", "text/html; charset=utf-8", {"Location": "/"})
            elif path in ("/", "/index.html"):
                self._serve_static("splitter.html")
            elif path in ("/app.js", "/style.css", "/splitter.html",
                          "/test.js"):
                self._serve_static(path.lstrip("/"))
            elif path == "/api/verified":
                text = export_from_state(STATE.get("nodes") or [], fmt="raw")
                configs = [ln for ln in text.splitlines() if ln.strip()]
                self._json({
                    "ok": True,
                    "count": len(configs),
                    "configs": configs,
                    "output_path": STATE.get("output_path", ""),
                    "device_saved": STATE.get("device_saved", False),
                    "status": STATE.get("status", "idle"),
                })
            elif path == "/api/state":
                snapshot = dict(STATE)
                snapshot["xray_available"] = bool(find_xray_binary(
                    CONFIG.xray_path if CONFIG else ""
                ))
                self._json(snapshot)
            elif path == "/api/health":
                self._json({"ok": True, "time": time.time(),
                            "xray": bool(find_xray_binary(CONFIG.xray_path if CONFIG else ""))})
            elif path == "/api/events":
                self._sse(parse_qs(parsed.query).get("history", ["1"])[0] != "0")
            elif path == "/api/export":
                self._export(parse_qs(parsed.query).get("format", ["base64"])[0])
            else:
                self._json({"error": "not found"}, 404)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            try:
                self._json({"error": str(exc)}, 500)
            except Exception:
                pass

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlsplit(self.path)
        try:
            if parsed.path == "/api/scan":
                data = self._body_json()
                inputs = data.get("subscriptions") or data.get("urls") or []
                if isinstance(inputs, str):
                    inputs = [line for line in inputs.replace(",", "\n").splitlines() if line.strip()]
                options = data.get("options") if isinstance(data.get("options"), dict) else {}
                self._json(start_scan(inputs, options))
            elif parsed.path == "/api/cancel":
                CANCEL.set()
                self._json({"ok": True, "message": "cancellation requested"})
            elif parsed.path == "/api/save":
                config = CONFIG or Config()
                try:
                    text = config.export_path.read_text(encoding="utf-8") if config.export_path.exists() else ""
                except OSError:
                    text = ""
                local, device, warning = config.save_export(text)
                STATE["output_path"] = str(device or local)
                STATE["local_output_path"] = str(local)
                STATE["device_saved"] = device is not None
                STATE["storage_warning"] = warning
                self._json({
                    "ok": device is not None or not warning,
                    "device_path": str(device) if device else "",
                    "local_path": str(local),
                    "warning": warning,
                    "nodes": len([ln for ln in text.splitlines() if ln.strip()]),
                })
            elif parsed.path == "/api/stop":
                self._json({"ok": True, "message": "server stopping"})
                threading.Thread(target=_delayed_shutdown, daemon=True).start()
            else:
                self._json({"error": "not found"}, 404)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as exc:
            try:
                self._json({"error": str(exc)}, 500)
            except Exception:
                pass

    # --------------------------------------------------------------
    def _serve_static(self, name: str) -> None:
        target = (STATIC_DIR / name).resolve()
        if STATIC_DIR.resolve() not in target.parents and target != STATIC_DIR.resolve():
            self._json({"error": "forbidden"}, 403)
            return
        if not target.is_file():
            self._json({"error": "not found"}, 404)
            return
        ctype = mimetypes.guess_type(str(target))[0] or "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript",):
            ctype += "; charset=utf-8"
        self._send(200, target.read_bytes(), ctype)

    def _export(self, fmt: str) -> None:
        config = CONFIG or Config()
        if not config.export_path.is_file():
            text = ""
        else:
            text = config.export_path.read_text(encoding="utf-8")
            if fmt == "raw":
                try:
                    import base64
                    text = base64.b64decode(text).decode("utf-8")
                except Exception:
                    pass
        self._send(200, text.encode("utf-8"), "text/plain; charset=utf-8",
                   {"Content-Disposition": 'attachment; filename="subguard-subscription.txt"'})

    def _sse(self, replay_history: bool = True) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        sub = BUS.subscribe()
        try:
            # Tell EventSource how quickly to reconnect.  The stream stays
            # open across scans (and even after "done") so a Termux hiccup
            # never leaves the panel stuck without live updates.
            try:
                self.wfile.write(b"retry: 2500\n\n")
                self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError):
                return
            # Replay recent history so a freshly opened page sees prior results.
            # The unified splitter page passes ?history=0 to start clean.
            if replay_history:
                try:
                    last_id = int(self.headers.get("Last-Event-ID") or 0)
                except (TypeError, ValueError):
                    last_id = 0
                for event in BUS.history[-300:]:
                    if event.get("id", 0) <= last_id:
                        continue
                    if not self._write_event(event):
                        return
            while True:
                try:
                    event = sub.get(timeout=10)
                except queue.Empty:
                    try:
                        self.wfile.write(b": keepalive\n\n")
                        self.wfile.flush()
                    except (BrokenPipeError, ConnectionResetError, OSError):
                        return
                    continue
                if not self._write_event(event):
                    return
        finally:

            BUS.unsubscribe(sub)

    def _write_event(self, event: Dict[str, Any]) -> bool:
        try:
            payload = json.dumps(event, ensure_ascii=False, separators=(",", ":"))
            self.wfile.write(f"data: {payload}\n\n".encode("utf-8"))
            self.wfile.flush()
            return True
        except (BrokenPipeError, ConnectionResetError, OSError):
            return False


def _delayed_shutdown() -> None:
    time.sleep(0.4)
    if SERVER is not None:
        threading.Thread(target=SERVER.shutdown, daemon=True).start()


def create_server(config: Config) -> ThreadingHTTPServer:
    global CONFIG, SERVER
    CONFIG = config
    server = ThreadingHTTPServer((config.listen_host, config.listen_port), Handler)
    server.daemon_threads = True
    SERVER = server
    config.pid_path.write_text(str(os.getpid()), encoding="utf-8")
    return server


def serve_forever(config: Config, open_browser: bool = False) -> None:
    load_saved_state(config)
    server = create_server(config)
    url = f"http://{config.listen_host}:{config.listen_port}/"
    if open_browser:
        if shutil.which("termux-open-url"):
            subprocess.Popen(["termux-open-url", url], stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        else:
            threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
    try:
        server.serve_forever(poll_interval=0.3)
    finally:
        server.server_close()
        try:
            config.pid_path.unlink(missing_ok=True)
        except OSError:
            pass
