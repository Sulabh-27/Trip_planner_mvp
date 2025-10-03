"""
Google OAuth configuration and Calendar service helper.

Environment variables (set in .env or deployment secrets):
- GOOGLE_CLIENT_ID
- GOOGLE_CLIENT_SECRET
- GOOGLE_PROJECT_ID (optional)
- GOOGLE_SCOPES (optional, default: https://www.googleapis.com/auth/calendar.readonly)
- GOOGLE_TOKEN_PATH (optional, default: .credentials/calendar_token.json)
- GOOGLE_AUTH_PORT (optional, default: 0 -> random free port)

Usage:
    from config.gcloud_config import get_calendar_service
    service = get_calendar_service()

This will reuse a cached token if available at GOOGLE_TOKEN_PATH; otherwise it
will run a local OAuth flow and save the token for next runs.
"""

from __future__ import annotations
import os
from pathlib import Path
from typing import List
from dotenv import load_dotenv

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from google.auth.transport.requests import Request
from google_auth_oauthlib.flow import InstalledAppFlow

# Load .env early
load_dotenv()


def _get_scopes() -> List[str]:
    scopes_env = os.getenv("GOOGLE_SCOPES")
    if scopes_env:
        # split by comma
        return [s.strip() for s in scopes_env.split(",") if s.strip()]
    return ["https://www.googleapis.com/auth/calendar.readonly"]


def _credentials_from_env() -> dict:
    """Build an OAuth client config dict from environment variables.
    This avoids needing a client_secrets.json file on disk.
    """
    client_id = os.getenv("GOOGLE_CLIENT_ID")
    client_secret = os.getenv("GOOGLE_CLIENT_SECRET")
    if not client_id or not client_secret:
        raise RuntimeError("GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET must be set in environment or .env")
    project_id = os.getenv("GOOGLE_PROJECT_ID", "trip-planner")
    return {
        "installed": {
            "client_id": client_id,
            "client_secret": client_secret,
            "project_id": project_id,
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "redirect_uris": [
                "http://localhost",
                "http://localhost:8080/",
                "http://localhost:8081/",
                "http://localhost:3000/",
            ],
        }
    }


def get_calendar_service():
    """
    Return an authenticated Google Calendar API service.

    Behavior:
    - If a valid token is found at GOOGLE_TOKEN_PATH, use it.
    - Else initiate a local OAuth flow (opens browser), save token, and return service.

    Note: On Streamlit Cloud or headless environments, consider performing OAuth locally
    to generate the token file and upload it as a secret or mount it at runtime.
    """
    scopes = _get_scopes()
    token_path = Path(os.getenv("GOOGLE_TOKEN_PATH", ".credentials/calendar_token.json"))
    token_path.parent.mkdir(parents=True, exist_ok=True)

    creds = None
    if token_path.exists():
        try:
            creds = Credentials.from_authorized_user_file(str(token_path), scopes)
        except Exception:
            creds = None

    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
        except Exception:
            creds = None

    if not creds or not creds.valid:
        # Attempt refresh from explicit refresh token in env if provided
        refresh_token = os.getenv("GOOGLE_REFRESH_TOKEN")
        if refresh_token:
            cfg = _credentials_from_env()["installed"]
            creds = Credentials(
                token=None,
                refresh_token=refresh_token,
                token_uri=cfg["token_uri"],
                client_id=cfg["client_id"],
                client_secret=cfg["client_secret"],
                scopes=scopes,
            )
            try:
                creds.refresh(Request())
            except Exception:
                creds = None

    if not creds or not creds.valid:
        # Run interactive local server flow to obtain new token
        client_config = _credentials_from_env()
        flow = InstalledAppFlow.from_client_config(client_config, scopes=scopes)
        port = int(os.getenv("GOOGLE_AUTH_PORT", "0"))  # 0 picks a random free port
        creds = flow.run_local_server(port=port, open_in_browser=True)
        # Save the credentials for the next run
        try:
            token_path.write_text(creds.to_json(), encoding="utf-8")
        except Exception:
            pass

    service = build("calendar", "v3", credentials=creds)
    return service