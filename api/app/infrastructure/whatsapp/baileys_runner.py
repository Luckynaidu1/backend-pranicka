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


def _compact_bridge_error(raw: str) -> str:
    """Short message for hotel UI — avoid dumping full Node stack traces."""
    text = (raw or "").strip()
    if not text:
        return "WhatsApp bridge failed to start. Redeploy the API or run npm install in whatsapp-bridge."
    if "SyntaxError" in text:
        line = next((ln.strip() for ln in text.splitlines() if ln.strip().startswith("SyntaxError:")), "")
        return line or "WhatsApp bridge has a JavaScript syntax error — redeploy the latest backend."
    if "Run: cd" in text and "npm install" in text:
        return "WhatsApp bridge dependencies missing on the server (npm install in whatsapp-bridge)."
    if len(text) > 280:
        return f"{text[:280]}…"
    return text


def _bridge_dir(settings: Settings | None = None) -> Path:
    explicit = (settings.WHATSAPP_BAILEYS_BRIDGE_DIR.strip() if settings else "") or ""
    if explicit:
        p = Path(explicit)
        if (p / "server.mjs").is_file():
            return p.resolve()
        if p.name != "whatsapp-bridge" and (p / "whatsapp-bridge" / "server.mjs").is_file():
            return (p / "whatsapp-bridge").resolve()
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "whatsapp-bridge"
        if (candidate / "server.mjs").is_file():
            return candidate
    return here.parents[4] / "whatsapp-bridge"


def _platform_api_root(settings: Settings | None = None) -> Path:
    return _bridge_dir(settings).parent


def resolve_baileys_auth_dir(settings: Settings) -> Path:
    raw = (settings.WHATSAPP_BAILEYS_AUTH_DIR or ".whatsapp-auth").strip()
    p = Path(raw)
    if p.is_absolute():
        return p
    return (_platform_api_root(settings) / p).resolve()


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

    bridge = _bridge_dir(settings)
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
            raise RuntimeError(
                f"WhatsApp bridge exited early: {_compact_bridge_error(out[-2000:])}"
            )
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