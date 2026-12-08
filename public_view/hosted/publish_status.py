"""Publish sanitized local MORI status to the hosted relay. No secrets are stored in this file."""
import os
import time
import urllib.request

LOCAL_URL = "http://127.0.0.1:8769/api/public-status"
REMOTE_BASE = os.environ.get("MORI_PUBLIC_API", "").rstrip("/")
TOKEN = os.environ.get("MORI_PUBLISH_TOKEN", "")
INTERVAL = 60
LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

def publish():
    if not REMOTE_BASE or not TOKEN:
        raise RuntimeError("Set MORI_PUBLIC_API and MORI_PUBLISH_TOKEN environment variables.")
    with LOCAL_OPENER.open(LOCAL_URL, timeout=8) as response:
        payload = response.read(8192)
    request = urllib.request.Request(
        REMOTE_BASE + "/api/publish",
        data=payload,
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + TOKEN},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=12) as response:
        print("Published:", response.status, response.read().decode("utf-8"), flush=True)

if __name__ == "__main__":
    while True:
        try:
            publish()
        except Exception as exc:
            print("Publish failed:", type(exc).__name__, str(exc), flush=True)
        time.sleep(INTERVAL)
