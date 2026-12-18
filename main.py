
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

app = FastAPI(title="Nexa Connect API", version="1.1.0")

ADMIN_KEY = os.getenv("ADMIN_KEY")
SESSION_TTL_HOURS = int(os.getenv("SESSION_TTL_HOURS", "1"))

sessions = {}


def utcnow():
    return datetime.now(timezone.utc)


def require_admin(key: Optional[str]):
    if not ADMIN_KEY:
        raise HTTPException(503, "ADMIN_KEY is not configured")
    if not key or not secrets.compare_digest(key, ADMIN_KEY):
        raise HTTPException(401, "Invalid admin key")


def get_session(token: str):
    item = sessions.get(token)

    if not item:
        raise HTTPException(404, "Session not found")

    if item["expires_at"] <= utcnow():
        sessions.pop(token, None)
        raise HTTPException(410, "Session expired")

    if item["stopped"]:
        raise HTTPException(410, "Sharing stopped")

    return item


class LocationUpdate(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)
    accuracy_m: Optional[float] = Field(default=None, ge=0)


@app.get("/")
def health():
    return {
        "status": "ok",
        "service": "nexa-connect-api"
    }


# Create a new private sharing link
@app.post("/api/admin/sessions")
def create_session(
    request: Request,
    x_admin_key: Optional[str] = Header(default=None)
):
    require_admin(x_admin_key)

    token = secrets.token_urlsafe(32)
    now = utcnow()

    sessions[token] = {
        "created_at": now,
        "expires_at": now + timedelta(hours=SESSION_TTL_HOURS),
        "consent": False,
        "consented_at": None,
        "latest_location": None,
        "stopped": False
    }

    return {
        "token": token,
        "share_url": str(request.base_url).rstrip("/")
                    + "/share/" + token,
        "expires_at": sessions[token]["expires_at"]
    }


# Recipient consent page
@app.get("/share/{token}", response_class=HTMLResponse)
def share_page(token: str):
    get_session(token)

    page = """
<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Live Location Sharing</title>
<style>
body {
  margin: 0;
  min-height: 100vh;
  display: grid;
  place-items: center;
  background: #101820;
  color: white;
  font-family: Arial, sans-serif;
}
.card {
  width: 85%;
  max-width: 420px;
  padding: 25px;
  border-radius: 18px;
  background: #1d2935;
  text-align: center;
}
p { color: #d0d8df; line-height: 1.6; }
button {
  width: 100%;
  padding: 15px;
  margin-top: 12px;
  border: 0;
  border-radius: 10px;
  font-size: 16px;
  cursor: pointer;
}
#allow { background: #168b65; color: white; }
#stop { background: #b63838; color: white; }
#status { margin-top: 18px; }
</style>
</head>
<body>
<div class="card">
  <h2>Live Location Sharing</h2>
  <p>
    This page is requesting permission to share your
    live device location with the person who sent you
    this link. If you agree, your location will be sent
    while this page remains open.
  </p>
  <p>
    You can refuse or stop sharing at any time.
    Your browser will also ask for location permission.
  </p>
  <button id="allow">Agree & Allow Location</button>
  <button id="stop">Decline / Stop Sharing</button>
  <div id="status">Waiting for your choice.</div>
</div>

<script>
const token = "__TOKEN__";
const statusBox = document.getElementById("status");
let watchId = null;
let stopped = false;

document.getElementById("allow").onclick = async () => {
  if (stopped) return;

  if (!navigator.geolocation) {
    statusBox.textContent =
      "Location is not supported by this browser.";
    return;
  }

  statusBox.textContent = "Requesting browser permission...";

  try {
    const response = await fetch(
      "/api/share/" + token + "/consent?consent=true",
      { method: "POST" }
    );

    if (!response.ok) throw new Error("Session unavailable");

    watchId = navigator.geolocation.watchPosition(
      async (position) => {
        if (stopped) return;

        const payload = {
          latitude: position.coords.latitude,
          longitude: position.coords.longitude,
          accuracy_m: position.coords.accuracy
        };

        try {
          const result = await fetch(
            "/api/share/" + token + "/location",
            {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(payload)
            }
          );

          if (!result.ok) throw new Error("Update failed");

          statusBox.textContent =
            "Location sharing is active. You can stop anytime.";
        } catch (error) {
          statusBox.textContent =
            "Could not send location. Please check connection.";
        }
      },
      (error) => {
        statusBox.textContent =
          "Location permission denied or unavailable.";
      },
      {
        enableHighAccuracy: true,
        maximumAge: 3000,
        timeout: 15000
      }
    );
  } catch (error) {
    statusBox.textContent =
      "This sharing link is invalid or expired.";
  }
};

document.getElementById("stop").onclick = async () => {
  stopped = true;

  if (watchId !== null) {
    navigator.geolocation.clearWatch(watchId);
  }

  try {
    await fetch("/api/share/" + token + "/stop", {
      method: "POST"
    });
  } catch (error) {}

  statusBox.textContent = "Location sharing stopped.";
  document.getElementById("allow").disabled = true;
};
</script>
</body>
</html>
"""
    return HTMLResponse(page.replace("__TOKEN__", token))


@app.post("/api/share/{token}/location")
def update_location(token: str, update: LocationUpdate):
    item = get_session(token)

    if not item["consent"]:
        raise HTTPException(403, "Recipient consent required")

    item["latest_location"] = {
        "latitude": update.latitude,
        "longitude": update.longitude,
        "accuracy_m": update.accuracy_m,
        "captured_at": utcnow()
    }

    return {"ok": True}


@app.post("/api/share/{token}/stop")
def recipient_stop(token: str):
    item = get_session(token)
    item["stopped"] = True
    item["consent"] = False
    item["latest_location"] = None
    return {"ok": True, "sharing": False}


@app.get("/api/admin/sessions")
def list_sessions(
    x_admin_key: Optional[str] = Header(default=None)
):
    require_admin(x_admin_key)

    return {
        "sessions": [
            {
                "token": token,
                "created_at": item["created_at"],
                "expires_at": item["expires_at"],
                "consent": item["consent"],
                "stopped": item["stopped"],
                "latest_location": item["latest_location"]
            }
            for token, item in sessions.items()
        ]
    }


@app.get("/api/admin/sessions/{token}")
def session_details(
    token: str,
    x_admin_key: Optional[str] = Header(default=None)
):
    require_admin(x_admin_key)
    item = get_session(token)

    return {
        "token": token,
        "consent": item["consent"],
        "latest_location": item["latest_location"],
        "expires_at": item["expires_at"]
    }


@app.post("/api/share/{token}/consent")
def record_consent(token: str, consent: bool):
    item = get_session(token)

    if consent is not True:
        item["consent"] = False
        item["latest_location"] = None
        return {"ok": True, "consent": False}

    item["consent"] = True
    item["consented_at"] = utcnow()

    return {"ok": True, "consent": True}
    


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

    return {"ok": True, "sharing": False}
