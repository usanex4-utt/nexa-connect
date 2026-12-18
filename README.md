# Nexa Live Location — Backend Only

This repository contains only the FastAPI backend. No frontend, website pages, Android app, custom domain, or external database are included.

## Deploy on Render

- Build command: `pip install -r requirements.txt`
- Start command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
- Set `ADMIN_KEY` to a long, private random secret.
- Optional: set `SESSION_TTL_HOURS` (default: 1).

Render can read `render.yaml` automatically.

## API

- `GET /` — health check
- `POST /api/admin/sessions` — create a one-hour share session; header `X-Admin-Key`
- `POST /api/share/{token}/consent?consent=true` — record explicit recipient consent
- `POST /api/share/{token}/location` — submit GPS coordinates after consent
- `GET /api/admin/sessions` — list sessions; header `X-Admin-Key`
- `GET /api/admin/sessions/{token}` — get one session; header `X-Admin-Key`
- `POST /api/admin/sessions/{token}/stop` — revoke a session; header `X-Admin-Key`
- `POST /api/share/{token}/stop` — recipient stops sharing

Location updates must be initiated by a client page/app that obtains browser/device location permission after the user agrees. This backend cannot itself display a permission prompt or obtain GPS coordinates.

## Important limitations

- Sessions are stored in process memory. A Render restart or redeploy clears them. This is a prototype only, not persistent production storage.
- The recipient must explicitly agree and grant device/browser location permission.
- Browser GPS access normally requires HTTPS and the sharing page to remain open. Background updates are not guaranteed.
- District lookup uses public reverse geocoding and is best-effort; results may be approximate or unavailable.
- Keep `ADMIN_KEY` secret. Anyone with a share token can attempt to submit updates after the recipient has consented.
