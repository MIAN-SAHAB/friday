"""OAuth 2.0 for a Desktop-app client (official google-auth-oauthlib, Apache 2.0).

Files (both in secrets/, gitignored):
  credentials.json  the OAuth client you download from Google Cloud Console (you provide it)
  token.json        your access/refresh token, written after you sign in once

Sign-in happens in your own browser on Google's page; Friday never sees your password. The
loopback redirect listens on 127.0.0.1 on a random port only for the duration of the sign-in.
"""

from __future__ import annotations

import logging
import threading
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

# Least privilege that still covers the features: read/write events, read calendars list.
SCOPES = [
    "https://www.googleapis.com/auth/calendar.events",
    "https://www.googleapis.com/auth/calendar.readonly",
]


class CalendarAuthError(RuntimeError):
    pass


class CalendarAuth:
    def __init__(self, credentials_file: Path, token_file: Path) -> None:
        self.credentials_file = credentials_file
        self.token_file = token_file
        self._lock = threading.Lock()

    def status(self) -> dict[str, Any]:
        return {"credentials_present": self.credentials_file.is_file(),
                "authorized": self.token_file.is_file()}

    def credentials(self):
        """Valid credentials from token.json (refreshing if needed), or None."""
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials

        with self._lock:
            if not self.token_file.is_file():
                return None
            creds = Credentials.from_authorized_user_file(str(self.token_file), SCOPES)
            if creds.valid:
                return creds
            if creds.expired and creds.refresh_token:
                try:
                    creds.refresh(Request())
                except Exception as exc:  # revoked / password changed
                    raise CalendarAuthError(
                        f"Google sign-in expired or was revoked ({exc}). Reconnect the calendar."
                    ) from exc
                self._save(creds)
                return creds
            return None

    def sign_in(self, timeout_s: int = 300):
        """Blocking: opens the browser at Google's consent screen and waits for the redirect."""
        from google_auth_oauthlib.flow import InstalledAppFlow

        if not self.credentials_file.is_file():
            raise CalendarAuthError(
                f"Missing {self.credentials_file}. Follow docs/GOOGLE_CALENDAR_SETUP.md first.")
        flow = InstalledAppFlow.from_client_secrets_file(str(self.credentials_file), SCOPES)
        creds = flow.run_local_server(
            host="127.0.0.1", port=0, open_browser=True, timeout_seconds=timeout_s,
            authorization_prompt_message="Opening Google sign-in in your browser...",
            success_message="Friday is now connected to your Google Calendar. You can close this tab.",
        )
        if creds is None:
            raise CalendarAuthError("Sign-in was cancelled or timed out.")
        with self._lock:
            self._save(creds)
        return creds

    def sign_out(self) -> None:
        with self._lock:
            self.token_file.unlink(missing_ok=True)

    def _save(self, creds) -> None:
        self.token_file.parent.mkdir(parents=True, exist_ok=True)
        self.token_file.write_text(creds.to_json(), encoding="utf-8")
