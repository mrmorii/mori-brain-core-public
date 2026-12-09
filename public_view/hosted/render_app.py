"""Minimal public status relay for MORI. Public GET; token-protected publisher POST."""
import hashlib
import hmac
import json
import os
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN = os.environ.get("MORI_PUBLISH_TOKEN", "")
MAX_BODY = 8192
ALLOWED_STATES = {"ready", "unavailable", "online", "offline", "available", "running", "stopped", "unknown", "not_initialized"}
PROVIDER_KEYS = {"local", "gemini", "claude", "manus", "gisoo", "gisoo_claude"}
latest = None

def clean(payload):
    if not isinstance(payload, dict) or payload.get("schema_version") != 1:
        raise ValueError("invalid schema")
    engine = payload.get("engine", "unknown")
    if engine not in ALLOWED_STATES:
        engine = "unknown"
    memory = payload.get("memory_band", "unknown")
    if memory not in {"healthy", "limited", "low"}:
        memory = "unknown"
    components_in = payload.get("components") if isinstance(payload.get("components"), dict) else {}
    components = {}
    for key in ("ollama", "tars", "piri"):
        value = components_in.get(key, "unknown")
        components[key] = value if value in ALLOWED_STATES else "unknown"
    providers_in = payload.get("providers") if isinstance(payload.get("providers"), dict) else {}
    providers = {}
    for key in PROVIDER_KEYS:
        item = providers_in.get(key)
        if isinstance(item, dict):
            providers[key] = {
                "configured": item.get("configured") is True,
                "available": item.get("available") is True,
                "approval_required": item.get("approval_required") is True,
            }
    counts_in = payload.get("job_counts") if isinstance(payload.get("job_counts"), dict) else {}
    counts = {}
    for key in ("pending", "running", "waiting_approval", "completed", "failed", "interrupted"):
        value = counts_in.get(key, 0)
        counts[key] = value if isinstance(value, int) and not isinstance(value, bool) and 0 <= value <= 1000000 else 0
    total = payload.get("total_jobs", 0)
    if not isinstance(total, int) or isinstance(total, bool) or not 0 <= total <= 1000000:
        total = 0
    allowed_agents = {"GPT", "Claude", "Gemini", "Kimi", "Manus", "Piri", "TARS", "Local"}
    agents_in = payload.get("active_agents") if isinstance(payload.get("active_agents"), list) else []
    active_agents = []
    for agent in agents_in[:5]:
        if isinstance(agent, str) and agent in allowed_agents and agent not in active_agents:
            active_agents.append(agent)
    return {
        "schema_version": 1,
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "engine": engine,
        "total_jobs": total,
        "job_counts": counts,
        "active_agents": active_agents,
        "memory_band": memory,
        "components": components,
        "providers": providers,
    }

class Handler(BaseHTTPRequestHandler):
    server_version = "MORI-Status-Relay"
    sys_version = ""
    def log_message(self, *_):
        return
    def send_json(self, code, obj):
        data = json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Access-Control-Allow-Origin", "https://mrmorii.github.io")
        self.send_header("Vary", "Origin")
        self.end_headers()
        self.wfile.write(data)
    def do_GET(self):
        global latest
        if self.path == "/health":
            return self.send_json(200, {"ok": True})
        if self.path == "/api/public-status":
            if latest is None:
                fallback = {
                    "schema_version": 1,
                    "updated_at": datetime.now(timezone.utc).isoformat(),
                    "engine": "unavailable",
                    "total_jobs": 0,
                    "job_counts": {"pending": 0, "running": 0, "waiting_approval": 0, "completed": 0, "failed": 0, "interrupted": 0},
                    "memory_band": "limited",
                    "components": {"ollama": "offline", "tars": "offline", "piri": "offline"},
                    "providers": {},
                    "data_state": "waiting_for_local_update",
                }
                return self.send_json(200, fallback)
            result = dict(latest)
            try:
                updated = datetime.fromisoformat(result["updated_at"].replace("Z", "+00:00"))
                stale = (datetime.now(timezone.utc) - updated).total_seconds() > 180
            except Exception:
                stale = True
            if stale:
                result["engine"] = "unavailable"
                result["components"] = {"ollama": "offline", "tars": "offline", "piri": "offline"}
                result["providers"] = {key: {"configured": value.get("configured") is True, "available": False, "approval_required": value.get("approval_required") is True} for key, value in result.get("providers", {}).items()}
                result["data_state"] = "stale_local_snapshot"
            else:
                result["data_state"] = "live"
            return self.send_json(200, result)
        return self.send_json(404, {"error": "not_found"})
    def do_POST(self):
        global latest
        if self.path != "/api/publish":
            return self.send_json(404, {"error": "not_found"})
        supplied = self.headers.get("Authorization", "")
        expected = "Bearer " + TOKEN if TOKEN else ""
        if not TOKEN or not hmac.compare_digest(supplied, expected):
            return self.send_json(401, {"error": "unauthorized"})
        size_header = self.headers.get("Content-Length", "0")
        body = b""
        try:
            size = int(size_header)
            if size < 1 or size > MAX_BODY:
                return self.send_json(413, {"error": "invalid_size"})
            body = self.rfile.read(size)
            if len(body) != size:
                raise ValueError("incomplete request body")
            latest = clean(json.loads(body.decode("utf-8")))
            digest = hashlib.sha256(body).hexdigest()
            print("MORI publish accepted:", f"body_bytes={len(body)}", f"sha256={digest}", flush=True)
            return self.send_json(200, {"ok": True, "updated_at": latest["updated_at"]})
        except Exception as exc:
            # Log metadata only; never log request bodies or authorization headers.
            digest = hashlib.sha256(body).hexdigest() if body else "empty"
            print(
                "MORI publish rejected:",
                type(exc).__name__,
                str(exc),
                f"content_length={size_header}",
                f"body_bytes={len(body)}",
                f"sha256={digest}",
                flush=True,
            )
            return self.send_json(400, {"error": "invalid_payload"})

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "10000"))
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()
