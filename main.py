
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import FastAPI, Header, HTTPException
from pydantic import BaseModel, Field

app = FastAPI(
    title="Nexa Connect API",
    description="Consent-based live location sharing API",
    version="1.0.0"
)

ADMIN_KEY = os.getenv("ADMIN_KEY")
SESSION_TTL_HOURS = int(os.getenv("SESSION_TTL_HOURS", "1"))

# Temporary in-memory storage.
# Data is lost when the server restarts.
sessions = {}


def utcnow():
    return datetime.now(timezone.utc)


def require_admin(x_admin_key: Optional[str]):
    if not ADMIN_KEY:
        raise HTTPException(
            status_code=503,
            detail="ADMIN_KEY is not configured"
        )

    if not x_admin_key or not secrets.compare_digest(
        x_admin_key, ADMIN_KEY
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid admin key"
        )


def get_session(token: str):
    item = sessions.get(token)

    if not item:
        raise HTTPException(
            status_code=404,
            detail="Session not found"
        )

    if item["expires_at"] <= utcnow():
        sessions.pop(token, None)
        raise HTTPException(
            status_code=410,
            detail="Session expired"
        )

    if item["stopped"]:
        raise HTTPException(
            status_code=410,
            detail="Sharing has been stopped"
        )

    return item


class LocationUpdate(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy_m: Optional[float] = Field(default=None, ge=0)
    captured_at: Optional[datetime] = None


@app.get("/")
def health():
    return {
        "status": "ok",
        "service": "nexa-connect-api"
    }


@app.post("/api/admin/sessions")
def create_session(
    x_admin_key: Optional[str] = Header(default=None)
):
    require_admin(x_admin_key)

    token = secrets.token_urlsafe(32)
    now = utcnow()

    sessions[token] = {
        "created_at": now,
        "expires_at": now + timedelta(
            hours=SESSION_TTL_HOURS
        ),
        "consent": False,
        "consented_at": None,
        "latest_location": None,
        "stopped": False
    }

    return {
        "token": token,
        "share_path": f"/share/{token}",
        "expires_at": sessions[token]["expires_at"],
        "message": "A consent page is required before location sharing."
    }


@app.post("/api/share/{token}/consent")
def record_consent(token: str, consent: bool):
    item = get_session(token)

    if consent is not True:
        item["consent"] = False
        item["consented_at"] = None
        item["latest_location"] = None

        return {
            "ok": True,
            "consent": False
        }

    item["consent"] = True
    item["consented_at"] = utcnow()

    return {
        "ok": True,
        "consent": True
    }


@app.post("/api/share/{token}/location")
def update_location(
    token: str,
    update: LocationUpdate
):
    item = get_session(token)

    if not item["consent"]:
        raise HTTPException(
            status_code=403,
            detail="Recipient consent is required"
        )

    item["latest_location"] = {
        "latitude": update.latitude,
        "longitude": update.longitude,
        "accuracy_m": update.accuracy_m,
        "captured_at": update.captured_at or utcnow()
    }

    return {
        "ok": True,
        "received_at": utcnow()
    }


@app.post("/api/share/{token}/stop")
def recipient_stop(token: str):
    item = get_session(token)

    item["stopped"] = True
    item["consent"] = False
    item["latest_location"] = None

    return {
        "ok": True,
        "sharing": False
    }


@app.get("/api/admin/sessions")
def list_sessions(
    x_admin_key: Optional[str] = Header(default=None)
):
    require_admin(x_admin_key)

    now = utcnow()

    return {
        "sessions": [
            {
                "token": token,
                "created_at": item["created_at"],
                "expires_at": item["expires_at"],
                "consent": item["consent"],
                "stopped": item["stopped"],
                "has_location": (
                    item["latest_location"] is not None
                ),
                "expired": item["expires_at"] <= now
            }
            for token, item in sessions.items()
        ]
    }


@app.get("/api/admin/sessions/{token}")
def get_session_details(
    token: str,
    x_admin_key: Optional[str] = Header(default=None)
):
    require_admin(x_admin_key)

    item = get_session(token)

    return {
        "token": token,
        "created_at": item["created_at"],
        "expires_at": item["expires_at"],
        "consent": item["consent"],
        "consented_at": item["consented_at"],
        "latest_location": item["latest_location"]
    }


@app.post("/api/admin/sessions/{token}/stop")
def admin_stop(
    token: str,
    x_admin_key: Optional[str] = Header(default=None)
):
    require_admin(x_admin_key)

    item = get_session(token)

    item["stopped"] = True
    item["consent"] = False
    item["latest_location"] = None

    return {
        "ok": True,
        "sharing": False
    }
