"""Publish a strictly allowlisted MORI status snapshot to the hosted relay.

Reads only the local read-only status, jobs-count, and provider endpoints.
Never sends job IDs/titles, model names, file paths, commands, screenshots, or secrets.
"""
from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import time
import urllib.error
import urllib.request

LOCAL_BASE = os.environ.get("MORI_LOCAL_API", "http://127.0.0.1:8766").rstrip("/")
REMOTE_BASE = os.environ.get(
    "MORI_PUBLIC_API", "https://mori-live-status-api.onrender.com"
).rstrip("/")
INTERVAL_SECONDS = 60
MAX_LOCAL_BYTES = 16 * 1024
MAX_PUBLISH_BYTES = 8 * 1024
PROVIDER_KEYS = ("local", "gemini", "claude", "manus", "gisoo", "gisoo_claude")
JOB_STATES = ("pending", "running", "waiting_approval", "completed", "failed", "interrupted")
ALLOWED_ENGINE_STATES = {"ready", "not_initialized", "unavailable"}
ALLOWED_COMPONENT_STATES = {
    "ready", "unavailable", "online", "offline", "available",
    "running", "stopped", "unknown", "not_initialized",
}
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def read_local_json(path: str) -> dict:
    request = urllib.request.Request(
        LOCAL_BASE + path,
        headers={"Accept": "application/json", "User-Agent": "MORI-Status-Publisher/1"},
        method="GET",
    )
    with OPENER.open(request, timeout=5) as response:
        if response.status != 200:
            raise RuntimeError("Local status endpoint unavailable.")
        raw = response.read(MAX_LOCAL_BYTES + 1)
    if not raw or len(raw) > MAX_LOCAL_BYTES:
        raise RuntimeError("Local status response size invalid.")
    value = json.loads(raw.decode("utf-8"))
    if not isinstance(value, dict) or value.get("schema_version") != 1:
        raise RuntimeError("Local status schema invalid.")
    return value


def safe_state(value: object) -> str:
    return value if isinstance(value, str) and value in ALLOWED_COMPONENT_STATES else "unknown"


def build_public_payload() -> dict:
    status = read_local_json("/api/status")
    jobs = read_local_json("/api/jobs")
    provider_doc = read_local_json("/api/providers")

    memory = status.get("runtime", {}).get("memory", {})
    total_mb = memory.get("total_mb")
    free_mb = memory.get("free_mb")
    if (
        type(total_mb) is not int or type(free_mb) is not int
        or total_mb <= 0 or free_mb < 0 or free_mb > total_mb
    ):
        raise RuntimeError("Local memory status invalid.")

    memory_band = "healthy" if free_mb >= 1024 else ("limited" if free_mb >= 512 else "low")

    components_in = status.get("components", {})
    if not isinstance(components_in, dict):
        components_in = {}
    ollama = components_in.get("ollama", {})
    tars = components_in.get("tars_mcp", {})
    piri = components_in.get("piri", {})
    if not all(isinstance(item, dict) for item in (ollama, tars, piri)):
        raise RuntimeError("Local component status invalid.")

    engine = jobs.get("engine", "unknown")
    if engine not in ALLOWED_ENGINE_STATES:
        engine = "unknown"

    counts_in = jobs.get("jobs_by_status", {})
    if not isinstance(counts_in, dict):
        counts_in = {}
    counts = {}
    for key in JOB_STATES:
        value = counts_in.get(key, 0)
        counts[key] = value if type(value) is int and 0 <= value <= 1_000_000 else 0

    total_jobs = jobs.get("total_jobs", sum(counts.values()))
    if type(total_jobs) is not int or not 0 <= total_jobs <= 1_000_000:
        total_jobs = sum(counts.values())
    if sum(counts.values()) != total_jobs:
        total_jobs = sum(counts.values())

    providers_in = provider_doc.get("providers", {})
    if not isinstance(providers_in, dict):
        providers_in = {}
    providers = {}
    for key in PROVIDER_KEYS:
        item = providers_in.get(key, {})
        if not isinstance(item, dict):
            item = {}
        providers[key] = {
            "configured": item.get("configured") is True,
            "available": item.get("available") is True,
            "approval_required": item.get("approval_required") is True,
        }

    # Publish only canonical agent labels for currently running jobs; never IDs or titles.
    allowed_agents = {"GPT", "Claude", "Gemini", "Kimi", "Manus", "Piri", "TARS", "Local"}
    active_agents = []
    recent_jobs = jobs.get("recent_jobs", [])
    if isinstance(recent_jobs, list):
        for job in recent_jobs:
            if not isinstance(job, dict) or job.get("status") != "running":
                continue
            raw_agent = job.get("agent") or job.get("provider")
            if isinstance(raw_agent, str):
                candidate = raw_agent.strip()
                aliases = {"claude": "Claude", "gemini": "Gemini", "kimi": "Kimi", "manus": "Manus", "piri": "Piri", "tars": "TARS", "local": "Local", "gpt": "GPT"}
                canonical = aliases.get(candidate.lower())
                if canonical in allowed_agents and canonical not in active_agents:
                    active_agents.append(canonical)
    # Explicit allowlist: do not copy any source object wholesale.
    return {
        "schema_version": 1,
        "engine": engine,
        "total_jobs": total_jobs,
        "job_counts": counts,
        "active_agents": active_agents[:5],
        "memory_band": memory_band,
        "components": {
            "ollama": safe_state(ollama.get("state")),
            "tars": safe_state(tars.get("state")),
            "piri": safe_state(piri.get("state")),
        },
        "providers": providers,
    }


def publish_once(token: str, *, dry_run: bool = False) -> None:
    payload = build_public_payload()
    encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    if len(encoded) > MAX_PUBLISH_BYTES:
        raise RuntimeError("Sanitized publish payload exceeds size limit.")
    print("Publish payload:", f"bytes={len(encoded)}", f"sha256={hashlib.sha256(encoded).hexdigest()}", flush=True)
    if dry_run:
        print(json.dumps(payload, ensure_ascii=False, indent=2), flush=True)
        return
    if not token:
        raise RuntimeError("MORI_PUBLISH_TOKEN is required.")

    request = urllib.request.Request(
        REMOTE_BASE + "/api/publish",
        data=encoded,
        headers={
            "Content-Type": "application/json",
            "Authorization": "Bearer " + token,
            "User-Agent": "MORI-Status-Publisher/1",
        },
        method="POST",
    )
    try:
        with OPENER.open(request, timeout=12) as response:
            if response.status != 200:
                raise RuntimeError("Hosted relay rejected the publish request.")
            print("Published sanitized MORI status:", response.status, flush=True)
    except urllib.error.HTTPError as exc:
        # Report only the relay's small allowlisted error code; never echo headers or request data.
        safe_code = ""
        try:
            error_doc = json.loads(exc.read(MAX_PUBLISH_BYTES).decode("utf-8"))
            candidate = error_doc.get("error") if isinstance(error_doc, dict) else None
            if candidate in {"unauthorized", "invalid_size", "invalid_payload", "not_found"}:
                safe_code = candidate
        except (UnicodeDecodeError, json.JSONDecodeError, AttributeError):
            pass
        suffix = f" ({safe_code})" if safe_code else ""
        raise RuntimeError(f"Hosted relay returned HTTP {exc.code}{suffix}.") from None
    except urllib.error.URLError:
        raise RuntimeError("Hosted relay is unreachable.") from None


def main() -> None:
    parser = argparse.ArgumentParser(description="Publish sanitized local MORI status.")
    parser.add_argument("--once", action="store_true", help="Publish one snapshot and exit.")
    parser.add_argument("--dry-run", action="store_true", help="Build and print the safe payload; do not send.")
    parser.add_argument("--interval", type=int, default=INTERVAL_SECONDS)
    args = parser.parse_args()
    if not 15 <= args.interval <= 300:
        parser.error("--interval must be between 15 and 300 seconds.")

    token = os.environ.get("MORI_PUBLISH_TOKEN", "")
    if not args.dry_run and not token:
        token = getpass.getpass("MORI_PUBLISH_TOKEN (hidden input): ").strip()
    if not args.dry_run and not token:
        raise SystemExit("No token supplied; publisher not started.")

    while True:
        try:
            publish_once(token, dry_run=args.dry_run)
        except Exception as exc:
            print("Publish failed:", type(exc).__name__, str(exc), flush=True)
        if args.once or args.dry_run:
            break
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
