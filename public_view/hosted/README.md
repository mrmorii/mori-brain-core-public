# MORI live status relay

A small public read-only status API for the MORI GitHub Pages dashboard.

## Security model
- Public GET `/api/public-status` returns only a fixed allowlist of coarse status fields.
- POST `/api/publish` requires `Authorization: Bearer <MORI_PUBLISH_TOKEN>`.
- The laptop publisher reads only `/api/status`, `/api/jobs`, and `/api/providers` from the local loopback AI Bridge server on `127.0.0.1:8766`.
- Only coarse engine state, aggregate job counts, memory band, component states, and provider readiness flags are sent.
- Job IDs, job titles/text, model names, file paths, commands, screenshots, API keys, and desktop controls are never sent.
- No secret is stored in this repository.
- The latest snapshot is held in memory. Keep the laptop publisher running to send a new snapshot every 60 seconds.

## Deploy on Render (free)
1. Sign in to Render using the GitHub account that owns this repository.
2. Connect `mrmorii/mori-brain-core-public`.
3. Select branch `live-status-backend`. Render reads the root `render.yaml`.
4. The service must be a single **Free** web service named `mori-live-status-api`. No database or paid add-on is needed.
5. Set the Render environment variable `MORI_PUBLISH_TOKEN`. Keep its value private; never commit it or send it in chat.
6. Deploy. The configured service URL is `https://mori-live-status-api.onrender.com`.

## Start the laptop publisher
The AI Bridge local status server must already be running on `127.0.0.1:8766`.

From the repository root, first test the sanitized payload without sending it:
```powershell
python public_view/hosted/publish_status.py --dry-run
```

Then start continuous publishing:
```powershell
python public_view/hosted/publish_status.py
```

The publisher asks for `MORI_PUBLISH_TOKEN` using hidden terminal input. The token is not written to this repository or printed. It publishes every 60 seconds. Stop it with Ctrl+C.

Optional: set `MORI_PUBLIC_API` only if the Render service URL changes. The default is the configured MORI service URL.

## Free-tier behavior
Render free web services sleep after 15 minutes without inbound traffic. The 60-second publisher keeps the service active while the laptop and publisher are running. If the laptop is off long enough for Render to sleep, its in-memory snapshot is cleared; the next publish restores it.
