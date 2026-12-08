# MORI live status relay

This folder contains a small public read-only status API for the GitHub Pages dashboard.

## Security model
- GET /api/public-status exposes only a fixed allowlist of coarse status fields.
- POST /api/publish requires the secret MORI_PUBLISH_TOKEN as a Bearer token.
- No job IDs, job text, file paths, commands, API keys, or desktop controls are accepted.
- The service keeps the latest snapshot in memory. A free Render instance can sleep after 15 minutes without traffic; the laptop publisher below sends a snapshot every 60 seconds while it is running.

## Deploy
1. Create a free Render account and connect the GitHub repository.
2. Create a Web Service from this repository; set Root Directory to public_view/hosted.
3. Choose the Free plan. Build command: python -m py_compile render_app.py
4. Start command: python render_app.py
5. Add environment variable MORI_PUBLISH_TOKEN with a long random secret generated locally. Never put it in GitHub or this file.
6. Deploy. The public API base URL will be the Render onrender.com address.

## Laptop publisher
Set these two Windows environment variables in a local PowerShell window:
$env:MORI_PUBLIC_API = "https://YOUR-SERVICE.onrender.com"
$env:MORI_PUBLISH_TOKEN = "the-same-secret"
Then run:
python C:\Users\nazanin\ai-bridge\public_view\hosted\publish_status.py

Keep the existing local status server on port 8769 running. Stop the publisher with Ctrl+C.
