"""Notifikasi pipeline ke file log dan webhook (Discord atau Slack).

URL webhook dibaca dari ALERT_WEBHOOK_URL. Pengiriman tidak pernah melempar error,
agar kegagalan notifikasi tidak menutupi error pipeline yang sebenarnya.
"""

import json
import logging
import os
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

log = logging.getLogger("monitoring")

SECRET_VARS = ["FIRMS_MAP_KEY", "GFW_API_KEY", "ALERT_WEBHOOK_URL"]


def monitor_dir():
    return Path(os.getenv("FIREWATCH_DIR", ".")) / "data" / "monitoring"


def redact(text):
    """Sembunyikan nilai secret bila ikut terbawa di pesan error."""
    for name in SECRET_VARS:
        value = os.getenv(name)
        if value:
            text = text.replace(value, f"<{name}>")
    return text


def payload(url, message):
    field = "content" if "discord" in url else "text"
    return {field: message[:1900]}  # Discord membatasi 2000 karakter


def notify(message):
    """Kembalikan True bila terkirim ke webhook."""
    message = redact(message)
    log.warning("ALERT: %s", message)
    try:
        monitor_dir().mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with open(monitor_dir() / "alerts.log", "a", encoding="utf-8") as fh:
            fh.write(f"{stamp} {message.replace(chr(10), ' | ')}\n")
    except OSError as err:
        log.error("Gagal menulis alerts.log: %s", err)

    url = os.getenv("ALERT_WEBHOOK_URL")
    if not url:
        return False
    try:
        request = urllib.request.Request(
            url,
            data=json.dumps(payload(url, message)).encode(),
            headers={"Content-Type": "application/json", "User-Agent": "firewatch-nusantara"},
        )
        with urllib.request.urlopen(request, timeout=15):
            return True
    except Exception as err:  # noqa: BLE001 - jangan pernah menggagalkan pipeline
        log.error("Webhook gagal: %s", type(err).__name__)  # tanpa URL
        return False
