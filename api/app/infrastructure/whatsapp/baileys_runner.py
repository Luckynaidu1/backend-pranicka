"""Spawn Node Baileys bridge (QR linking) when WHATSAPP_PROVIDER=baileys."""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path
from typing import Optional

import httpx

from app.core.config import Settings

_process: Optional[subprocess.Popen] = None


def _platform_api_root() -> Path:
    return Path(__file__).resolve().parents[4]


def _bridge_dir() -> Path:
    return _platform_api_root() / "whatsapp-bridge"


def resolve_baileys_auth_dir(settings: Settings) -> Path:
    raw = (settings.WHATSAPP_BAILEYS_AUTH_DIR or ".whatsapp-auth").strip()
    p = Path(raw)
    if p.is_absolute():
        return p
    return (_platform_api_root() / p).resolve()


def bridge_base_url(settings: Settings) -> str:
    if settings.WHATSAPP_BAILEYS_BRIDGE_URL.strip():
        return settings.WHATSAPP_BAILEYS_BRIDGE_URL.rstrip("/")
    port = settings.WHATSAPP_BAILEYS_BRIDGE_PORT
    return f"http://127.0.0.1:{port}"


def _bridge_healthy(base_url: str) -> bool:
    try:
        r = httpx.get(f"{base_url}/health", timeout=1.5)
        return r.status_code == 200
    except httpx.HTTPError:
        return False


def ensure_baileys_bridge(settings: Settings) -> None:
    """Start Node bridge once if provider is baileys and nothing is listening."""
    global _process
    if settings.WHATSAPP_PROVIDER != "baileys":
        return

    base = bridge_base_url(settings)
    if _bridge_healthy(base):
        return

    bridge = _bridge_dir()
    entry = bridge / "server.mjs"
    if not entry.is_file():
        raise RuntimeError(f"WhatsApp bridge missing at {entry}")

    node_modules = bridge / "node_modules"
    if not node_modules.is_dir():
        raise RuntimeError(
            f"Run: cd {bridge} && npm install  (required for Baileys QR)"
        )

    env = os.environ.copy()
    env["WHATSAPP_BAILEYS_AUTH_DIR"] = str(resolve_baileys_auth_dir(settings))
    env["WHATSAPP_BRIDGE_PORT"] = str(settings.WHATSAPP_BAILEYS_BRIDGE_PORT)

    _process = subprocess.Popen(
        [os.environ.get("NODE", "node"), "server.mjs"],
        cwd=str(bridge),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )

    deadline = time.time() + 45
    while time.time() < deadline:
        if _process.poll() is not None:
            out = (_process.stdout.read() if _process.stdout else b"").decode("utf-8", "ignore")
            raise RuntimeError(f"WhatsApp bridge exited early:\n{out[-2000:]}")
        if _bridge_healthy(base):
            return
        time.sleep(0.4)

    raise RuntimeError("WhatsApp bridge did not become ready in time")


def stop_baileys_bridge() -> None:
    global _process
    if _process and _process.poll() is None:
        _process.terminate()
        try:
            _process.wait(timeout=8)
        except subprocess.TimeoutExpired:
            _process.kill()
    _process = None