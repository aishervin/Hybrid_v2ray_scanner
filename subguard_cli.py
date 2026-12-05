#!/usr/bin/env python3
"""SubGuard CLI — install, scan, serve, export and service control."""
from __future__ import annotations

import argparse
import json
import os
import queue
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from core import __version__  # noqa: E402
from core.config import Config  # noqa: E402
from core.events import EventBus  # noqa: E402
from core.exporter import export_from_state  # noqa: E402
from core.pipeline import Pipeline  # noqa: E402
from core.xray import find_xray_binary  # noqa: E402


def _blank_state() -> Dict[str, Any]:
    return {
        "status": "idle", "stage": "", "error": "", "subscriptions": [], "nodes": [],
        "stats": {"total": 0, "unique": 0, "duplicates": 0, "tcp_alive": 0,
                  "low_latency": 0, "verified": 0},
    }


def _read_lines(path: Path) -> List[str]:
    try:
        return [line.strip() for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    except OSError as exc:
        print(f"[!] cannot read {path}: {exc}", file=sys.stderr)
        return []


def _console_reporter(bus: EventBus, done: threading.Event) -> None:
    sub = bus.subscribe()
    try:
        while not done.is_set():
            try:
                ev = sub.get(timeout=0.25)
            except queue.Empty:
                continue
            kind = ev.get("type")
            marker = {"ok": "+", "warn": "!", "error": "x"}.get(ev.get("level"), "*")
            if kind == "log":
                print(f" [{ev['time']}] {marker} {ev.get('message')}", flush=True)
            elif kind == "stage" and ev.get("phase") == "start":
                print(f"\n== Stage {ev['stage']} ({ev.get('total', 0)} nodes) ==", flush=True)
            elif kind == "parsed":
                print(f"    parsed {ev['total']} nodes → {ev['unique']} unique "
                      f"({ev['duplicates']} duplicates dropped)", flush=True)
            elif kind == "progress" and ev.get("done", 0) % 25 == 0:
                print(f"    {ev['stage']}: {ev['done']}/{ev['total']}", flush=True)
            elif kind == "done":
                stats = ev.get("stats", {})
                print(f"\nDone. verified={stats.get('verified', 0)} "
                      f"low-latency={stats.get('low_latency', 0)} "
                      f"tcp-alive={stats.get('tcp_alive', 0)}", flush=True)
                return
    finally:
        bus.unsubscribe(sub)


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------
def cmd_serve(args: argparse.Namespace) -> int:
    from core.web import server
    cfg = Config.load(**({"listen_port": args.port} if args.port else {}))
    cfg.open_browser = cfg.open_browser and not args.no_browser
    print(f"SubGuard {__version__} → http://{cfg.listen_host}:{cfg.listen_port}/")
    print("Press Ctrl+C to stop the server.")
    try:
        server.serve_forever(cfg, open_browser=cfg.open_browser)
    except KeyboardInterrupt:
        print("\nServer stopped.")
    except OSError as exc:
        print(f"[!] cannot bind {cfg.listen_host}:{cfg.listen_port}: {exc}", file=sys.stderr)
        return 1
    return 0


def cmd_scan(args: argparse.Namespace) -> int:
    inputs = list(args.subscriptions or [])
    if args.file:
        inputs.extend(_read_lines(Path(args.file).expanduser()))
    if args.stdin:
        inputs.extend(line.strip() for line in sys.stdin.read().splitlines() if line.strip())
    inputs = [x for x in dict.fromkeys(inputs) if x]
    if not inputs:
        print("[!] provide at least one subscription URL or node URI (or use --file / --stdin)",
              file=sys.stderr)
        return 2

    overrides: Dict[str, Any] = {}
    for key in ("max_concurrency", "tcp_timeout", "http_timeout", "latency_limit_ms",
                "latency_samples", "xray_path"):
        value = getattr(args, key, None)
        if value is not None:
            overrides[key] = value
    cfg = Config.load(**overrides)
    state = _blank_state()
    bus = EventBus()
    finished = threading.Event()
    reporter = threading.Thread(target=_console_reporter, args=(bus, finished), daemon=True)
    reporter.start()
    try:
        Pipeline(cfg, bus, state).run(inputs)
    finally:
        finished.set()
        reporter.join(timeout=2)

    from core.exporter import export_subscription
    try:
        content = export_subscription(_nodes_from_state(state["nodes"]), fmt=args.format)
        local, device, warning = cfg.save_export(content)
        if args.out:
            output = Path(args.out).expanduser()
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_text(content, encoding="utf-8")
            print(f"Subscription written to {output}")
        print(f"Subscription saved locally: {local}")
        if device:
            print(f"Subscription saved to device storage: {device}")
        else:
            print(f"[!] {warning}", file=sys.stderr)
    except OSError as exc:
        print(f"[!] export failed: {exc}", file=sys.stderr)
        return 1
    return 0 if state.get("status") == "done" else 1


def _nodes_from_state(items: List[Dict[str, Any]]) -> List[Any]:
    from core.models import Node
    result = []
    for item in items:
        if item.get("status") not in ("verified", "unverified"):
            continue
        try:
            result.append(Node(
                protocol=item["protocol"], name=item.get("name", ""),
                address=item["address"], port=int(item["port"]),
                uuid=item.get("uuid", ""), password=item.get("password", ""),
                params=item.get("params", {}), raw=item.get("raw", ""),
                status=item.get("status", "pending"),
            ))
        except (KeyError, TypeError, ValueError):
            continue
    return result


def cmd_export(args: argparse.Namespace) -> int:
    cfg = Config.load()
    try:
        saved = json.loads(cfg.state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        print("[!] no saved results; run a scan first", file=sys.stderr)
        return 1
    text = export_from_state(saved.get("nodes", []), fmt=args.format)
    if args.out:
        out = Path(args.out).expanduser()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"Exported {len(text.splitlines())} nodes to {out}")
    else:
        sys.stdout.write(text + ("\n" if text else ""))
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    cfg = Config.load()
    print(f"SubGuard {__version__}")
    print(f"home:   {cfg.home}")
    print(f"xray:   {find_xray_binary(cfg.xray_path) or 'NOT INSTALLED'}")
    print(f"server: {'http://' + cfg.listen_host + ':' + str(cfg.listen_port) + '/'}")
    try:
        state = json.loads(cfg.state_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        print("last scan: none")
        return 0
    stats = state.get("stats", {})
    print(f"last scan: {state.get('status')} at "
          f"{time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(state.get('finished_at') or 0))}")
    print("  parsed={total} unique={unique} duplicates={duplicates} tcp={tcp_alive} "
          "fast={low_latency} verified={verified}".format(**{
              k: stats.get(k, 0) for k in ("total", "unique", "duplicates", "tcp_alive",
                                           "low_latency", "verified")
          }))
    if state.get("error"):
        print(f"  error: {state['error']}")
    pid_file = cfg.pid_path
    if pid_file.exists():
        try:
            pid = int(pid_file.read_text(encoding="utf-8").strip())
            os.kill(pid, 0)
            print(f"  server: running (pid {pid})")
        except (ValueError, ProcessLookupError, PermissionError, OSError):
            print("  server: not running (stale pid file)")
    return 0


def cmd_stop(args: argparse.Namespace) -> int:
    cfg = Config.load()
    stopped = False
    if cfg.pid_path.exists():
        try:
            pid = int(cfg.pid_path.read_text(encoding="utf-8").strip())
            os.kill(pid, signal.SIGTERM)
            for _ in range(25):
                try:
                    os.kill(pid, 0)
                except ProcessLookupError:
                    break
                time.sleep(0.1)
            else:
                os.kill(pid, signal.SIGKILL)
            stopped = True
        except (ValueError, ProcessLookupError, PermissionError):
            pass
        finally:
            try:
                cfg.pid_path.unlink(missing_ok=True)
            except OSError:
                pass
    # Kill any orphaned probe instance belonging to this project.
    try:
        subprocess.run(["pkill", "-f", "xray-config.json"], stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, check=False)
    except OSError:
        pass
    print("SubGuard server stopped." if stopped else "No running SubGuard server found.")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    cfg = Config.load()
    binary = find_xray_binary(cfg.xray_path)
    print(f"python:   {sys.version.split()[0]}")
    print(f"project:  {ROOT}")
    print(f"home:     {cfg.home}")
    print(f"xray:     {binary or 'NOT INSTALLED'}")
    if binary:
        try:
            out = subprocess.check_output([binary, "version"], stderr=subprocess.STDOUT,
                                          timeout=8).decode(errors="replace").strip()
            print(f"version:  {out.splitlines()[0]}")
        except Exception as exc:
            print(f"version:  unavailable ({exc})")
    static = ROOT / "core" / "web" / "static" / "index.html"
    print(f"dashboard: {'ok' if static.is_file() else 'MISSING'}")
    return 0 if binary else 1


def cmd_install(args: argparse.Namespace) -> int:
    script = ROOT / "install.sh"
    if not script.is_file():
        print("[!] install.sh not found", file=sys.stderr)
        return 1
    return subprocess.call(["bash", str(script)] + (["--force"] if args.force else []))


# ---------------------------------------------------------------------------
# Parser
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="subguard",
        description=f"SubGuard {__version__} — automated V2ray/Xray subscription testing for Termux",
    )
    p.add_argument("--version", action="version", version=f"SubGuard {__version__}")
    sub = p.add_subparsers(dest="command")

    s = sub.add_parser("serve", help="start the local web GUI (default)")
    s.add_argument("--port", type=int, default=0)
    s.add_argument("--no-browser", action="store_true")
    s.set_defaults(func=cmd_serve)

    s = sub.add_parser("scan", help="run the testing pipeline in the terminal")
    s.add_argument("subscriptions", nargs="*")
    s.add_argument("--file", help="file containing one subscription per line")
    s.add_argument("--stdin", action="store_true", help="read subscriptions from stdin")
    s.add_argument("--out", help="output subscription file")
    s.add_argument("--format", choices=("base64", "raw"), default="base64")
    s.add_argument("--max-concurrency", type=int)
    s.add_argument("--tcp-timeout", type=float)
    s.add_argument("--http-timeout", type=float)
    s.add_argument("--latency-limit-ms", type=float)
    s.add_argument("--latency-samples", type=int)
    s.add_argument("--xray-path")
    s.set_defaults(func=cmd_scan)

    s = sub.add_parser("export", help="export the last verified subscription")
    s.add_argument("--format", choices=("base64", "raw"), default="base64")
    s.add_argument("--out")
    s.set_defaults(func=cmd_export)

    s = sub.add_parser("status", help="show engine and last scan status")
    s.set_defaults(func=cmd_status)

    s = sub.add_parser("stop", help="stop the local server and probe processes")
    s.set_defaults(func=cmd_stop)

    s = sub.add_parser("check", help="verify installation")
    s.set_defaults(func=cmd_check)

    s = sub.add_parser("install", help="install/upgrade dependencies and xray-core")
    s.add_argument("--force", action="store_true")
    s.set_defaults(func=cmd_install)
    return p


def main(argv: List[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        args = parser.parse_args(["serve"] + (argv or []))
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
