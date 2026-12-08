# MORI live status relay

A small public read-only status API for the MORI GitHub Pages dashboard.

## Security model
- Public GET `/api/public-status` returns only a fixed allowlist of coarse status fields.
- POST `/api/publish` requires `Authorization: Bearer <MORI_PUBLISH_TOKEN>`.
- Job IDs, job text, file paths, commands, API keys, and desktop controls are never accepted or exposed.
- No secret is stored in this repository.
- The latest snapshot is held in memory. Keep the laptop publisher running to send a new snapshot every 60 seconds.

## Deploy on Render (free)
1. Sign in to Render using the GitHub account that owns this repository.
2. Choose **New → Blueprint** and connect `mrmorii/mori-brain-core-public`.
3. Select branch `live-status-backend`. Render reads the root `render.yaml`.
4. Review the service: it must be a single **Free** web service named `mori-live-status-api`. No database or paid add-on is needed.
5. When prompted for `MORI_PUBLISH_TOKEN`, generate a secret locally with:
   `python -c "import secrets; print(secrets.token_urlsafe(32))"`
   Enter that value in Render. Never commit it or send it in chat.
6. Deploy. Copy the actual `onrender.com` service URL from Render.

## Start the laptop publisher
Open PowerShell on the laptop and run:
```powershell
$env:MORI_PUBLIC_API = "https://YOUR-SERVICE.onrender.com"
$secure = Read-Host "Paste the MORI_PUBLISH_TOKEN from Render" -AsSecureString
$env:MORI_PUBLISH_TOKEN = [System.Net.NetworkCredential]::new("", $secure).Password
python C:\Users\nazanin\ai-bridge\public_view\hosted\publish_status.py
```
Keep the existing local status server on port 8769 running. Stop the publisher with Ctrl+C.

## Free-tier behavior
Render free web services sleep after 15 minutes without inbound traffic. The 60-second publisher keeps the service active while the laptop and publisher are running. If the laptop is off long enough for Render to sleep, its in-memory snapshot is cleared; the next publish restores it.
