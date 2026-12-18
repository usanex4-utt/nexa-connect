# Nexa Connect API

A lightweight FastAPI backend for time-limited, consent-based live location sharing sessions.

## Important
- This repository contains **backend only**. It does not include a website, mobile app, or browser geolocation client.
- A URL by itself cannot request GPS access. A recipient-facing webpage must clearly explain the sharing request, obtain the recipient's affirmative consent, then call the browser Geolocation API over HTTPS and send updates to this API.
- Location must never be collected or sent before the recipient explicitly agrees and grants browser permission.
- Browser location updates normally work only while the sharing page remains open; background tracking is not guaranteed.
- Sessions are stored in memory and are lost when the service restarts or redeploys. This is a prototype, not durable production storage.

## Deploy on Render
1. Push these files to a GitHub repository.
2. In Render, create a new **Web Service** from that repository.
3. Render can use `render.yaml`; otherwise set:
   - Build command: `pip install -r requirements.txt`
   - Start command: `uvicorn main:app --host 0.0.0.0 --port $PORT`
4. Add environment variable `ADMIN_KEY` with a long, random secret. Do not share it.
5. Optional: set `SESSION_TTL_HOURS` (default `1`).

## API
- `GET /` — health check
- `POST /api/admin/sessions` — create a session; header `X-Admin-Key: <ADMIN_KEY>`
- `POST /api/share/{token}/consent?consent=true` — record recipient consent
- `POST /api/share/{token}/location` — submit coordinates after consent
- `POST /api/share/{token}/stop` — recipient stops sharing
- `GET /api/admin/sessions` — list sessions; admin header required
- `GET /api/admin/sessions/{token}` — view latest location; admin header required
- `POST /api/admin/sessions/{token}/stop` — admin stops a session

## Location payload
```json
{
  "latitude": 26.8,
  "longitude": 82.2,
  "accuracy_m": 20
}
```

The API does not reverse-geocode district names. A future recipient-facing client or a separate geocoding feature would be needed for a district label and map UI.
