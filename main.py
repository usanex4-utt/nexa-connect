import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx
from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(
    title="Nexa Live Location API",
    description="Backend-only API for consent-based, time-limited location sharing.",
    version="1.0.0",
)

ADMIN_KEY = os.getenv("ADMIN_KEY", "")
SESSION_TTL_HOURS = int(os.getenv("SESSION_TTL_HOURS", "1"))

# Temporary in-memory storage. Data is lost when the server restarts.
sessions = {}


def now_utc():
    return datetime.now(timezone.utc)


def require_admin(x_admin_key: str = Header(default="")):
    if not ADMIN_KEY or not secrets.compare_digest(x_admin_key, ADMIN_KEY):
        raise HTTPException(status_code=401, detail="Unauthorized")


def get_active_session(token: str):
    item = sessions.get(token)
    if not item:
        raise HTTPException(status_code=404, detail="Sharing link not found")

    if not item["active"]:
        raise HTTPException(status_code=410, detail="Sharing link has been stopped")

    if now_utc() >= item["expires_at"]:
        item["active"] = False
        item["latitude"] = None
        item["longitude"] = None
        raise HTTPException(status_code=410, detail="Sharing link has expired")

    return item


class LocationUpdate(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy: Optional[float] = Field(default=None, ge=0)
    consent: bool


@app.get("/")
def health():
    return {"status": "ok", "service": "nexa-live-location-api"}


@app.post("/api/admin/sessions")
def create_session(x_admin_key: str = Header(default="")):
    require_admin(x_admin_key)

    token = secrets.token_urlsafe(32)
    created = now_utc()
    expires = created + timedelta(hours=SESSION_TTL_HOURS)

    sessions[token] = {
        "created_at": created,
        "expires_at": expires,
        "active": True,
        "consent": False,
        "latitude": None,
        "longitude": None,
        "accuracy": None,
        "district": None,
        "updated_at": None,
    }

    return {
        "token": token,
        "share_path": f"/api/share/{token}",
        "expires_at": expires.isoformat(),
    }


@app.post("/api/share/{token}/consent")
def record_consent(token: str, consent: bool):
    item = get_active_session(token)
    if consent is not True:
        raise HTTPException(status_code=403, detail="Consent is required")
    item["consent"] = True
    return {"success": True, "consent": True}


@app.post("/api/share/{token}/location")
async def update_location(token: str, data: LocationUpdate):
    item = get_active_session(token)

    if not data.consent or not item["consent"]:
        raise HTTPException(
            status_code=403,
            detail="The recipient must first explicitly consent to sharing.",
        )

    item["latitude"] = data.latitude
    item["longitude"] = data.longitude
    item["accuracy"] = data.accuracy
    item["updated_at"] = now_utc()

    # Best-effort reverse geocoding. District may be unavailable or approximate.
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(
                "https://nominatim.openstreetmap.org/reverse",
                params={
                    "lat": data.latitude,
                    "lon": data.longitude,
                    "format": "jsonv2",
                    "zoom": 10,
                },
                headers={"User-Agent": "NexaLiveLocation/1.0"},
            )
            if response.status_code == 200:
                address = response.json().get("address", {})
                item["district"] = (
                    address.get("county")
                    or address.get("state_district")
                    or address.get("city_district")
                    or address.get("city")
                    or address.get("town")
                )
    except httpx.HTTPError:
        pass

    return {
        "success": True,
        "updated_at": item["updated_at"].isoformat(),
        "district": item["district"],
    }


@app.get("/api/admin/sessions")
def list_sessions(x_admin_key: str = Header(default="")):
    require_admin(x_admin_key)

    results = []
    for token, item in sessions.items():
        expired = now_utc() >= item["expires_at"]
        if expired:
            item["active"] = False
            item["latitude"] = None
            item["longitude"] = None

        results.append({
            "token": token,
            "active": item["active"],
            "consent": item["consent"],
            "latitude": item["latitude"],
            "longitude": item["longitude"],
            "accuracy": item["accuracy"],
            "district": item["district"],
            "updated_at": (
                item["updated_at"].isoformat()
                if item["updated_at"] else None
            ),
            "expires_at": item["expires_at"].isoformat(),
        })

    return {"sessions": results}


@app.get("/api/admin/sessions/{token}")
def get_session_location(
    token: str,
    x_admin_key: str = Header(default=""),
):
    require_admin(x_admin_key)
    item = sessions.get(token)

    if not item:
        raise HTTPException(status_code=404, detail="Session not found")

    if now_utc() >= item["expires_at"]:
        item["active"] = False
        item["latitude"] = None
        item["longitude"] = None

    return {
        "active": item["active"],
        "consent": item["consent"],
        "latitude": item["latitude"],
        "longitude": item["longitude"],
        "accuracy": item["accuracy"],
        "district": item["district"],
        "updated_at": (
            item["updated_at"].isoformat()
            if item["updated_at"] else None
        ),
        "expires_at": item["expires_at"].isoformat(),
    }


@app.post("/api/admin/sessions/{token}/stop")
def stop_session(
    token: str,
    x_admin_key: str = Header(default=""),
):
    require_admin(x_admin_key)
    item = sessions.get(token)

    if not item:
        raise HTTPException(status_code=404, detail="Session not found")

    item["active"] = False
    item["consent"] = False
    item["latitude"] = None
    item["longitude"] = None
    item["accuracy"] = None

    return {"success": True, "sharing": False}


@app.post("/api/share/{token}/stop")
def recipient_stop_sharing(token: str):
    item = sessions.get(token)

    if not item:
        raise HTTPException(status_code=404, detail="Session not found")

    item["active"] = False
    item["consent"] = False
    item["latitude"] = None
    item["longitude"] = None
    item["accuracy"] = None

    return {"success": True, "sharing": False}
